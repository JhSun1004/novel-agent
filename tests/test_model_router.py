"""Model choices use isolated workbooks and synthetic replies only."""
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import usage, provider
from novel_agent.ledger import Ledger
from novel_agent.studio import Conflict, Studio, seed


def step(stage):
    return json.dumps(dict(stage=stage,text="打开信封",refs=[],proposals=[]))


class Routing(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=Path(tmp.name)/"studio.db"
        seed(self.db)
        self.app=Studio(self.db)
        self.version=self.app.request(dict(route="state"))["version"]
        mock=patch("novel_agent.assistant.complete",side_effect=AssertionError("unexpected generation"))
        self.model=mock.start()
        self.addCleanup(mock.stop)
        self.main=self.call("write-config",model="pro",port=1234)["pool"]["primary"]
        self.other=self.change("add",model="small",port=4321,prices=["2","8"])["entries"][-1]["id"]

    def call(self,route,**kw):
        return self.app.request(dict(route=route,version=self.version,**kw))

    def pool(self):
        return self.call("write-pool")

    def change(self,action,**body):
        return self.call("write-pool-"+action,stamp=self.pool()["stamp"],**body)["pool"]

    def enable(self,**groups):
        return self.change("save",primary=self.main,enabled=True,assignments=groups)

    def preview(self,mode="discuss",**body):
        return self.call("write-preview",request="找出下一步",at="drawer",mode=mode,view="author",**body)

    def agent(self):
        return self.call("agent-preview",at="drawer",goal="下一场",view="author",repair=True)

    def test_legacy_read_no_migration_and_saved_default(self):
        with Ledger(self.db) as book:
            book.db.execute("DROP TABLE saved_models")
            book.db.execute("DROP TABLE task_routing")
        self.assertEqual(self.pool()["primary"],self.main)
        self.assertEqual(self.preview()["model"],dict(model="pro",port=1234))
        with Ledger(self.db) as book:
            self.assertFalse(book.db.execute("SELECT 1 FROM sqlite_master WHERE name='saved_models'").fetchone())
        self.call("write-config",model="second",port=1234)
        self.assertEqual(len(self.pool()["entries"]),2)
        self.assertFalse(self.pool()["enabled"])
        self.assertEqual(self.preview()["model"]["model"],"second")

    def test_prices_before_any_use_and_exact_decimal(self):
        self.enable(plan=self.other)
        p=self.preview()["quote"]
        self.assertTrue(p["input"] and p["output"])
        self.assertEqual(Decimal(p["amount"])*1000000,2*p["input"]+8*p["output"])
        self.assertIsNone(self.preview("draft")["quote"]["amount"])
        self.assertFalse(self.call("write-usage")["rows"])
        self.model.assert_not_called()
        for bad in (["1"],["-1","0"],["","8"],["NaN","1"]):
            with self.assertRaises(ValueError):
                self.change("price",modelId=self.other,prices=bad)
        self.change("price",modelId=self.other,prices=[0,0])
        self.assertEqual(Decimal(self.preview()["quote"]["amount"]),0)

    def test_independent_tasks_and_one_shot(self):
        self.enable(archive=self.other,review=self.other)
        self.app=Studio(self.db)
        self.assertEqual(self.preview("audit")["quote"]["modelId"],self.other)
        self.assertEqual(self.preview("draft")["quote"]["modelId"],self.main)
        p=self.preview("draft",modelId=self.other)
        self.assertEqual(p["quote"]["reason"],"本次指定")
        self.model.side_effect=None
        self.model.return_value="草稿"
        self.call("write-send",ticket=p["ticket"],modelId=self.main,endpoint="https://example.invalid")
        self.assertEqual(self.model.call_args.kwargs,dict(model="small",port=4321))
        self.assertEqual(self.preview("draft")["quote"]["modelId"],self.main)
        with self.assertRaises(ValueError):
            self.preview("draft",modelId="unknown")
        for key in ["polish","expand","verify","continue"]:
            q=self.call("write-selection",task=key,selection="一封信。")["quote"]
            self.assertEqual(q["modelId"],self.other if key=="verify" else self.main)

    def test_smart_and_editor(self):
        self.enable(archive=self.other,review=self.other)
        p=self.call("smart-preview",ids=["arrival","drawer"])
        self.assertEqual(p["quote"]["calls"],len(p["parts"]))
        self.assertEqual(p["config"],dict(model="small",port=4321))
        self.assertEqual(p["quote"]["output"],len(p["parts"])*1500)
        e=self.call("editor-preview",body="信封里有张便条。",title="便条")
        self.assertGreater(e["literaryQuote"]["input"],e["quote"]["input"])
        self.assertEqual(e["config"]["model"],"small")
        self.enable()
        with self.assertRaises(Conflict):
            self.call("smart-step",ticket=p["ticket"])
        with self.assertRaises(ValueError):
            self.call("editor-save",ticket=e["ticket"],mode="model")
        self.model.assert_not_called()

    def test_continuous_uses_only_previewed_models(self):
        self.enable(plan=self.other,review=self.other)
        self.change("price",modelId=self.main,prices=["9","27"])
        p=self.agent()
        est=p["estimate"]
        self.assertEqual([q["modelId"] for q in est["rows"]],
                         [self.other,self.other,self.main,self.other,self.main,self.other])
        self.assertEqual(Decimal(est["total"]),sum(Decimal(q["amount"]) for q in est["rows"]))
        self.model.side_effect=[step("plan"),step("outline"),"她拿起信封。",
                                json.dumps(dict(summary="已核对。",issues=[]))]
        r=self.call("agent-start",ticket=p["ticket"],mode="auto")
        while r["ticket"]:
            r=self.call("agent-step",ticket=r["ticket"],model="other",port=12345)
        self.assertEqual([c.kwargs["port"] for c in self.model.call_args_list],[4321,4321,1234,4321])
        self.assertEqual([s["model"] for s in r["job"]["steps"]],["small","small","pro","small"])

    def test_mid_task_reassignment_and_price_change_invalidate(self):
        self.enable(plan=self.other)
        p=self.agent()
        self.assertIsNone(p["estimate"]["total"])
        r=self.call("agent-start",ticket=p["ticket"],mode="auto")
        self.model.side_effect=[step("plan")]
        r=self.call("agent-step",ticket=r["ticket"])
        self.enable(draft=self.other)
        with self.assertRaises(Conflict):
            self.call("agent-step",ticket=r["ticket"])
        p=self.preview("draft")
        self.change("price",modelId=self.other,prices=["4","5"])
        with self.assertRaises(Conflict):
            self.call("write-send",ticket=p["ticket"])
        self.model.assert_called_once()

    def test_repair_switches_back_for_recheck(self):
        self.enable(review=self.other)
        p=self.agent()
        conflict=dict(kind="conflict",quote="从没拿到过木盒",reason="前一章已交付。",
                      evidence=["R1"],fix="保留交接。")
        self.model.side_effect=[step("plan"),step("outline"),"她从没拿到过木盒。",
            json.dumps(dict(summary="核对交接。",issues=[conflict])),"她想起了昨天的木盒。",
            json.dumps(dict(summary="已核对。",issues=[]))]
        r=self.call("agent-start",ticket=p["ticket"],mode="auto")
        while r["ticket"]:
            r=self.call("agent-step",ticket=r["ticket"])
        self.assertEqual([c.kwargs["port"] for c in self.model.call_args_list],[1234,1234,1234,4321,1234,4321])

    def test_disconnected_later_service_stops_auto_before_first_call(self):
        before=self.call("agent-list")["runs"]
        endpoint="https://example.invalid/v1"
        with patch.object(provider,"_session",(endpoint,"test-credential")):
            target=self.change("add",endpoint=endpoint,port=1234,model="review")["entries"][-1]
            self.enable(review=target["id"])
            p=self.agent()
        with patch.object(provider,"_session",("https://changed.invalid/v1","test-credential")):
            with self.assertRaisesRegex(ValueError,"API 地址"):
                self.call("agent-start",ticket=p["ticket"],mode="auto")
        self.assertEqual(self.call("agent-list")["runs"],before)
        self.model.assert_not_called()

    def test_limits_are_per_service_and_do_not_fallback(self):
        self.enable(plan=self.other)
        self.call("write-limits",modelId=self.other,model="small",service="127.0.0.1:4321",
                  calls=1,action="save",prices=["5","7"])
        p=self.preview()
        self.assertEqual(p["quote"]["prices"],["5","7"])
        def answer(*args,**kw):
            usage.observe({"usage":dict(prompt_tokens=100,completion_tokens=20)},"small","127.0.0.1:4321")
            return "结果"
        self.model.side_effect=answer
        self.call("write-send",ticket=p["ticket"])
        self.assertEqual(Decimal(self.call("write-budget",modelId=self.other)["spent"]),Decimal("0.00064"))
        self.assertEqual(self.call("write-budget")["attempts"],0)
        self.assertEqual(self.call("write-usage")["rows"][0]["responses"],1)
        with self.assertRaisesRegex(ValueError,"次数上限"):
            self.call("write-send",ticket=self.preview()["ticket"])
        self.model.assert_called_once()

    def test_invalid_and_stale_edits(self):
        old=self.pool()
        self.enable(plan=self.other)
        with self.assertRaises(ValueError):
            self.call("write-pool-remove",stamp=old["stamp"],modelId=self.other)
        for bad in [dict(plan="bad"),dict(unlisted=self.main),dict(archive=None)]:
            with self.assertRaises(ValueError):
                self.enable(**bad)
        for key in [self.main,self.other]:
            with self.assertRaises(ValueError):
                self.change("remove",modelId=key)
        self.enable()
        self.change("remove",modelId=self.other)
        self.assertEqual(len(self.pool()["entries"]),1)
        self.model.assert_not_called()

    def test_same_model_id_different_endpoints_and_no_key(self):
        endpoint="https://example.invalid/v1"
        marker="synthetic-key-only-for-this-test"
        with patch.object(provider,"_session",(endpoint,marker)):
            saved=self.change("add",model="pro",port=1234,endpoint=endpoint)
            self.assertNotIn(marker,str(saved))
            self.assertEqual(len(saved["entries"]),3)
            self.enable(plan=saved["entries"][-1]["id"])
            self.assertEqual(self.preview()["model"]["endpoint"],endpoint)
        with patch.object(provider,"_session",("https://other.invalid/v1",marker)):
            self.assertIn("未连接",self.preview()["quote"]["warning"])
            with self.assertRaises(ValueError):
                self.change("add",model="pro",port=1234,endpoint=endpoint)
        self.model.assert_not_called()
        self.assertNotIn(marker.encode(),self.db.read_bytes())
