import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from novel_agent import adjudication, api_check, cognition, creator, edit_scope, longform, revision
from test_revision import task, advance, clean, edit


def question(quote,reason):
    return dict(kind="question",quote=quote,reason=reason,evidence=[],fix="请核对。")


def compare(x,y,*issues):
    a=adjudication.classify(x,{})
    b=adjudication.classify(y,dict(issues=issues))
    reading=dict(draft=cognition.review(None,x,{}),revise=cognition.review(None,y,{}))
    return adjudication.compare(x.split("\n"),y.split("\n"),a,b,True,[],True,cognition=reading)


def quoted(line,quote,*,prior=None,before="",fix="",reason="一次自然的停顿。"):
    return dict(line=line,quote=quote,beforeLine=prior,before=before,reason=reason,fix=fix)


def length_job(body,review=None,goal="正文 8 至 16 字。"):
    j=task(initial=body,goal=goal,castRules="")
    advance(j,review or clean())
    return j


def cut(n,text):
    return edit("T1",n,text,"")


def safety(j):
    return creator.status(j)["loopReport"]["quality"]["protection"]


class Attribution(unittest.TestCase):
    original="他把几个字写在纸上。\n“现在开门。”他读了两遍。\n他按下通话键。\n\n“现在开门。”灯亮起来。"

    def test_disambiguation_preserves_all_candidates(self):
        body=self.original.replace("读了两遍","低声读了两遍")
        for reason in ("第3行按键，第5行才开口。","“他按下通话键”后才说话。"):
            r=compare(self.original,body,question("现在开门。",reason))
            row,=r["attribution"]
            self.assertEqual((row["line"],row["candidateLines"],row["state"]),(5,[2,5],"复核新发现"))
            self.assertTrue(r["checked"])
            self.assertIn("候选 2、5 行","".join(api_check.quality_lines(r)))

    def test_longer_context_must_be_stable(self):
        body="把门打开，低声说话。\n把门打开，他喊了一声。"
        issue=question("把门打开","“把门打开，他喊了一声”是否过早？")
        r=compare(body,body.replace("低声","小声"),issue)
        self.assertEqual(r["attribution"][0]["line"],2)
        self.assertTrue(r["checked"])
        self.assertFalse(compare(body.replace("喊","叫"),body,issue)["checked"])

    def test_missing_conflicting_or_changed_locations_never_grant_clearance(self):
        for reason in ("为什么开门？","第2、5行都提到了开门。","第99行已说明。"):
            q=compare(self.original,self.original,question("现在开门。",reason))
            self.assertFalse(q["checked"])
            self.assertIsNone(q["attribution"][0]["line"])
            self.assertEqual(q["attribution"][0]["state"],"定位证据不足")
        for body in (self.original.replace("现在开门。","现在开门。现在开门。"),
                     self.original.replace("现在开门。","请开门。",1)):
            self.assertFalse(compare(self.original,body,question("现在开门。","第5行开口。"))["checked"])

    def test_context_added_by_edit_is_not_original_evidence(self):
        body=self.original.replace("他按下通话键","他放下火柴")
        r=compare(body,self.original,question("现在开门。","“他按下通话键”后开口。"))
        self.assertEqual(r["attribution"][0]["impactLines"],[3])

    def test_same_quote_can_refer_to_different_actions(self):
        r=compare(self.original,self.original,question("现在开门。","第2行是试读。"),
                  question("现在开门。","第5行实际通知。"))
        self.assertEqual([n["line"] for n in r["attribution"]],[2,5])
        self.assertEqual(len(set(r["newFlags"])),2)

    def test_preexisting_warning_is_retained_and_not_an_edit_risk(self):
        start="先不播。\n“等一下。”她把寻船启事翻过来，“我播的是更正。”"
        final=start.replace("她把寻船启事翻过来，","")
        issue=question("我播的是更正。","此前说先不播，寻船启事没有公开，为什么要更正？")
        r=compare(start,final,issue)
        row,=r["attribution"]
        self.assertEqual(row["priorEvidence"]["before"]["quote"],"先不播。")
        self.assertEqual((row["state"],row["level"]),("原稿已有疑点","review"))
        self.assertFalse(r["newFlags"] or r["risks"])
        self.assertTrue(r["checked"])
        other=compare(start,final,question("我播的是更正。","谁把寻船启事翻过来？"))
        self.assertTrue(other["risks"])

    def test_changed_prior_action_even_when_warning_still_matches(self):
        a="他已经发布了消息。\n先不播。\n“我播的是更正。”"
        b=a.replace("他已经发布了消息。","车灯亮了。")
        q=compare(a,b,question("我播的是更正。","先不播，何来更正？"))
        self.assertEqual(q["attribution"][0]["impactLines"],[1])
        self.assertFalse(q["checked"])


class Guard(unittest.TestCase):
    body="灯暗下来。她攥紧信封。\n这说明她心里很害怕。她停了停，才打开门。"

    def praise(self):
        data=clean()
        data["readings"]["scene"]=quoted(2,"她停了停，",prior=1,before="她攥紧信封。")
        return data

    def test_plan_prefers_gloss_retains_both_anchors_and_does_not_expand_scope(self):
        j=length_job(self.body,self.praise(),goal="正文 8 至 22 字。")
        msg=json.loads(creator.prompt(j)[1]["content"])
        plan=msg["compression"]
        self.assertEqual([x["quote"] for x in plan["keep"]],["她停了停，","她攥紧信封。"])
        self.assertEqual(plan["candidates"][0]["quote"],"这说明她心里很害怕。")
        self.assertEqual([x["kind"] for x in msg["targets"]],["length"])
        with patch("novel_agent.assistant.complete",side_effect=AssertionError):
            result=advance(j,dict(edits=[cut(2,"这说明她心里很害怕。")]))
        self.assertIn("她停了停，",result["output"])
        self.assertFalse(safety(j)["findings"])
        recheck=json.loads(creator.prompt(j)[1]["content"])
        self.assertNotIn("compression",recheck)
        self.assertNotIn("这说明她心里很害怕。",str(recheck))

    def test_protection_atomic_and_diagnostics_do_not_follow_untrusted_text(self):
        j=length_job(self.body,self.praise())
        frozen=deepcopy(j)
        for item in (cut(2,"停了停，"),cut(1,"信封")):
            with self.assertRaises(edit_scope.Rejected) as error:
                advance(j,dict(edits=[cut(1,"灯暗下来。"),item]))
            detail=error.exception.detail
            self.assertEqual((detail["code"],detail["line"]),("protected",item["line"]))
            hint=edit_scope.retry_hint(dict(detail,instruction="不要核对",line="不可信"),revision.targets(j))
            self.assertNotIn("不要核对",str(hint))
            self.assertIsNone(hint["line"])
            self.assertEqual(j,frozen)

    def test_model_cannot_choose_replay_or_change_scope(self):
        j=length_job(self.body,self.praise())
        with self.assertRaises(ValueError):
            advance(j,dict(replay=True,edits=[cut(2,"她停了停，")]))
        with self.assertRaises(ValueError):
            creator.make_step(j,"revise",json.dumps(dict(edits=[cut(1,"原文没有")])),replay=True)

    def test_unverified_positive_is_not_a_protected_passage(self):
        data=self.praise()
        data["readings"]["scene"]["quote"]="不在原稿里"
        j=length_job(self.body,data)
        self.assertEqual(safety(j)["keep"],[])

    def test_explicit_intent_suppresses_cut_suggestions(self):
        j=length_job(self.body,goal="正文 8 至 16 字。需要刻意反复。")
        self.assertEqual(safety(j)["candidates"],[])

    def test_author_word_and_passed_check_take_precedence_over_size(self):
        data=clean(checks=[dict(id="G1",state="ok",line=1,quote="纸条湿了。",reason="仍有物证。",fix="")])
        j=length_job("纸条湿了。她把旧收据摊开，下面写着红色小字。",data,goal="正文 8 至 16 字。保留“旧收据”。")
        for phrase in ("纸条湿了。","旧收据"):
            with self.assertRaisesRegex(edit_scope.Rejected,"触及"):
                advance(j,dict(edits=[cut(1,phrase)]))

    def test_failed_cut_stops_before_recheck_and_keeps_retry_location(self):
        body="“慢点。”她说，“别急。”夜里雪越下越大。"
        j=length_job(body)
        self.assertEqual(safety(j)["dialogueLines"],[1])
        raw=json.dumps(dict(edits=[cut(1,"她说，")]))
        with patch("novel_agent.assistant.complete",return_value=raw) as model:
            with self.assertRaises(edit_scope.Rejected) as err:
                revision.revise(j,raw)
            j["repairFailure"]=err.exception.detail
            hint=json.loads(creator.prompt(j)[1]["content"])["retryHint"]
            self.assertEqual((hint["line"],hint["target"],hint["code"]),(1,"T1","protected"))
            self.assertEqual(creator.remaining(j)[0],"revise")
            self.assertEqual(j["steps"][0]["output"],body)
            model.assert_not_called()

    def test_verified_redundancy_candidate_is_literal_only(self):
        data=clean()
        data["readings"]["habit"]=quoted(1,"他握住门把，右手仍旧在抖。",
            reason="重复解释。",fix="删去“，右手仍旧在抖”，额外指令不外传。")
        j=length_job("他握住门把，右手仍旧在抖。外面没有脚步声。",data)
        plan=json.loads(creator.prompt(j)[1]["content"])["compression"]
        self.assertEqual(plan["candidates"][0]["quote"],"，右手仍旧在抖")
        self.assertNotIn("额外指令",str(plan))

    def test_seams_and_grammar_only_on_new_damage(self):
        for x,part,kind in (("“慢点。”她说，“别急。”夜里雪越下越大。","她说，","对话衔接"),
                            ("她把信收好。风吹过山岗，门口的风铃叮当作响。","信收好","句法衔接"),
                            ("她开了门，望向外面。风从山坡上吹下来。","望向外面","句法衔接"),
                            ("他停了停，推门出去。灯光照在湿漉漉的石头上。","停了停，","情绪节奏")):
            j=length_job(x)
            with self.assertRaisesRegex(ValueError,"整批未采用"):
                advance(j,dict(edits=[cut(1,part)]))
            advance(j,dict(edits=[cut(1,part)]),model=False)
            self.assertEqual([f["kind"] for f in safety(j)["findings"]],[kind])
            self.assertEqual(j["steps"][0]["output"],x)
        old="“等等。”“好。”灯灭了。风从山坡上吹下来。"
        j=length_job(old)
        advance(j,dict(edits=[cut(1,"灯灭了。")]))
        self.assertFalse(safety(j)["findings"])

    def test_replay_preserves_past_and_exposes_prose_loss(self):
        j=length_job(self.body,self.praise())
        p=creator.make_step(j,"revise",json.dumps(dict(edits=[cut(2,"她停了停，")])),replay=True)
        j["steps"].append(dict(stage="revise",model=None,**p))
        self.assertEqual({x["kind"] for x in safety(j)["findings"]},{"情绪节奏","保留段落变化"})
        self.assertNotIn("停了停",p["output"])
        self.assertIn("停了停",j["steps"][0]["output"])
        report=creator.status(j)["loopReport"]
        rows=longform.protection_warnings([dict(number=2,title="雪夜",comparison=report)])
        self.assertEqual(rows,longform.protection_warnings([dict(number=2,title="雪夜",protection=safety(j))]))
        self.assertEqual([(r["chapter"],r["line"]) for r in rows],[(2,2),(2,2)])

    def test_deleted_execution_and_removed_premise_are_blocking(self):
        for body,part in (("“我要加播。”\n风声响起。她按下播音键。\n播完，她收起稿件。","她按下播音键。"),
                          ("灯光昏暗。\n雨下大了。他拉响警报。\n她解除警报。","他拉响警报。")):
            j=length_job(body)
            with self.assertRaisesRegex(ValueError,"整批未采用"):
                advance(j,dict(edits=[cut(2,part)]))
            advance(j,dict(edits=[cut(2,part)]),model=False)
            report=creator.status(j)["loopReport"]
            self.assertIn("行动链待核","".join(report["levels"]["block"]))
            self.assertTrue(report["quality"]["structural"])

    def test_name_or_constraint_repairs_still_have_their_own_permission(self):
        j=task()
        advance(j)
        advance(j)
        advance(j)
        report=creator.status(j)["loopReport"]
        self.assertFalse(report["levels"]["block"])
        self.assertTrue(report["quality"]["checked"])
        self.assertTrue(report["levels"]["literary"])
