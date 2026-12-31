import json
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

from novel_agent import api_check, creator, revision, revision_check as sample, semantic
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, seed
from test_writing import FakeModel


def task(**kw):
    data=dict(view="author",goal=sample.GOAL,loop=True,initial=sample.SAMPLE,castRules=sample.CAST)
    with Ledger() as db:
        return creator.prepare(db,{**data,**kw})


def advance(job,answer=None,model=True):
    stage=creator.remaining(job)[0]
    raw=sample.fixture(job,stage) if answer is None else json.dumps(answer,ensure_ascii=False)
    step=creator.make_step(job,stage,raw,model=model)
    job["steps"].append(dict(stage=stage,model="fixture" if model else None,**step))
    return step


def clean(**kw):
    return dict(summary="已读。",issues=[],checks=[],readings=dict.fromkeys(semantic.TOPICS)) | kw


def edit(key="T1",line=3,before="林木",after="林牧"):
    return dict(id=key,line=line,before=before,after=after)


class Revision(unittest.TestCase):
    def test_fixture_both_modes_and_audit_evidence(self):
        for model in (True,False):
            job=task()
            self.assertEqual(creator.budget(job),3)
            self.assertNotIn("initial",job["spec"])
            self.assertEqual(job["preflight"]["bounds"],[80,140])
            for budget in (3,2,1):
                self.assertEqual(creator.budget(job),budget)
                msg=json.loads(creator.prompt(job)[1]["content"])
                self.assertNotIn("draft",msg["candidate"])
                if budget==2:
                    self.assertEqual([t["kind"] for t in msg["targets"]],["name","constraint"])
                    self.assertFalse(msg["candidate"])
                if budget==1:
                    self.assertNotIn("林木翻过",str(msg))
                    self.assertEqual(len(msg["followUp"]),2)
                advance(job,model=model)
            status=creator.status(job)
            self.assertEqual(status["budget"],0)
            self.assertFalse(status["remaining"])
            self.assertEqual([d["line"] for d in status["loopReport"]["changes"]],[2,3])
            self.assertTrue(all(x["resolved"] for x in status["loopReport"]["outcomes"]))
            self.assertEqual(job["steps"][0]["output"],sample.SAMPLE)
            self.assertEqual(job["steps"][-1]["checked"],["revise"])

    def test_scope_and_constraints(self):
        for option in (dict(stop="outline"),dict(view="reader"),dict(loop=False),dict(loop=1),
                       dict(initial=" "*3),dict(initial="长"*24001),dict(workRev=1),
                       dict(castRules="缺字段"),dict(castRules=sample.CAST+"\n林牧｜值班员｜｜"),
                       dict(castRules="林牧｜值班｜｜｜林牧"),dict(polish=1)):
            with self.subTest(option=str(option)[:20]),self.assertRaises(ValueError):
                task(**option)
        self.assertEqual(creator.budget(task(initial="")),6)
        self.assertEqual(creator.budget(task(loop=False,castRules="",initial="")),4)

    def test_unreliable_authority_does_not_grant_edit(self):
        for kind,layer in (("question","fact"),("conflict","plan"),("conflict","reader"),("conflict","character")):
            job=task(castRules="")
            job["evidence"]=[dict(ref="R1",layer=layer,text="存单已寄。")]
            item=dict(quote="寄存单推了过去",reason="私有疑点",kind=kind,evidence=["R1"],fix="疑点不得外传")
            advance(job,clean(issues=[item]))
            self.assertFalse(creator.remaining(job))
            self.assertFalse(revision.targets(job))
            self.assertTrue(creator.status(job)["loopReport"]["flags"])

    def test_conflicts_only_use_valid_material_never_questions(self):
        job=task(castRules="")
        job["evidence"]=[dict(ref="R1",layer="fact",text="寄存单已寄。")]
        item=dict(quote="寄存单推了过去",reason="已经寄出",kind="conflict",evidence=["R1"],fix="改成复印件。")
        advance(job,clean(issues=[item,dict(item,kind="question",fix="不要把我放进修订消息"),
                                    dict(item,evidence=["R2"],fix="坏编号建议")]))
        self.assertEqual([r["kind"] for r in revision.targets(job)],["fact"])
        message=str(creator.prompt(job))
        self.assertNotIn("不要把我放进修订消息",message)
        self.assertNotIn("坏编号建议",message)
        self.assertIn("改成复印件",message)

    def test_opt_in_verified_readings_only(self):
        for polish,line,count in ((False,2,0),(True,2,1),(True,3,0)):
            job=task(castRules="",polish=polish)
            review=clean()
            review["readings"]["exchange"]=dict(line=line,quote=sample.FIRST,beforeLine=1,before="玻璃窗下",
                                                reason="提前揭晓",fix="改为询问字迹。")
            advance(job,review)
            self.assertEqual(len(revision.targets(job)),count)
            self.assertEqual(creator.budget(job),2 if count else 0)

    def test_prior_question_survives_model_silence(self):
        job=task()
        report=json.loads(sample.fixture(job,"audit"))
        report["issues"].append(dict(quote="玻璃窗下",kind="question",evidence=[],reason="天气不明。",fix="请作者确认。"))
        advance(job,report)
        self.assertNotIn("天气不明",str(creator.prompt(job)))
        advance(job)
        advance(job)
        summary=creator.status(job)["loopReport"]
        self.assertFalse(summary["newFlags"])
        self.assertIn("初审留给作者",summary["flags"][0])
        self.assertIn("待核",summary["verdict"])

    def test_author_constraint_on_single_line_cannot_replace_whole_story(self):
        job=task(initial="先开门。",castRules="阿山｜值班员｜不知情况｜听到铃声后开门",goal="写开门。")
        review=clean(checks=[dict(id="C1",state="issue",line=1,quote="先开门。",reason="过早开门",fix="等一下。")])
        advance(job,review)
        with self.assertRaisesRegex(ValueError,"整稿"):
            advance(job,dict(edits=[edit("T1",1,"先开门。","摇铃。")]))

    def test_new_forbidden_name_flagged_despite_clean_recheck(self):
        job=task()
        advance(job)
        advance(job,dict(edits=[edit(),edit("T2",2,sample.FIRST,"林木，能看清吗？")]))
        advance(job)
        result=creator.status(job)["loopReport"]
        self.assertFalse(result["outcomes"][0]["resolved"])
        self.assertTrue(any("禁用称呼" in x for x in result["flags"]))

    def test_bad_or_duplicate_checks_are_not_permissions(self):
        job=task(initial=sample.SAMPLE.replace("林木","林牧"))
        report=json.loads(sample.fixture(job,"audit"))
        report["checks"][-1]["line"]=1
        report["checks"].append(report["checks"][0])
        with self.assertRaises(ValueError):
            advance(job,report,model=False)
        step=advance(job,report)
        self.assertEqual([r["state"] for r in step["output"]["checks"]],["unverified"]*3)
        self.assertFalse(revision.targets(job))

    def test_patch_rejected_atomically(self):
        job=task()
        advance(job)
        for bad in ([edit("T9")],[edit(line=True)],[edit(line=2)],[edit(after="林森")],
                    [edit(),edit()],[edit(),edit("T2",2,"她向前","越界")],
                    [edit("T2",2,sample.FIRST,"行\n间")],[edit("T2",2,sample.FIRST,"字"*60)],
                    [edit("T2",2,"“是七号柜吧？”陆遥","越界")],
                    [dict(edit(),more=3)],[edit()]*13):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                advance(job,dict(edits=bad))
            self.assertEqual(len(job["steps"]),2)
            self.assertEqual(job["steps"][0]["output"],sample.SAMPLE)
        advance(job)
        self.assertEqual(creator.budget(job),1)

    def test_noop_stops_and_missing_followup_cannot_pass(self):
        job=task()
        advance(job)
        advance(job,dict(edits=[]))
        self.assertEqual(creator.budget(job),0)
        self.assertFalse(creator.remaining(job))
        self.assertIn("未提交修改",creator.status(job)["loopReport"]["verdict"])
        job=task()
        advance(job)
        advance(job)
        advance(job,clean())
        self.assertFalse(any(o["resolved"] for o in creator.status(job)["loopReport"]["outcomes"]))

    def test_regression_report_stops_after_one_round(self):
        job=task()
        advance(job)
        advance(job)
        report=json.loads(sample.fixture(job,"recheck"))
        report["issues"]=[dict(quote="墙上的电铃",reason="来源有疑问",kind="question",fix="保留判断",evidence=[])]
        report["checks"][-1]["quote"]="编造的原文"
        advance(job,report)
        summary=creator.status(job)["loopReport"]
        self.assertTrue(summary["newFlags"])
        self.assertFalse(summary["outcomes"][-1]["resolved"])
        self.assertIn("待核",summary["verdict"])
        self.assertFalse(creator.remaining(job))

    def test_unedited_target_not_resolved_by_model_assertion(self):
        job=task()
        advance(job)
        advance(job,dict(edits=[edit()]))
        report=json.loads(sample.fixture(job,"recheck"))
        report["checks"][2]["quote"]=sample.FIRST
        advance(job,report)
        self.assertEqual([r["resolved"] for r in creator.status(job)["loopReport"]["outcomes"]],[True,False])

    def test_length_rules_and_unchanged_formatting(self):
        for goal,old,new,bad in (("正文 8 至 12 字","柜台很亮。","","换句"),
                                 ("正文 16 至 22 字","窗开着。","窗开着。风吹了进来。","关上窗。")):
            job=task(goal=goal,castRules="",initial="　窗开着。\r\n\r\n柜台很亮。她递出纸条。\n")
            advance(job,clean())
            with self.assertRaises(ValueError):
                advance(job,dict(edits=[edit("T1",3 if not new else 1,old,bad)]))
            step=advance(job,dict(edits=[edit("T1",3 if not new else 1,old,new)]))
            self.assertEqual(step["output"],"　窗开着。\n\n柜台很亮。她递出纸条。\n".replace(old,new))
            self.assertFalse(revision.distance(step["output"],job["preflight"]["bounds"]))

    def test_budget_constraints_and_ambiguous_name(self):
        job=task(initial="林木望着林木。",goal="核对名字。")
        advance(job,clean())
        self.assertFalse(revision.targets(job))
        self.assertIn("林木",str(creator.status(job)["loopReport"]["flags"]))
        job=task(goal="正文 10 至 85 字")
        advance(job)
        with self.assertRaises(ValueError):
            advance(job,dict(edits=[edit("T3",3,"林木翻过寄存单，眯起眼睛。","")]))

    def test_offline_model_failure_and_gui(self):
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.assistant.complete") as mock:
            path=api_check.run_test(None,None,None,"loop",Path(tmp),lambda *a:None)
            result=json.loads(path.read_text(encoding="utf-8"))
            mock.assert_not_called()
            self.assertTrue(result["passed"])
            self.assertEqual(result["usage"]["responses"],0)
            mock.side_effect=[sample.fixture(None,"audit"),ValueError("中断")]
            failed=sample.run("fixture")
            self.assertEqual(mock.call_count,2)
            self.assertFalse(failed["passed"])
            self.assertEqual(len(failed["steps"]),2)
            self.assertEqual(failed["error"],"中断")

    def test_loopback_usage(self):
        with HTTPServer(("127.0.0.1",0),FakeModel) as server:
            server.seen=[]
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                report=sample.run("fixture",server.server_port)
                self.assertTrue(report["passed"],report["checks"])
                self.assertEqual(report["usage"]["responses"],3)
                self.assertEqual(len(server.seen),3)
            finally:
                server.shutdown()
                worker.join(3)


class StoredRevision(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path=Path(tmp.name)/"demo.db"
        seed(path)
        self.app=Studio(path)
        self.version=self.app.request({"route":"state"})["version"]
        self.app.request(dict(route="write-config",version=self.version,model="local",port=1234))
        self.options=dict(view="author",goal=sample.GOAL,initial=sample.SAMPLE,loop=True,castRules=sample.CAST)

    def call(self,name,**fields):
        return self.app.request(dict(route="agent-"+name,version=self.version,**fields))

    def test_full_and_pasted_automatic_ticket_limits(self):
        for pasted in (True,False):
            options=dict(self.options)
            replies=[sample.fixture(None,s) for s in ("audit","revise","recheck")]
            if not pasted:
                del options["initial"]
                replies=[*[json.dumps(dict(stage=s,text="先看凭条。",refs=[],proposals=[])) for s in ("plan","outline")],
                         sample.SAMPLE,*replies]
            preview=self.call("preview",**options)
            self.assertEqual(len(preview["instructions"]),len(replies))
            self.assertEqual(preview["job"]["budget"],len(replies))
            with patch("novel_agent.assistant.complete",side_effect=replies) as model:
                r=self.call("start",ticket=preview["ticket"],mode="auto")
                while r["ticket"]:
                    r=self.call("step",ticket=r["ticket"])
                self.assertEqual(model.call_count,3 if pasted else 6)
            job=self.call("get",id=r["job"]["id"])
            self.assertFalse(job["stale"])
            self.assertEqual(len(job["loopReport"]["changes"]),2)
            branch=self.call("branch",id=job["id"],count=len(job["steps"]),index=len(job["steps"])-2,
                             answer=job["steps"][-2]["output"].replace("眯起眼睛","低头看了看"))
            self.assertEqual(branch["remaining"],["recheck"])
            self.assertNotIn("edits",branch["steps"][-1])
            self.assertNotEqual(job["steps"][-2]["output"],branch["steps"][-1]["output"])
            self.assertEqual(self.call("get",id=job["id"]),job)

    def test_manual_storage_and_ticket_retry(self):
        preview=self.call("preview",**self.options)
        self.assertEqual(list(preview["instructions"]),["audit","revise","recheck"])
        result=self.call("start",ticket=preview["ticket"],mode="manual",answer=sample.fixture(None,"audit"))
        job=result["job"]
        preview=self.call("preview",id=job["id"],count=2)
        with self.assertRaises(ValueError):
            self.call("start",ticket=preview["ticket"],mode="manual",answer="整篇重写")
        result=self.call("start",ticket=preview["ticket"],mode="manual",answer=sample.fixture(None,"revise"))
        self.assertEqual(result["job"]["budget"],1)
        self.assertIn("林牧",result["job"]["steps"][-1]["output"])

    def test_failed_patch_saves_diagnostic_but_no_text_or_extra_call(self):
        preview=self.call("preview",**self.options)
        result=self.call("start",ticket=preview["ticket"],mode="manual",answer=sample.fixture(None,"audit"))
        key=result["job"]["id"]
        preview=self.call("preview",id=key,count=2)
        response=self.call("start",ticket=preview["ticket"],mode="auto")
        invalid=json.dumps(dict(edits=[edit("T2",1,"玻璃窗下","不应存入任务")]))
        with patch("novel_agent.assistant.complete",return_value=invalid) as model:
            with self.assertRaisesRegex(ValueError,"引文范围"):
                self.call("step",ticket=response["ticket"])
            self.assertEqual(model.call_count,1)
        job=self.call("get",id=key)
        self.assertNotIn("不应存入任务",str(job))
        self.assertEqual(job["repairFailure"],dict(code="scope",target="T2",line=1,expected=2))
        self.assertEqual(job["remaining"],["revise","recheck"])
        retry=self.call("preview",id=key,count=2)
        self.assertEqual(json.loads(retry["messages"][-1]["content"])["retryHint"]["target"],"T2")
        result=self.call("start",ticket=retry["ticket"],mode="manual",answer=sample.fixture(None,"revise"))
        self.assertNotIn("repairFailure",result["job"])
