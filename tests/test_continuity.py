"""End-to-end continuity, scope, partial model errors and disposable serial probes."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import api_check, continuity, creator, editor, serial, validation, writing
from novel_agent.archive import archive
from novel_agent.signals import parse
from novel_agent.ledger import Ledger
from novel_agent.studio import chapter, Studio


class Handoff(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"novel.db"
        validation.initialize(self.path,curated=True)
        self.db = Ledger(self.path)
        self.addCleanup(self.db.db.close)

    def prepare(self, **kw):
        return creator.prepare(self.db,dict(dict(at="dusk",view="author",goal="续写交班。"),**kw))

    def test_only_current_author_facts_are_used(self):
        job = self.prepare()
        table = job["continuity"]
        self.assertEqual([s["value"] for s in table["states"]],["存放于柜子"])
        self.assertEqual([s["action"] for s in table["completed"]],["交接","存放"])
        rid = next(e["ref"] for e in job["evidence"] if e.get("id")=="storage")
        self.assertEqual(table["states"][0]["ref"],rid)
        self.assertNotIn("孔雀纹",str(creator.prompt(job)))
        self.assertNotIn("末班船",str(table))
        role = self.prepare(view="character:沈遥",continuity=table)
        self.assertEqual(role["continuity"],{})
        self.assertNotIn("银钥匙",str(creator.prompt(role)))
        self.assertNotIn("continuity",json.loads(creator.prompt(role)[1]["content"]))
        self.assertEqual(self.prepare(at=None)["continuity"],{})
        self.assertEqual(editor.prepare(self.db,dict(title="自由审稿",body="顾桥拿着银钥匙。"))["issues"],[])
        for view in ("author","character:沈遥"):
            msg = writing.compose(self.db,dict(at="dusk",mode="draft",request="续写",view=view))
            ctx = json.loads(msg["messages"][1]["content"])["context"]
            self.assertEqual("continuity" in ctx,view=="author")

    def test_replay_not_hidden_by_restored_final_state(self):
        text="夜风忽然灌进来。\n\n顾桥掌心里攥着那枚银钥匙，齿槽硌着指腹。\n\n顾桥转回身，把银钥匙放进柜子，锁舌落位。"
        r=editor.prepare(self.db,dict(at="dusk",title="重放",body=text))
        self.assertEqual([i["line"] for i in r["issues"]],[3,5])
        for i in r["issues"]:
            self.assertIn(i["quote"],text.splitlines()[i["line"]-1])
            self.assertEqual(i["kind"],"question")
            self.assertEqual(i["refs"],["R4"])
        self.assertIn("物件缺少取出过程",str(editor.messages(r)))

    def test_actions_in_order_recaps_and_pronouns(self):
        window = self.prepare()["continuity"]
        for body in ("“顾桥握着银钥匙。”", "他问：“顾桥握着银钥匙？”", "顾桥没有拿着银钥匙。",
                     "顾桥没把银钥匙锁进柜子。","顾桥未取出银钥匙。","银钥匙仍锁在柜子里。",
                     "她记得顾桥把银钥匙锁进柜子。", "银钥匙仍在柜子里。", "顾桥打开柜门，取出银钥匙。他攥着银钥匙。",
                     "顾桥从柜里取出银钥匙。顾桥把银钥匙锁进柜子。", "顾桥手里攥着铜钥匙。"):
            with self.subTest(body=body):
                self.assertFalse(continuity.review(window,body)["issues"])
        for body in ("她握着银钥匙。","顾桥用银钥匙打开门。","顾桥把银钥匙交给沈遥。",
                     "顾桥从箱子里取出银钥匙。","顾桥再次把银钥匙锁进柜子。"):
            with self.subTest(body=body):
                self.assertTrue(continuity.review(window,body)["issues"])
        issues=continuity.review(window,"顾桥从柜子里取出银钥匙。\n顾桥把银钥匙交给沈遥。\n顾桥握着银钥匙。")["issues"]
        self.assertEqual([(i["line"],i["other"],i["refs"]) for i in issues],[(3,2,[])])
        self.assertEqual(window,self.prepare()["continuity"])

    def test_action_repetition_in_excerpt_only_on_request(self):
        docs=self.db.docs()
        docs["dusk"]=chapter("dusk","交班",1,validation.SOURCE+"\n沈遥推开铁门。")
        self.db.sync_documents(self.db.book,docs,apply=True)
        body="沈遥推开铁门。"
        self.assertFalse(continuity.review(self.prepare()["continuity"],body)["issues"])
        j=self.prepare(excerpt=True)
        issue,=continuity.review(j["continuity"],body)["issues"]
        self.assertEqual(issue["title"],"重演断点动作")
        self.assertEqual(issue["refs"],[j["evidence"][-1]["ref"]])
        review=editor.prepare(self.db,dict(at="dusk",title="重复开门",body=body,excerpt=True))
        self.assertEqual(review["issues"][0]["title"],"重演断点动作")
        self.assertEqual(review["evidence"][-1]["layer"],"excerpt")
        with self.assertRaises(ValueError):
            editor.prepare(self.db,dict(title="错误范围",body=body,excerpt=True))

    def test_old_chapter_edit_and_candidate_do_not_become_current(self):
        original=self.prepare()
        saved=editor.prepare(self.db,dict(at="dusk",title="测试",body="顾桥攥着银钥匙。"))
        docs=self.db.docs()
        docs["dusk"]=chapter("dusk","交班",1,validation.SOURCE.replace(validation.STORAGE,"顾桥走进库房。"))
        self.db.sync_documents(self.db.book,docs,apply=True)
        self.db.propose(dict(book=self.db.book,notes=[dict(id="new",doc="dusk",layer="fact",
            text="顾桥走进库房。",quote="顾桥走进库房。")]))
        self.assertTrue(creator.stale(self.db,original))
        self.assertTrue(editor.stale(self.db,saved))
        fresh=self.prepare()
        self.assertNotIn("柜子",str(fresh))
        self.assertNotIn("库房",str(fresh))
        self.db.decide(["new"],"accept")
        self.assertIn("在库房",str(self.prepare()["continuity"]))

    def test_latest_before_ranking_and_same_line_order(self):
        with Ledger(Path(self.path.parent)/"long.db",create=True) as db:
            early=["沈遥把木盒交给顾桥。","顾桥把木盒锁进柜子。"]
            fillers=[f"今晚的交接编号为{i}。" for i in range(65)]
            docs={"c1":chapter("c1","起点",1,"".join(early)), "c2":chapter("c2","终点",2,"\n".join(fillers))}
            db.sync_documents("测试",docs,apply=True)
            rows=[dict(id="k"+str(i),doc="c1" if i<2 else "c2",layer="fact",text=t,quote=t)
                  for i,t in enumerate([*reversed(early),*fillers])]
            db.decide(db.propose(dict(book=db.book,notes=rows)),"accept")
            job=creator.prepare(db,dict(view="author",at="c2",goal="继续写今晚的交接编号。"))
            self.assertLessEqual(job["used"],32)
            self.assertEqual(job["continuity"]["states"][0]["value"],"存放于柜子")
            self.assertEqual(job["continuity"]["completed"],[])

    def test_offline_ingest_distinguishes_roles_and_body_part(self):
        with Ledger(Path(self.path.parent)/"people.db",create=True) as db:
            lines=["记者周岚走进车站。","修复师周岚走进仓库。","周岚走进旅馆。","顾桥左臂受伤。"]
            db.sync_documents("双名",{"c":chapter("c","起点",1,"\n".join(lines))},apply=True)
            archive(db)
            self.assertTrue(all(r["status"]=="pending" for r in db.notes().values()))
            db.decide(list(db.notes()),"accept")
            window=creator.prepare(db,dict(view="author",at="c",goal="下一步"))["continuity"]
            current={e["name"]:e["value"] for e in window["states"]}
            self.assertEqual(current,{"记者周岚":"在车站","修复师周岚":"在仓库","顾桥":"左臂受伤"})

    def test_next_step_rechecks_current_text_only(self):
        job=self.prepare()
        outline="顾桥收下沈遥交来的银钥匙，把钥匙锁进柜子。"
        job["steps"]=[dict(stage="plan",output="写顾桥。"), dict(stage="outline",output=outline)]
        self.assertIn("核对物件是否重复取得",str(creator.prompt(job)))
        job["steps"].append(dict(stage="draft",output="顾桥握着银钥匙。"))
        audit=json.loads(creator.prompt(job)[1]["content"])
        self.assertIn("draft",audit["continuityHints"])
        job["steps"].extend([dict(stage="audit",output=dict(issues=[])),dict(stage="revise",output="顾桥摸着柜门。")])
        job["spec"]["repair"]=True
        job["steps"][3]["output"]["issues"].append(dict(kind="conflict"))
        recheck=json.loads(creator.prompt(job)[1]["content"])
        self.assertNotIn("draft",recheck["continuityHints"])
        self.assertNotIn("顾桥握着银钥匙。",str(recheck))


class ProseVariants(unittest.TestCase):
    def test_handoff_needs_a_matching_receiver_and_object(self):
        offer="林牧把铜钥匙递到顾桥面前。"
        received="顾桥伸手接住铜钥匙"
        for middle in ("","\n","窗外闪过一道光。"):
            row,=[e for line,e in continuity.events(offer+middle+received+"。") if e]
            self.assertEqual((row["action"],row["actor"],row["value"]),("交接","林牧","顾桥持有"))
            self.assertEqual((row["offer"],row["text"]),(offer[:-1],received))
        for end in ("","顾桥没有接住铜钥匙。","顾桥接过银钥匙。","沈遥接过铜钥匙。",
                    "次日，顾桥接住铜钥匙。","林牧收回手。顾桥接过铜钥匙。",
                    "顾桥拒绝了。顾桥接住铜钥匙。","“顾桥接住铜钥匙。”"):
            with self.subTest(end=end):
                self.assertFalse(any(e and e["action"]=="交接" for _,e in continuity.events(offer+end)))

    def test_no_body_part_as_object_and_pocket_does_not_transfer_ownership(self):
        for body in ("顾桥用右手打开柜子。","顾桥用左臂推开门。"):
            self.assertIsNone(parse(body))
            self.assertFalse(list(continuity.events(body)))
        self.assertEqual(parse("顾桥用铜钥匙打开柜子。")["parts"]["item"]["name"],"铜钥匙")
        line="顾桥把铜钥匙收进自己的衣袋。"
        window=continuity.project([dict(id="k",layer="fact",pos=1,line=1,text=line)],1,"铜钥匙")
        self.assertEqual(serial.state(window,"物件","铜钥匙"),"顾桥持有")
        self.assertEqual(window["states"][0]["container"],"衣袋")

    def test_offline_archive_preserves_receipt_as_an_independent_fact(self):
        with Ledger(create=True) as db:
            text="顾桥用右手打开木柜。\n顾桥把铜钥匙递到林牧面前。\n林牧伸手接住铜钥匙。"
            db.sync_documents("测试",{"a":chapter("a","交接",1,text)},apply=True)
            archive(db)
            rows=db.notes()
            self.assertTrue(all(n["status"]=="pending" for n in rows.values()))
            db.decide(list(rows),"accept")
            tab=creator.prepare(db,dict(view="author",at="a",goal="继续"))["continuity"]
            self.assertEqual(serial.state(tab,"物件","铜钥匙"),"林牧持有")
            self.assertIsNone(serial.state(tab,"物件","右手"))

    def test_two_beats_must_really_end_the_text(self):
        for ending in ("笃。笃。","门后——\n笃。\n笃。","“叩。叩。”","咚，咚。","门外响起两声轻叩。"):
            self.assertTrue(validation.ending(ending),ending)
        for ending in ("笃。","笃。笃。笃。","笃笃笃。","笃。笃。她站起身。","笃。窗开了。笃。"):
            self.assertFalse(validation.ending(ending),ending)

    def test_reject_same_line_stage_contamination(self):
        for body in ("方案：先等船。细纲：①推门。","先等船；场景细纲：第一场。","人物停步。**正文**：她说。"):
            with self.assertRaisesRegex(ValueError,"夹带"):
                creator.check_body("plan",body)
        creator.check_body("plan","选择等船。细纲里还可以处理时间差。")
        creator.check_body("draft","他问道：“方案：你是这么写的吗？”")


class MixedReview(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        validation.initialize(self.path,curated=True)
        self.app=Studio(self.path)
        self.v=self.app.request(dict(route="state"))["version"]
        self.call("write-config",model="fixture",port=1234)

    def call(self,route,**kw):
        return self.app.request(dict(route=route,version=self.v,**kw))

    def test_editor_persists_only_supported_rows(self):
        p=self.call("editor-preview",at="dusk",title="测试",body=validation.ERROR)
        item=dict(area="logic",kind="conflict",title="交接",line=1,quote="从未交给顾桥",reason="交接",fix="修改",refs=["R1"])
        bad=[dict(item,refs=["R99"]),dict(item,refs=["R2"]),dict(item,line=4),dict(item,refs=["R1","R1"]),[]]
        reply=json.dumps(dict(assessment={k:"已核对" for k in editor.AREAS},issues=[bad[0],item,*bad[1:]]))
        with patch("novel_agent.assistant.complete",return_value=reply):
            saved=self.call("editor-save",ticket=p["ticket"],mode="model")
        self.assertEqual([i["index"] for i in saved["excluded"]],[1,3,4,5,6])
        self.assertEqual(saved["excluded"][0]["eligible"],["R1","R4"])
        self.assertEqual(saved["excluded"][0]["refs"],["R99"])
        self.assertEqual(len([i for i in saved["issues"] if i["origin"]=="deep"]),1)
        later=self.call("editor-get",id=saved["id"])
        self.assertEqual(later["excluded"],saved["excluded"])
        with self.assertRaises(ValueError):
            self.call("editor-mark",id=later["id"],rev=later["rev"],index=len(later["issues"]),decision="accept")

    def execute(self, mixed):
        p=self.call("agent-preview",at="dusk",view="author",goal="续写",repair=True)
        result=self.call("agent-start",ticket=p["ticket"],mode="auto")
        stages=[json.dumps(dict(stage=s,text="写交班",proposals=[],refs=[])) for s in ("plan","outline")]
        valid=dict(kind="conflict",quote="从未交给顾桥",evidence=["R1"],reason="和交接冲突",fix="核对交接")
        invalid=dict(valid,fix="禁止泄漏的无效意见",evidence=["R2"])
        question=dict(valid,kind="question",fix="禁止执行的猜测",evidence=[])
        issues=[invalid,question,valid] if mixed else [invalid]
        audit=json.dumps(dict(summary="不能当修订指令的摘要",issues=issues))
        with patch("novel_agent.assistant.complete",side_effect=[*stages,validation.ERROR,audit,
                   "顾桥在门边等。",json.dumps(dict(summary="完成",issues=[]))]) as model:
            while result["ticket"]:
                result=self.call("agent-step",ticket=result["ticket"])
        return result["job"],model

    def test_revision_only_gets_supported_conflicts(self):
        job,model=self.execute(True)
        self.assertEqual(len(job["steps"]),6)
        self.assertEqual(job["steps"][3]["output"]["excluded"][0]["index"],1)
        content=json.loads(model.call_args_list[4].args[0][1]["content"])
        self.assertNotIn("禁止",str(content))
        self.assertNotIn("摘要",str(content))
        self.assertEqual(len(content["candidate"]["audit"]["issues"]),1)
        self.assertEqual(content["candidate"]["audit"]["issues"][0]["evidence"],["R1"])

    def test_unsupported_model_citation_does_not_schedule_repair(self):
        job,model=self.execute(False)
        self.assertEqual(model.call_count,4)
        self.assertEqual(job["steps"][-1]["output"]["issues"],[])
        self.assertEqual(len(job["steps"][-1]["output"]["excluded"]),1)
        self.assertEqual(job["remaining"],[])


class SerialTests(unittest.TestCase):
    def test_serial_pair_does_not_require_a_canonical_phrase(self):
        chapters=[serial.SCENES[0][1],"顾桥用右手打开柜子。顾桥从柜中拿出银钥匙。顾桥把银钥匙收进自己的衣袋。",
                  "顾桥用右手探进衣袋，摸出银钥匙。顾桥把银钥匙递到沈遥面前。沈遥伸手接住银钥匙。"]
        with patch("novel_agent.assistant.call_local",side_effect=chapters):
            report=serial.run("fixture")
        self.assertTrue(report["passed"],report["checks"])
        last=report["chapters"][-1]
        self.assertEqual(last["changes"][0]["action"],"交接")
        self.assertFalse(any(e["name"]=="右手" for e in last["states"]))
        self.assertEqual(serial.state({"states":last["after"]},"物件","银钥匙"),"沈遥持有")
        with patch("novel_agent.assistant.call_local",side_effect=[*chapters[:2],"顾桥把银钥匙递到沈遥面前。"]):
            self.assertFalse(serial.run("fixture")["passed"])

    def test_gui_offline_does_not_contact_provider_or_read_profile(self):
        with tempfile.TemporaryDirectory() as tmp, patch("novel_agent.provider.chat") as chat, \
                patch("novel_agent.assistant.complete") as model,patch("novel_agent.provider.validate_key") as key:
            out=api_check.run_test("","","","continuity",Path(tmp),None)
            report=json.loads(out.read_text(encoding="utf-8"))
            self.assertTrue(report["passed"],report)
            self.assertEqual(report["usage"]["responses"],0)
            for call in (chat,model,key):
                call.assert_not_called()

    def test_three_drafts_advance_without_future_leak(self):
        with patch("novel_agent.assistant.call_local",side_effect=[s[1] for s in serial.SCENES]) as mock:
            result=serial.run("fixture")
        self.assertTrue(result["passed"],result)
        self.assertEqual(mock.call_count,3)
        calls=[json.loads(c.args[0][1]["content"]) for c in mock.call_args_list]
        self.assertNotIn("顾桥从柜子里取出银钥匙",str(calls[:2]))
        self.assertIn("顾桥从柜子里取出银钥匙",str(calls[2]))
        self.assertEqual(serial.state({"states":result["chapters"][-1]["after"]},"物件","银钥匙"),"沈遥持有")

    def test_drift_stops_before_next_call(self):
        with patch("novel_agent.assistant.call_local",return_value="沈遥走进值班室。顾桥手里攥着银钥匙。") as mock:
            result=serial.run("fixture")
        self.assertFalse(result["passed"])
        self.assertEqual(mock.call_count,1)
        self.assertNotIn("after",result["chapters"][0])
        with self.assertRaises(ValueError):
            serial.run(endpoint="https://example.invalid/v1")

    def test_pronoun_and_unrelated_prop_do_not_erase_known_owner(self):
        chapters = ["沈遥走进值班室。沈遥握着红铅笔。",
                    "顾桥从柜中取出银钥匙。他握着银钥匙。", "顾桥把银钥匙交给沈遥。"]
        with patch("novel_agent.assistant.call_local",side_effect=chapters):
            report=serial.run("fixture")
        self.assertTrue(report["passed"],report)

    def test_serial_api_runner_with_mock_provider_and_meter(self):
        from novel_agent import usage
        steps=iter(serial.SCENES)
        def generate(messages,model,endpoint):
            usage.observe({"usage":{"prompt_tokens":50,"completion_tokens":10}},model,endpoint)
            return next(steps)[1]
        with tempfile.TemporaryDirectory() as tmp, patch("novel_agent.provider.chat",side_effect=generate):
            path=api_check.run_test("https://example.invalid/v1","test-placeholder","fixture",
                                    "serial",Path(tmp),None,["2","3"])
            raw=path.read_text(encoding="utf-8")
            self.assertNotIn("test-placeholder",raw)
            result=json.loads(raw)
            self.assertTrue(result["passed"])
            self.assertEqual(result["usage"]["responses"],3)
            self.assertEqual(result["usage"]["total"],180)
