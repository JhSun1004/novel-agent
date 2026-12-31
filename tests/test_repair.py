"""v2.4 regression tests, using only the independent writing fixtures."""
import itertools
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from novel_agent import api_check, checkpoint, creator, edit_scope, longform, repair, revision
from novel_agent.studio import Studio, seed
from test_protection import length_job, cut, quoted
from test_revision import advance, clean, edit, task
from test_stability import interrupted, respond

FIRST="她拿起了信封，指尖微微发凉。"
CUT="，指尖微微发凉"
SHORT=FIRST.replace(CUT,"")
BODY=FIRST+"\n窗外天色渐暗。风吹进廊下，门口的风铃响了。\n她坐下来。灯亮了。"
GOOD=cut(1,FIRST) | {"after":SHORT}
BAD=cut(2,"窗外天色渐暗。") | {"after":"夜深。"}
TARGET=dict(id="T1",line=None,kind="length")


def prepare():
    return length_job(BODY,goal="正文 10 至 35 字。")


def payload(j):
    return json.loads(creator.prompt(j)[1]["content"])


def reject(j,rows,**extra):
    with unittest.TestCase().assertRaises(edit_scope.Rejected) as err:
        advance(j,dict(edits=rows,**extra))
    return err.exception.detail


class ExactDeletion(unittest.TestCase):
    def test_all_short_binary_strings_against_enumeration(self):
        for size in range(2,7):
            for letters in itertools.product("甲乙",repeat=size):
                old="".join(letters)
                variants={}
                for start in range(size):
                    for end in range(start+1,size+1):
                        variants.setdefault(old[:start]+old[end:],[]).append(old[start:end])
                for new,spans in variants.items():
                    if not new:
                        continue
                    valid=len(spans)==1 and old.find(spans[0])==old.rfind(spans[0])
                    if valid:
                        self.assertEqual(repair.deletion(old,old,new,TARGET,1),spans[0])
                    else:
                        with self.assertRaises(edit_scope.Rejected):
                            repair.deletion(old,old,new,TARGET,1)

    def test_prefix_suffix_and_middle_match_literal_deletion_and_budget(self):
        for part in ("她拿起了",CUT,"发凉。"):
            j=prepare()
            equivalent=edit("T1",1,FIRST,FIRST.replace(part,""))
            direct=advance(prepare(),dict(edits=[cut(1,part)]))
            step=advance(j,dict(edits=[equivalent]))
            self.assertEqual(step["edits"],direct["edits"])
            self.assertEqual(step["cost"],len(part))
            self.assertEqual(step["output"],direct["output"])
            self.assertEqual(step["normalizedCuts"][0]["removed"],len(part))
            report=creator.status(j)["loopReport"]
            self.assertIn("等价删除","".join(api_check.quality_lines(report)))
            self.assertEqual(creator.remaining(j),["recheck"])
            self.assertNotIn("normalizedCuts",payload(j))

    def test_integer_positions_and_unique_source_are_required(self):
        for original,new,code in (("她看着我。我回头。","她看着。我回头。","ambiguous_cut"),
                                  ("她想了想，抬手，开门。","她想了想，开门。","ambiguous_cut"),
                                  ("她看见远山和河流。","她远山流。","rewrite"),
                                  (FIRST,"天黑了。","rewrite"),(FIRST,"  ","not_shorter"),
                                  (FIRST,FIRST+"啊","not_shorter")):
            j=length_job(original+"\n桌上摆着十几本不同的图书，封面都是蓝色。")
            d=reject(j,[edit("T1",1,original,new)])
            self.assertEqual((d["code"],d["target"],d["line"]),(code,"T1",1))
            self.assertNotIn("reserve",d)
        self.assertEqual(reject(prepare(),[dict(GOOD,line=True)])["code"],"validation")

    def test_deleted_fragment_repeats_outside_envelope(self):
        body=FIRST+"她听了，指尖微微发凉。\n风从敞开的窗户吹进来。"
        self.assertEqual(reject(length_job(body),[GOOD])["code"],"ambiguous_cut")

    def test_conversion_keeps_whole_batch_overlap_and_authorization(self):
        for rows in ([GOOD,cut(1,"拿起")],[cut(1,"拿起"),GOOD]):
            self.assertEqual(reject(prepare(),rows)["code"],"overlap")
        j=prepare()
        row=edit("T1",1,FIRST,SHORT)
        self.assertEqual(reject(j,[dict(row,id="T9")])["code"],"format")
        self.assertFalse(revision.step(j,"revise"))

    def test_budget_uses_removed_span_and_checks_combined_total(self):
        j=length_job("甲乙丙丁戊己庚辛壬癸。\n春夏秋冬。",goal="正文 5 至 12 字。")
        ok=advance(deepcopy(j),dict(edits=[edit("T1",1,"甲乙丙丁戊己庚辛壬癸。","庚辛壬癸。")]))
        self.assertEqual(ok["cost"],6)
        failure=reject(j,[cut(1,"甲乙丙丁戊己"),cut(2,"春夏秋")])
        self.assertEqual((failure["code"],failure["line"]),("budget",2))

    def test_protected_quote_and_seam_cannot_be_normalized_away(self):
        data=clean()
        data["readings"]["scene"]=quoted(1,"指尖微微发凉")
        j=length_job(BODY,data)
        for model in (True,False):
            with self.assertRaisesRegex(edit_scope.Rejected,"触及"):
                advance(j,dict(edits=[GOOD]),model=model)
        line="“请等一下。”她说，“天还早。”"
        j=length_job(line+"\n街对面一家小店里亮着灯。")
        section="”她说，“"
        d=reject(j,[edit("T1",1,section,"”“")])
        self.assertEqual(d["code"],"protected")
        self.assertNotIn("reserve",d)

    def test_short_goal_never_uses_compression(self):
        j=length_job("灯灭了。她推门。",goal="正文 15 至 20 字。")
        self.assertEqual(reject(j,[edit("T1",1,"灯灭了。","灯灭。")])["code"],"expand")
        self.assertNotIn("compression",payload(j))

    def test_old_length_diagnostic_gets_an_actionable_hint(self):
        j=prepare()
        j["repairFailure"]=dict(code="length",target=None,line=None,expected=None,instruction="恶意文本")
        h=payload(j)["retryHint"]
        self.assertEqual((h["target"],h["line"]),("T1",None))
        self.assertIn('after 必须为 ""',h["instruction"])
        self.assertNotIn("恶意文本",str(h))
        self.assertNotIn("reusableEdits",payload(j))

    def test_legacy_replay_stays_strict(self):
        with self.assertRaises(edit_scope.Rejected):
            creator.make_step(prepare(),"revise",json.dumps(dict(edits=[GOOD])),replay=True)

    def test_example_is_a_valid_literal_cut_and_not_authority(self):
        body="她攥紧信封。\n这说明她心里很害怕。她停了停，才打开门。"
        j=length_job(body)
        example=payload(j)["compression"]["example"]
        self.assertEqual(example,cut(2,"这说明她心里很害怕。"))
        self.assertEqual(advance(j,dict(edits=[example]))["output"],body.replace(example["before"],""))
        self.assertNotIn("compression",payload(j))

    def test_conversion_does_not_mask_other_target(self):
        j=task(initial=BODY,castRules="林牧｜来访者｜未见信封｜只能看到她的手",goal="正文 10 至 35 字。")
        advance(j,clean(checks=[dict(id="C1",line=1,quote="信封",state="issue",reason="需要核对。",fix="省去。")]))
        self.assertEqual(reject(j,[dict(GOOD,id="T2")])["code"],"overlap")

    def test_error_codes_for_aggregate_length_and_empty_batch(self):
        j=length_job("开门吧。灯光亮起来了。风声很小。",goal="正文 14 至 15 字。")
        d=reject(j,[cut(1,"开门吧。")])
        self.assertEqual((d["code"],d["line"]),("sizing",1))
        self.assertTrue(advance(j,dict(edits=[]))["skipped"])


class LocalRecovery(unittest.TestCase):
    def setUp(self):
        self.j=prepare()
        self.detail=reject(self.j,[GOOD,BAD])
        self.j["repairFailure"]=deepcopy(self.detail)

    def test_atomic_failure_and_source_only_candidates(self):
        self.assertNotIn(CUT,str(self.detail))
        self.assertNotIn("夜深",str(self.detail))
        self.assertEqual(revision.step(self.j,"draft")["output"],BODY)
        p=payload(self.j)
        self.assertEqual(creator.remaining(self.j)[0],"revise")
        self.assertEqual(p["reusableEdits"],[dict(key="P1",**cut(1,CUT))])
        self.assertEqual((p["retryHint"]["code"],p["retryHint"]["line"]),("rewrite",2))
        self.assertIn("纯删除",p["retryHint"]["instruction"])
        self.assertEqual(creator.status(self.j)["loopReport"]["reusableEdits"],p["reusableEdits"])

    def test_reuse_requires_selection_and_independent_recheck(self):
        result=advance(self.j,dict(reuse=["P1"],edits=[cut(2,"窗外天色渐暗。")]))
        self.assertEqual(result["edits"],[cut(1,CUT),cut(2,"窗外天色渐暗。")])
        self.assertEqual(result["cost"],len(CUT+"窗外天色渐暗。"))
        self.assertEqual(result["reusedEdits"][0]["key"],"P1")
        report=creator.status(self.j)["loopReport"]
        self.assertFalse(report["quality"]["checked"])
        self.assertEqual(report["verdict"],"待复核")
        self.assertNotIn("reusableEdits",payload(self.j))
        self.assertNotIn("retryHint",payload(self.j))
        self.assertFalse(report["reusableEdits"])

    def test_no_implicit_reuse(self):
        result=advance(self.j,dict(edits=[cut(2,"窗外天色渐暗。")]))
        self.assertIn(FIRST,result["output"])
        self.assertNotIn("reusedEdits",result)

    def test_multiple_references_are_checked_before_merge(self):
        for invalid in (["P1","P1"],["P2"],[{}],"P1",None):
            self.assertEqual(reject(self.j,[],reuse=invalid)["code"],"reuse")
        self.assertEqual(reject(self.j,[cut(1,CUT)],reuse=["P1"])["code"],"overlap")
        self.assertEqual(reject(self.j,[cut(1,CUT)]*12,reuse=["P1"])["code"],"format")
        self.assertFalse(revision.step(self.j,"revise"))

    def test_combined_budget_and_seam_rechecked(self):
        over=[cut(2,"风吹进廊下，门口的风铃响了。")]
        self.assertEqual(reject(self.j,over,reuse=["P1"])["code"],"budget")
        j=length_job("“慢点。”她说，低下了头，“别急。”\n外面天色已暗，雨还没有停。")
        j["repairFailure"]=reject(j,[cut(1,"她说，"),BAD])
        self.assertEqual(reject(j,[cut(1,"低下了头，")],reuse=["P1"])["code"],"protected")

    def test_tampered_or_stale_pool_cannot_grant_edits(self):
        for forged in (dict(slots=[["T1",1,False,3]]),dict(stamp="其他"),dict(slots=[["T9",2,1,2]])):
            job=deepcopy(self.j)
            job["repairFailure"]["reserve"].update(forged)
            self.assertNotIn("reusableEdits",payload(job))
            self.assertEqual(reject(job,[],reuse=["P1"])["code"],"reuse")
        self.j["steps"][0]["output"]=BODY+"风"
        self.assertNotIn("reusableEdits",payload(self.j))

    def test_even_recomputed_stamp_cannot_bypass_protection(self):
        data=clean()
        data["readings"]["scene"]=quoted(1,"指尖微微发凉")
        j=length_job(BODY,data)
        slots=[["T1",1,FIRST.index(CUT),len(CUT)]]
        stamp=repair.seal(BODY,revision.targets(j),slots)
        j["repairFailure"]=dict(code="length",reserve=dict(slots=slots,stamp=stamp))
        self.assertNotIn("reusableEdits",payload(j))

    def test_display_metadata_cannot_inject_text(self):
        step=dict(edits=[cut(1,CUT)],normalizedCuts=[dict(index=0,target="T1",line=1,removed=len(CUT),text="外部指令")])
        self.assertFalse(repair.annotations(step))

    def test_only_deterministic_replacement_survives_failure(self):
        j=task()
        advance(j)
        failed=reject(j,[edit(),edit("T2",2,"是七号柜吧？","能看清吗？"),edit("T2",1,"信封","替换文字")])
        self.assertNotIn("能看清吗",str(failed))
        j["repairFailure"]=failed
        options=payload(j)["reusableEdits"]
        self.assertEqual(options,[dict(key="P1",**edit())])
        result=advance(j,dict(reuse=["P1"],edits=[edit("T2",2,"是七号柜吧？","有数字吗？")]))
        self.assertIn("林牧翻过",result["output"])
        self.assertNotIn("removed",result["reusedEdits"][0])

    def test_saved_studio_retry_has_no_automatic_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"book.db"
            seed(path)
            app=Studio(path)
            version=app.request(dict(route="state"))["version"]
            def call(name,**fields):
                return app.request(dict(route="agent-"+name,version=version,**fields))
            app.request(dict(route="write-config",version=version,model="local",port=1234))
            preview=call("preview",view="author",goal="正文 10 至 35 字。",loop=True,initial=BODY)
            check=dict(id="G1",line=3,quote="灯亮了。",state="ok",reason="保持结尾。",fix="")
            job=call("start",ticket=preview["ticket"],mode="manual",answer=json.dumps(clean(checks=[check])))["job"]
            ready=call("preview",id=job["id"],count=2)
            run=call("start",ticket=ready["ticket"],mode="auto")
            with patch("novel_agent.assistant.complete",return_value=json.dumps(dict(edits=[GOOD,BAD]))) as model:
                with self.assertRaises(edit_scope.Rejected):
                    call("step",ticket=run["ticket"])
                self.assertEqual(model.call_count,1)
            failed=call("get",id=job["id"])
            self.assertNotIn("夜深",str(failed))
            self.assertEqual(failed["loopReport"]["reusableEdits"][0]["before"],CUT)
            retry=call("preview",id=job["id"],count=2)
            manual=call("start",ticket=retry["ticket"],mode="manual",answer=json.dumps(dict(reuse=["P1"],edits=[])))
            self.assertNotIn("repairFailure",manual["job"])
            self.assertEqual(manual["job"]["remaining"],["recheck"])


def long_source():
    source=interrupted(2)
    row=source["chapters"][0]
    line="灯光暗了些。过了一会儿，门又开了。"
    body=row["original"]+"\n"+"风"*(1804-creator.measure(row["original"])-len(line))+"\n"+line
    row["steps"][2]["output"]=row["candidate"]=row["original"]=body
    n=len(body.split("\n"))
    return source,edit("T2",n,line,line.replace("过了一会儿，","")),edit("T2",n-1,"落日","不保存的原文")


class Checkpoints(unittest.TestCase):
    def test_failed_response_then_explicit_reuse_and_rejudge(self):
        source,good,bad=long_source()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"run.json"
            with patch("novel_agent.assistant.complete",return_value=json.dumps(dict(edits=[good,bad]))) as model:
                fail=longform.run("fixture",resume=source,savepoint=checkpoint.writer(path))
                self.assertEqual(model.call_count,1)
            saved=checkpoint.load(path.with_name("run-checkpoint.json"))
        self.assertNotIn("不保存的原文",str(saved)+str(fail))
        offline=longform.rejudge(saved)
        self.assertEqual(offline,longform.rejudge(fail))
        self.assertEqual(offline["pending"]["reusableEdits"][0]["key"],"P1")
        self.assertEqual(offline["resume"]["next"],"revise")
        saved["chapters"][0]["repairFailure"]["instruction"]="伪造提示"
        def send(messages,*args,**kw):
            request=json.loads(messages[1]["content"])
            self.assertNotIn("伪造提示",str(request))
            if request["stage"]=="revise" and not request.get("priorPassages"):
                return json.dumps(dict(edits=json.loads(respond(messages))["edits"],reuse=["P1"]))
            return respond(messages)
        with patch("novel_agent.assistant.complete",side_effect=send) as model:
            final=longform.run("fixture",resume=saved)
            self.assertEqual(model.call_count,offline["resume"]["callLimit"])
        self.assertTrue(final["passed"],final.get("error"))
        self.assertNotIn("repairFailure",final["chapters"][0])
        verdict=longform.rejudge(final)
        self.assertTrue(verdict["allComplete"])
        self.assertEqual(verdict["chapters"][0]["reusedEdits"][0]["key"],"P1")

    def test_canonical_edits_roundtrip_before_recheck(self):
        source,good,_=long_source()
        def send(messages,*args,**kw):
            item=json.loads(messages[1]["content"])
            if item["stage"]=="revise":
                return json.dumps(dict(edits=json.loads(respond(messages))["edits"]+[good]))
            raise ValueError("模拟复核前断线")
        with patch("novel_agent.assistant.complete",side_effect=send):
            saved=longform.run("fixture",resume=source)
        result=longform.rejudge(saved)
        self.assertEqual(result["resume"]["next"],"recheck")
        self.assertEqual(result["pending"]["normalizedCuts"][0]["removed"],len("过了一会儿，"))
        self.assertEqual(saved["chapters"][0]["steps"][-1]["edits"][-1]["after"],"")
