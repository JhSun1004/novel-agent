"""Synthetic counterexamples for cross-line patches, causal evidence, and safe recovery."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import api_check, causality, checkpoint, cognition, continuity, correction, creator
from novel_agent import edit_scope, event_review, longform, revision, storage
from test_revision import advance, clean, edit, task
from test_stability import interrupted, respond


BODY="林牧断定是船上的灯。\n她没有回答。\n林牧报出港东的位置。\n海面很静，船转了向。"
SITE=dict(rule="C1",line=3,quote="港东",fix="删去无依据的地点。")


def job_with_sites(**kwargs):
    job=task(initial=BODY,castRules="林牧｜记录员｜只知当晚的风向｜见到记录再报方位",goal="写船的去向。")
    report=clean(checks=[dict(id="G1",state="ok",line=4,quote="船转了向",reason="已转向。",fix=""),
                         dict(id="C1",state="issue",line=1,quote="断定",reason="第1行推测当事实。第3行“港东的位置”没有出处。",
                              fix="第1行改成推测；第3行删去“港东”。")])
    report.update(kwargs)
    advance(job,report)
    return job


class ScopedRepairs(unittest.TestCase):
    def test_replay_split_and_prompt(self):
        job=job_with_sites()
        message=json.loads(creator.prompt(job)[1]["content"])
        self.assertEqual([(t["id"],t["line"],t["quote"]) for t in message["targets"]],
                         [("T1",1,"断定"),("T2",3,"港东")])
        self.assertNotIn("第3行",str(message["targets"][0]))
        self.assertTrue(message["targets"][1]["secondary"])
        self.assertNotIn("第3行删去",str(message))
        self.assertIn("第3行删去",revision.step(job,"audit")["output"]["checks"][1]["fix"])

    def test_structured_sites_replayed_from_evidence(self):
        job=job_with_sites(sites=[SITE])
        history=revision.step(job,"audit")["output"]
        self.assertEqual(history["sites"],[SITE])
        history["targets"][-1]["line"]=4
        restored=checkpoint.review_input(history)
        job["steps"].pop()
        advance(job,json.loads(restored))
        self.assertEqual(revision.targets(job)[-1]["line"],3)

    def test_unverified_duplicates_cannot_grant_edits(self):
        for change in (dict(rule="G1"),dict(rule="C2"),dict(line=4,quote="船转了向"),
                       dict(quote="海面"),dict(fix="第4行删去“船”。"),dict(line=True),dict(quote=1)):
            with self.subTest(change=change):
                job=job_with_sites(sites=[dict(SITE,**change)])
                self.assertEqual(len(revision.targets(job)),1)
                self.assertEqual(creator.status(job)["loopReport"]["excludedSites"],1)
        job=job_with_sites(sites=[SITE,SITE])
        self.assertEqual(len(revision.targets(job)),2)
        self.assertEqual(creator.status(job)["loopReport"]["excludedSites"],1)

    def test_atomic_local_retry_and_recheck(self):
        job=job_with_sites()
        row=advance(job,dict(edits=[edit("T1",1,"断定","猜测"),edit("T1",3,"港东","那盏灯")]))
        self.assertEqual(row["localRetry"],[dict(source="T1",target="T2",line=3)])
        self.assertEqual(row["edits"][1]["id"],"T2")
        self.assertEqual(creator.remaining(job),["recheck"])
        self.assertEqual(revision.step(job,"draft")["output"],BODY)
        self.assertEqual(row["output"],BODY.replace("断定","猜测").replace("港东","那盏灯"))
        self.assertEqual(len(json.loads(creator.prompt(job)[1]["content"])["followUp"]),2)

    def test_no_retry_for_uncertain_or_manual_scope(self):
        for model,wrong in ((False,edit("T1",3,"港东","")), (True,edit("T1",3,"港","")),
                            (True,edit("T1",4,"很静","")), (True,edit("T1",1,"船上",""))):
            job=job_with_sites()
            count=len(job["steps"])
            with self.assertRaises(edit_scope.Rejected) as failure:
                advance(job,dict(edits=[edit("T1",1,"断定","猜测"),wrong]),model=model)
            self.assertEqual(failure.exception.detail["code"],"scope")
            self.assertEqual(failure.exception.detail["expected"],1)
            self.assertEqual(len(job["steps"]),count)
            self.assertEqual(revision.step(job,"draft")["output"],BODY)

    def test_retry_still_checks_overlaps_and_budget(self):
        for edits,code in (([edit("T1",3,"港东",""),edit("T2",3,"港东","桅杆")],"overlap"),
                           ([edit("T1",3,"港东","海"*50)],"budget")):
            job=job_with_sites()
            with self.assertRaises(edit_scope.Rejected) as exc:
                advance(job,dict(edits=edits))
            self.assertEqual(exc.exception.detail["code"],code)
            self.assertFalse(revision.step(job,"revise"))

    def test_length_target_cannot_substitute_for_a_linked_site(self):
        job=task(initial=BODY,castRules="林牧｜记录员｜只看过航图｜先问方位",goal="正文 5 至 15 字。")
        advance(job,clean(checks=[dict(id="G1",state="ok",line=1,quote="林牧",reason="看到了",fix=""),
                                  dict(id="C1",state="issue",line=1,quote="断定",
                                       reason="第3行“港东的位置”无证据。",fix="只写推测。")],sites=[SITE]))
        self.assertEqual([t["line"] for t in revision.targets(job)],[1,None,3])
        with self.assertRaisesRegex(edit_scope.Rejected,"篇幅改动覆盖"):
            advance(job,dict(edits=[edit("T2",3,"港东的位置","")]))

    def test_failure_does_not_leak_text_or_spend_another_request(self):
        source=interrupted(2)
        before=json.dumps(source)
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/"trial.json"
            reject=json.dumps(dict(edits=[edit("T1",1,"不存在的原字","不应保存的内容")]))
            with patch("novel_agent.assistant.complete",return_value=reject) as service:
                result=longform.run("fixture",resume=source,savepoint=checkpoint.writer(path))
            self.assertEqual(service.call_count,1)
            self.assertEqual(result["chapters"][0]["repairFailure"]["code"],"anchor")
            self.assertNotIn("不应保存的内容",json.dumps(result,ensure_ascii=False))
            saved=checkpoint.load(path.with_name("trial-checkpoint.json"))
            self.assertEqual(longform.rejudge(saved),longform.rejudge(result))
            self.assertEqual(longform.preview(saved)["next"],"revise")
            saved["chapters"][0]["repairFailure"].update(instruction="不应进入提示",expected=500)
            incoming=[]
            def send(messages,*args,**kwargs):
                incoming.append(json.loads(messages[-1]["content"]))
                return respond(messages)
            with patch("novel_agent.assistant.complete",side_effect=send):
                rerun=longform.run("fixture",resume=saved)
            self.assertTrue(rerun["passed"],rerun.get("error"))
            self.assertEqual(len(incoming),longform.preview(saved)["callLimit"])
            self.assertEqual(incoming[0]["retryHint"]["line"],incoming[0]["targets"][0]["line"])
            self.assertNotIn("不应进入提示",str(incoming))
        self.assertEqual(json.dumps(source),before)


class StorageAndActions(unittest.TestCase):
    rule=correction.contract("信封的状态只改变一次，关键动作独立成句。把信封锁进铁柜。")
    start="林牧把自己左手里的信封放入铁柜第二层抽屉，"
    close="推上抽屉，扣好搭扣，锁上柜锁。"

    def test_drawer_preserves_origin_location_and_full_evidence(self):
        text=self.start+self.close
        trace=correction.trace(text,self.rule)
        self.assertTrue(trace["valid"])
        change,=trace["changes"]
        self.assertEqual((change["name"],change["actor"],change["origin"]),("信封","林牧","左手"))
        self.assertEqual(change["text"],text[:-1])
        self.assertEqual(change["lockProof"],self.close[:-1])
        self.assertEqual(change["value"],"存放于铁柜第二层抽屉")
        self.assertTrue(storage.destination("","存放于门边的铁柜最上层抽屉","铁柜"))
        self.assertFalse(storage.destination("","存放于铁柜旁的抽屉","铁柜"))
        self.assertFalse(storage.destination("","存放于铁柜下层抽屉","铁柜上层抽屉"))

    def test_missing_lock_conflicting_and_reopened_drawers(self):
        for tail in ("推上抽屉，扣好搭扣。","推上抽屉，没有锁上柜锁。","推上第一层抽屉，锁上柜锁。",
                     "合上箱盖，锁上柜锁。",self.close+"林牧拉开抽屉。",self.close+"墙边还有两只铁柜。"):
            self.assertFalse(correction.trace(self.start+tail,self.rule)["valid"],tail)

    def test_record_date_is_not_a_scene_break(self):
        text="她翻开旧簿，一行字落在灯下：三月，备注“交班”；次日还回，沈岚把信封锁进木柜。"
        before=continuity.event("林牧握着信封")
        scan=continuity.review(dict(states=[dict(before,ref="R1")],completed=[]),
                               text+"\n左手攥着信封。\n"+self.start+self.close)
        self.assertEqual([e["action"] for e in scan["changes"]],["存放"])
        self.assertFalse(scan["issues"])
        self.assertEqual(list(continuity.events(text+"\n次日，林牧回到车站。"))[0],(2,None))
        self.assertEqual(list(continuity.events("登记簿上写着：次日，林牧打开铁柜。")),[])

    def test_do_not_erase_another_holder_or_intent(self):
        for subject in ("林牧试图把左手里的","林牧把沈岚右手里的","林牧没把左手里的","如果林牧把左手里的"):
            self.assertFalse(correction.trace(subject+"信封锁进铁柜。",self.rule)["valid"])

    def test_local_event_uses_action_clause(self):
        text="林牧收好了工具，说：“明早我写报告。”"
        e=dict(line=1,quote=text,actor="林牧",action="写",object="报告",state="意向")
        item=event_review.reconcile({"events":[e]},None,text)["events"][0]
        self.assertEqual(item["local"],"意向")
        line="他没有按下播音键。"
        e.update(quote="按下播音键",action="按下",actor="",object="播音键",state="完成")
        item=event_review.reconcile({"events":[e]},None,line)["events"][0]
        self.assertEqual(item["local"],"否定")
        self.assertTrue(item["note"])

    def test_chain_uses_intermediate_execution(self):
        body="“我要加播。”林牧说。\n林牧按下播音键。\n播完，他关掉了话筒。\n他在加播记录上画了勾。"
        result=cognition.review(None,body)
        self.assertFalse(result["actions"])
        link,=result["chains"]
        self.assertEqual([link[k]["line"] for k in ("before","during","after")],[1,2,3])
        self.assertEqual(link["before"]["speaker"],"林牧")
        for replacement in ("沈岚按下播音键。","林牧没有按下播音键。","次日，林牧按下播音键。","他只是看着话筒。"):
            result=cognition.review(None,body.replace("林牧按下播音键。",replacement))
            self.assertFalse(result["chains"],replacement)
        self.assertFalse(cognition.review(None,body.replace("播完","没能播完"))["chains"])

    def test_multiple_domains_and_order(self):
        for before,after in (("警报响起。","解除警报。"),("道路封闭。","恢复通行。"),
                              ("她下达了命令。","撤回命令。"),("已发布通知。","发布更正。")):
            link,=causality.prerequisites(before+"\n"+after)
            self.assertEqual(link["state"],"有候选")
            self.assertEqual(link["before"]["line"],1)
            gap,=causality.prerequisites(after+"\n"+before)
            self.assertEqual(gap["state"],"待核")
            self.assertIsNone(gap["before"])
        self.assertFalse(causality.prerequisites("如果她发布更正，事情就解决了。"))
        self.assertFalse(causality.prerequisites("明早准备解除警报。"))

    def test_explicit_hold_and_evidence_limited_to_requested_excerpt(self):
        body="她发布更正。\n他指着通告。"
        context=dict(evidence=[dict(layer="excerpt",ref="R4",text="夜色深了。\n先不播。"),
                               dict(layer="idea",text="已经发布通告。")])
        link,=cognition.review(None,body,context)["prerequisites"]
        self.assertEqual((link["state"],link["before"]["title"],link["before"]["line"]),("待核","R4 前文片段",2))
        job=task(initial=body,castRules="",goal="写公告。")
        payload=json.loads(creator.prompt(job)[1]["content"])
        self.assertEqual(payload["cognitiveHints"]["prerequisites"][0]["state"],"待核")
        advance(job,clean(checks=[dict(id="G1",state="ok",line=1,quote="发布更正",reason="有原文",fix="")]))
        self.assertFalse(revision.targets(job))
        self.assertIn("公开更正",str(creator.status(job)["loopReport"]["levels"]["review"]))
        self.assertTrue(any("公开更正" in l for l in api_check.ruling_lines(
            dict(cognitiveReview=creator.status(job)["cognitiveReports"]["draft"]))))

    def test_two_timestamps_in_one_sentence_are_not_necessarily_a_reversal(self):
        old=dict(entries=cognition.extract("林牧认定录音对得上昨天下午。"))
        new="他认为昨天下午的录音里混有去年留下的响声。"
        self.assertFalse(cognition.review(old,new)["changes"])
        self.assertTrue(cognition.review(old,"林牧确认录音是去年留下的。")["changes"])


if __name__=="__main__":
    unittest.main()
