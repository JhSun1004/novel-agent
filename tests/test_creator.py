import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent.creator import select_records
from novel_agent.ledger import Ledger
from novel_agent.studio import Conflict, Studio, seed

DRAFT = "她从没拿到过木盒。"
FIXED = "她想起了昨天的木盒。"
CLEAN = json.dumps({"summary":"未发现其他问题。","issues":[]})


def reply(stage, text):
    return json.dumps(dict(stage=stage,text=text,refs=[],proposals=[]))


def pair(plan="案",outline="纲"):
    return [reply("plan",plan),reply("outline",outline)]


def report(kind="conflict", quote="从没拿到过木盒", refs=("R1",)):
    return json.dumps({"summary":"检查了交接。","issues":[dict(kind=kind,quote=quote,
        reason="前一章已交付。",evidence=refs,fix="保留交接。")]},ensure_ascii=False)


class CreatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/"db.sqlite"
        seed(self.db)
        self.app = Studio(self.db)
        self.before = self.app.request({"route":"state"})
        self.version = self.before["version"]
        mock = patch("novel_agent.assistant.call_local")
        self.model = mock.start()
        self.addCleanup(mock.stop)

    def call(self, name, **fields):
        return self.app.request(dict(route="agent-"+name, version=self.version, **fields))

    def setup_model(self, name="fixture"):
        self.app.request(dict(route="write-config",model=name,port=1234,version=self.version))

    def preview(self, **fields):
        options = dict(at="drawer",view="author",goal="追查木盒",repair=True)
        return self.call("preview", **{**options, **fields})

    def start(self, preview, mode="auto", **fields):
        return self.call("start",ticket=preview["ticket"],mode=mode,**fields)

    def finish(self, result):
        while result["ticket"]:
            result = self.call("step",ticket=result["ticket"],messages=["恶意替换消息"],stage="revise")
        return result["job"]

    def resume(self, job):
        return self.call("preview",id=job["id"],count=len(job["steps"]))

    def inputs(self):
        return [json.loads(call.args[0][1]["content"]) for call in self.model.call_args_list]

    def test_goal_ranking_and_parents_before_recency_cut(self):
        rows = [dict(text=t, id=str(i), pos=i+1) for i,t in enumerate(
            ["师傅拿来一本账簿。","申领银梭的期限已过。"]+["夜市灯火通明。"]*100)]
        chosen = select_records(rows,"银梭去了哪里",{"1":{"needs":["0","missing"]}},limit=3)
        self.assertEqual([(r["id"],why) for r,why in chosen],
                         [("0","关联前提"),("1","目标相关"),("101","近期记录")])
        self.assertNotIn("1",[r["id"] for r,_ in select_records(rows,"银梭",{"1":{"needs":["0"]}},limit=1)])
        self.assertEqual(select_records(rows,"夜市",{},budget=2),[])

    def test_isolation_cutoff_focus_and_complete_messages(self):
        p = self.preview(at="arrival",evidence=[{"text":"浏览器伪造"}])
        self.assertNotIn("阿翎",str(p))
        self.assertNotIn("浏览器伪造",str(p))
        f = self.preview(focus="p928e48bfff7ae56a")
        self.assertIn("底片",str(f))
        self.assertNotIn("旧报纸",str(f))
        self.assertTrue(all("focus" in r for r in f["job"]["evidence"]))
        self.setup_model()
        self.model.side_effect = [*pair("方案","细纲"),DRAFT,CLEAN]
        p = self.preview(view="person:pd3ff6993a041565c:阿翎")
        self.finish(self.start(p))
        for m in self.inputs():
            self.assertIn("旧报纸",str(m))
            for hidden in ("记者","底片","pd3ff","drawer","author_only","quote"):
                self.assertNotIn(hidden,str(m))
        for extra in (dict(plans=True),dict(excerpt=True),dict(focus="p928e48bfff7ae56a")):
            with self.assertRaises(ValueError):
                self.preview(view="person:pd3ff6993a041565c:阿翎",**extra)
        with self.assertRaises(ValueError):
            self.preview(view="reader")

    def test_zero_calls_until_confirmation_and_local_manual_save(self):
        p = self.preview()
        self.assertEqual([r["id"] for r in self.call("list")["runs"]],["wooden-box"])
        with self.assertRaisesRegex(ValueError,"配置"):
            self.start(p)
        result = self.start(self.preview(),mode="save")
        self.assertFalse(result["ticket"])
        p = self.resume(result["job"])
        self.start(p,mode="manual",answer="先查桌上的纸条。")
        with self.assertRaises(ValueError):
            self.start(p,mode="manual",answer="重复录入")
        self.assertEqual(self.call("get",id=result["job"]["id"])["steps"][0]["model"],None)
        self.model.assert_not_called()
        self.assertEqual(self.before,self.app.request({"route":"state"}))

    def test_four_steps_stop_at_uncertainty_no_revision(self):
        self.setup_model()
        self.model.side_effect = [*pair(),DRAFT,report(kind="question",refs=[])]
        p = self.preview()
        self.assertEqual(p["job"]["budget"],6)
        job = self.finish(self.start(p))
        self.assertEqual(job["remaining"],[])
        self.assertEqual(self.model.call_count,4)
        self.assertEqual(self.model.call_args_list[0].args[0],p["messages"])
        self.assertEqual(self.inputs()[2]["candidate"],dict(plan="案",outline="纲"))
        self.assertEqual(self.inputs()[3]["candidate"],dict(plan="案",outline="纲",draft=DRAFT))
        size = len("".join(DRAFT.split()))
        self.assertEqual(job["lengths"]["draft"],size)
        self.assertEqual(self.inputs()[3]["manuscriptLength"],size)
        self.assertNotIn("恶意",str(self.inputs()))
        self.assertEqual(self.before,self.app.request({"route":"state"}))

    def test_repair_once_with_preserved_draft_even_if_still_in_conflict(self):
        self.setup_model()
        self.model.side_effect = [*pair(),DRAFT,report(),FIXED,report(quote="昨天")]
        job = self.finish(self.start(self.preview()))
        self.assertEqual([s["stage"] for s in job["steps"]],["plan","outline","draft","audit","revise","recheck"])
        self.assertEqual(job["steps"][2]["output"],DRAFT)
        self.assertEqual(self.inputs()[-1]["candidate"],dict(plan="案",outline="纲",revise=FIXED))
        self.assertEqual(job["budget"],0)
        with self.assertRaisesRegex(ValueError,"已经完成"):
            self.resume(job)
        self.assertEqual(self.call("get",id=job["id"]),job)
        self.assertEqual(self.before,self.app.request({"route":"state"}))

    def test_stop_choices(self):
        self.setup_model()
        self.model.side_effect = [*pair("方案","细纲"),*pair(),DRAFT,report()]
        a = self.finish(self.start(self.preview(stop="outline")))
        self.assertEqual(len(a["steps"]),2)
        self.assertFalse(a["spec"]["repair"])
        b = self.finish(self.start(self.preview(repair=False)))
        self.assertEqual(len(b["steps"]),4)
        self.assertEqual(b["budget"],0)

    def test_invalid_audit_does_not_trigger_repairs(self):
        self.setup_model()
        self.model.side_effect = [*pair(),DRAFT,"invalid"]
        with self.assertRaisesRegex(ValueError,"JSON"):
            self.finish(self.start(self.preview()))
        key = self.call("list")["runs"][0]["id"]
        saved = self.call("get",id=key)
        self.assertEqual(saved["remaining"],["audit"])
        for raw in [report(quote="无此原句"), report(refs=["R9000"]), report(refs=[]),
                    report(refs=["R2"]), report(kind="command"), "{}", " "]:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.start(self.resume(saved),mode="manual",answer=raw)
        self.assertEqual(self.model.call_count,4)
        self.assertEqual(self.call("get",id=key),saved)
        self.model.side_effect = ["\x60\x60\x60json\n"+CLEAN+"\n\x60\x60\x60"]
        job = self.finish(self.start(self.resume(saved)))
        self.assertEqual(job["remaining"],[])
        self.assertEqual(self.model.call_count,5)

    def test_cross_session_edit_forks_before_outline(self):
        self.setup_model()
        self.model.side_effect = [*pair("方案甲","旧细纲"),DRAFT,CLEAN,reply("outline","新细纲"),FIXED,CLEAN]
        prev = self.finish(self.start(self.preview()))
        self.app = Studio(self.db)
        branch = self.call("branch",id=prev["id"],count=4,index=0,answer="方案乙")
        self.assertEqual(branch["parent"],prev["id"])
        self.assertEqual(branch["remaining"],["outline","draft","audit"])
        updated = self.finish(self.start(self.resume(branch)))
        self.assertEqual(updated["steps"][1]["output"],"新细纲")
        self.assertEqual(self.inputs()[4]["candidate"],dict(plan="方案乙"))
        self.assertNotIn("旧细纲",str(self.inputs()[4:]))
        self.assertEqual(self.call("get",id=prev["id"]),prev)
        with self.assertRaises(ValueError):
            self.call("branch",id=prev["id"],count=4,index=3,answer="假报告")

    def test_ticket_expiry_wrong_stage_and_replay(self):
        self.setup_model()
        p = self.preview()
        with patch("novel_agent.creator.time.monotonic",return_value=10**20), self.assertRaises(ValueError):
            self.start(p)
        with self.assertRaises(ValueError):
            self.call("step",ticket=self.preview()["ticket"])
        self.model.return_value = reply("plan","方案")
        step = self.start(self.preview(),mode="once")
        self.assertEqual(self.finish(step)["remaining"][0],"outline")
        with self.assertRaises(ValueError):
            self.finish(step)
        self.assertEqual(self.model.call_count,1)

    def test_cancel_before_and_during_model_call(self):
        self.setup_model()
        first = self.start(self.preview())
        self.assertTrue(self.call("cancel",ticket=first["ticket"])["canceled"])
        with self.assertRaises(ValueError):
            self.finish(first)
        self.model.assert_not_called()
        second = self.start(self.resume(first["job"]))
        def interrupt(*args):
            self.assertTrue(self.call("cancel",ticket=second["ticket"])["canceled"])
            return "这一步作废"
        self.model.side_effect = interrupt
        with self.assertRaisesRegex(ValueError,"暂停"):
            self.finish(second)
        self.assertFalse(self.call("get",id=second["job"]["id"])["steps"])
        self.assertFalse(self.call("cancel",ticket=second["ticket"])["canceled"])

    def test_concurrent_tab_cannot_generate_same_step_twice(self):
        self.setup_model()
        first = self.start(self.preview(),mode="once")
        second = self.start(self.resume(first["job"]),mode="once")
        def duplicate(*args):
            with self.assertRaisesRegex(ValueError,"已在运行"):
                self.finish(second)
            return reply("plan","保留第一份结果")
        self.model.side_effect = duplicate
        job = self.finish(first)
        self.assertEqual(self.model.call_count,1)
        self.assertEqual(job["steps"][0]["output"],"保留第一份结果")

    def test_manual_invalid_input_can_be_fixed_in_place(self):
        p = self.preview()
        with self.assertRaises(ValueError):
            self.start(p,mode="manual",answer="  ")
        job = self.start(p,mode="manual",answer="从访客的签名开始。")["job"]
        self.assertEqual(len(job["steps"]),1)
        with self.assertRaises(ValueError):
            self.start(p,mode="manual",answer="重复保存")
        self.model.assert_not_called()

    def test_version_change_during_inference_makes_previous_steps_read_only(self):
        self.setup_model()
        self.model.return_value = reply("plan","方案甲")
        first = self.finish(self.start(self.preview(),mode="once"))
        def change(*args):
            with Ledger(self.db) as db:
                db.decide(["demo-reader"],"retire",reason="测试撤回")
            return "过时的细纲"
        self.model.side_effect = change
        with self.assertRaises(Conflict):
            self.finish(self.start(self.resume(first)))
        self.version = self.app.request({"route":"state"})["version"]
        saved = self.call("get",id=first["id"])
        self.assertTrue(saved["stale"])
        self.assertEqual(len(saved["steps"]),1)
        with self.assertRaisesRegex(ValueError,"旧任务"):
            self.resume(saved)
        with self.assertRaises(ValueError):
            self.call("branch",id=first["id"],count=1,index=0,answer="不得延用")

    def test_model_and_concurrent_task_change(self):
        self.setup_model()
        p = self.preview()
        self.setup_model("other")
        with self.assertRaises(Conflict):
            self.start(p)
        task = self.start(self.preview(),mode="save")["job"]
        stale = self.start(self.resume(task))
        self.start(self.resume(task),mode="manual",answer="新方案")
        with self.assertRaises(Conflict):
            self.finish(stale)
        self.model.assert_not_called()
        active = self.start(self.resume(self.call("get",id=task["id"])))
        def change_model(*args):
            self.setup_model("third")
            return "旧模型生成的内容"
        self.model.side_effect = change_model
        with self.assertRaises(Conflict):
            self.finish(active)
        self.assertEqual(len(self.call("get",id=task["id"])["steps"]),1)

    def test_invalid_scope_empty_and_limits(self):
        for kwargs in [dict(goal=" "),dict(goal="a"*4001),dict(stop="publish"),dict(repair=1),
                       dict(at=None,excerpt=True),dict(at="missing"),dict(view="unknown")]:
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.preview(**kwargs)
        p = self.preview(at=None)
        self.assertEqual(p["job"]["evidence"],[])
        with self.assertRaises(ValueError):
            self.start(p,mode="manual",answer="b"*5001)
        self.assertEqual(len(self.call("list")["runs"]),1)

    def test_sample_valid_and_confined_to_temporary_book(self):
        example = self.call("get",id="wooden-box")
        self.assertFalse(example["stale"])
        self.assertEqual(len(example["steps"]),6)
        self.assertTrue(all(s["sample"] for s in example["steps"]))
        self.assertNotIn("十二。",str(self.preview()["messages"]))
        empty = self.db.parent/"empty.db"
        with Ledger(empty,create=True):
            pass
        app = Studio(empty)
        v = app.request({"route":"state"})["version"]
        self.assertEqual(app.request(dict(route="agent-list",version=v))["runs"],[])
        self.model.assert_not_called()

    def test_retrieval_includes_early_material_from_a_large_ledger(self):
        with Ledger(self.db) as db:
            docs = db.docs()
            d = docs["arrival"]
            from novel_agent.studio import chapter
            quotes = ["她在找银梭。"]+[f"街头的第{i}盏灯亮了。" for i in range(110)]
            docs["arrival"] = chapter("arrival","第一章",1,d["body"]+"\n"+"\n".join(quotes))
            db.sync_documents(db.book,docs,apply=True)
            notes = [dict(id="light"+str(i),doc="arrival",text=q,layer="fact",quote=q)
                     for i,q in enumerate(quotes)]
            db.propose({"book":db.book,"notes":notes})
            db.decide([n["id"] for n in notes],"accept")
        self.version = self.app.request({"route":"state"})["version"]
        j = self.preview(goal="谁拿走了银梭？",at="arrival")["job"]
        self.assertGreater(j["total"],100)
        self.assertLessEqual(j["used"],32)
        self.assertIn("她在找银梭。",str(j["evidence"]))
        self.assertNotIn("阿翎",str(j["evidence"]))
