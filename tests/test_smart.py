"""Local, synthetic close reading fixtures. Never call a real model."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent.archive import archive
from novel_agent.ledger import Ledger
from novel_agent.studio import chapter, Conflict, Studio

A = dict(topic="别名",text="赵棠自称青芒",quote="赵棠自称青芒。",people=["赵棠","青芒"])
B = dict(topic="认知",text="青芒怀疑来信是假的",quote="青芒怀疑来信是假的。",people=["青芒"],who="青芒")


def response(*notes):
    return json.dumps({"notes":notes},ensure_ascii=False)


class SmartTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"work.db"
        self.docs={
            "a":chapter("a","来客",1,"赵棠走进了茶馆。\n赵棠自称青芒。"),
            "b":chapter("b","来信",2,"青芒怀疑来信是假的。"),
            "c":chapter("c","结尾",3,"邮差回来了。"),
            "draft":chapter("draft","草稿",4,"未公开的细节。","draft")}
        with Ledger(self.path,create=True) as db:
            db.sync_documents("河谷",self.docs,apply=True)
        self.app=Studio(self.path)
        patcher=patch("novel_agent.assistant.complete",return_value=response(A))
        self.model=patcher.start()
        self.addCleanup(patcher.stop)

    def state(self):
        return self.app.request(dict(route="state"))

    def call(self,route,**params):
        return self.app.request(dict(route=route,version=self.state()["version"],**params))

    def setup_model(self,name="test"):
        self.call("write-config",model=name,port=1234)

    def plan(self,*ids):
        return self.call("smart-preview",ids=list(ids or ["a"]))

    def send(self,p,**more):
        return self.call("smart-step",ticket=p["ticket"],**more)

    def replace(self,body):
        self.docs["a"]=chapter("a","来客",1,body)
        with Ledger(self.path) as db:
            db.sync_documents("河谷",self.docs,apply=True)

    def test_preview_without_model_and_selection_boundaries(self):
        p=self.plan("b","a")
        self.assertIsNone(p["ticket"])
        self.assertTrue(p["blocked"])
        self.assertEqual([r["doc"] for r in p["parts"]],["a","b"])
        for text in ("未公开的细节","邮差回来了"):
            self.assertNotIn(text,str(p))
        self.assertNotIn("青芒怀疑",str(p["parts"][0]))
        self.assertNotIn("茶馆",str(self.plan("b")))
        for ids in (["draft"],["a","a"],["unknown"],[]):
            with self.assertRaises(ValueError):
                self.call("smart-preview",ids=ids)
        with self.assertRaises(ValueError):
            self.send(p)
        self.model.assert_not_called()

    def test_ticket_exact_input_and_pending_names(self):
        self.setup_model()
        p=self.plan()
        result=self.send(p,messages=["替换"],ids=["b"])
        self.assertEqual(self.model.call_args.args[0],p["parts"][0]["messages"])
        self.assertEqual(result["added"],1)
        self.assertIsNone(result["ticket"])
        st=self.state()
        self.assertEqual(result["version"],st["version"])
        self.assertEqual({m["name"] for m in st["index"]["mentions"].values()},set(A["people"]))
        self.assertFalse(st["index"]["cards"])
        note=next(iter(st["notes"].values()))
        self.assertEqual((note["smart"],note["line"],note["state"]),("别名",2,"pending"))
        with self.assertRaises(ValueError):
            self.send(p)
        self.assertEqual(self.plan()["skipped"],1)
        self.model.assert_called_once()

    def test_failed_second_step_and_resume_after_restart(self):
        self.setup_model()
        p=self.plan("a","b")
        step=self.send(p)
        self.assertTrue(step["ticket"])
        self.model.assert_called_once()
        self.model.return_value="invalid"
        with self.assertRaises(ValueError):
            self.send(step)
        self.assertEqual(len(self.state()["notes"]),1)
        self.app=Studio(self.path)
        left=self.plan("a","b")
        self.assertEqual((left["skipped"],len(left["parts"])),(1,1))
        self.model.return_value=response(B)
        self.send(left)
        notes=list(self.state()["notes"].values())
        self.assertTrue(any(n["layer"]=="character" and n["who"]=="青芒" for n in notes))
        self.assertFalse(self.plan("a","b")["parts"])

    def test_invalid_evidence_filtered_and_duplicate_skipped(self):
        self.setup_model()
        self.model.return_value=response(A,A,dict(A,people=["赵棠","石桥"]),B,dict(A,topic="未知"),
                                         dict(A,quote="赵棠走进了茶馆。\n赵棠自称青芒。"))
        result=self.send(self.plan())
        self.assertEqual((result["added"],result["duplicates"],len(result["warnings"])),(1,1,4))
        self.model.return_value=response(dict(B,who="邮差"))
        with self.assertRaises(ValueError):
            self.send(self.plan("b"))
        self.assertEqual(self.plan("b")["skipped"],0)

    def test_chunk_scope_and_two_short_tails(self):
        self.setup_model()
        self.replace("风"*13000+A["quote"])
        p=self.plan()
        self.assertEqual(len(p["parts"]),4)
        tail=json.loads(p["parts"][-1]["messages"][1]["content"])
        self.assertEqual([len(t) for t in tail["earlier"]],[480,480])
        with self.assertRaises(ValueError):
            self.send(p)
        self.assertFalse(self.state()["notes"])

    def test_changed_config_or_ticket_expiry_stops_before_call(self):
        self.setup_model()
        p=self.plan()
        self.setup_model("other")
        with self.assertRaises(Conflict):
            self.send(p)
        p=self.plan()
        self.app.smart.jobs[p["ticket"]]["expires"]=0
        with self.assertRaises(ValueError):
            self.send(p)
        self.model.assert_not_called()

    def test_change_during_request_cannot_commit(self):
        self.setup_model()
        def change(*args,**kwargs):
            self.replace("消息更正。")
            return response(A)
        self.model.side_effect=change
        with self.assertRaises(Conflict):
            self.send(self.plan())
        self.assertFalse(self.state()["notes"])

    def test_budget_prevents_extra_calls(self):
        self.setup_model()
        self.call("write-limits",service="127.0.0.1:1234",model="test",calls=1,action="save")
        self.assertIsNone(self.plan("a","b")["ticket"])
        self.send(self.plan())
        self.assertIsNone(self.plan("b")["ticket"])
        self.model.assert_called_once()

    def test_offline_pass_preserves_smart_review_and_rulings(self):
        self.setup_model()
        self.send(self.plan())
        key=next(iter(self.state()["notes"]))
        with Ledger(self.path) as db:
            archive(db)
            self.assertEqual(db.notes()[key]["status"],"pending")
            db.decide([key],"reject",reason="原句只是自称")
        self.setup_model("changed")
        self.assertEqual(self.send(self.plan())["added"],0)
        self.assertEqual(self.state()["notes"][key]["state"],"rejected")

    def test_change_earlier_chapter_holds_old_candidates(self):
        self.setup_model()
        self.model.return_value=response(B)
        self.send(self.plan("b"))
        old=next(iter(self.state()["notes"]))
        self.replace("来信另有出处。")
        self.assertTrue(self.state()["notes"][old]["reasons"])
        with Ledger(self.path) as db, self.assertRaises(ValueError):
            db.decide([old],"accept")
        self.send(self.plan("b"))
        self.assertEqual(self.state()["notes"][old]["state"],"superseded")
        self.assertEqual(sum(n["state"]=="pending" for n in self.state()["notes"].values()),1)
