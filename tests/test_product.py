"""Offline coverage for the operator's Windows and source workbench."""
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import backups, budget, usage
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, make_server, seed

CONFIG=dict(model="fixture-local",port=1234)
PAIR=dict(service="127.0.0.1:1234",model=CONFIG["model"])


class Workspace(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.path=self.root/"新书 #01.db"
        seed(self.path)
        self.app=Studio(self.path)
        self.version=self.app.request(dict(route="state"))["version"]

    def call(self,route,**extra):
        return self.app.request(dict(route=route,version=self.version,**extra))


class Copies(Workspace):
    def test_once_per_day_and_new_file_restore(self):
        day=datetime(2026,1,1,10,30)
        f=backups.save(self.path,True,day)
        initial=f.read_bytes()
        self.call("write-config",**CONFIG)
        self.assertEqual(backups.save(self.path,True,day),f)
        self.assertEqual(initial,f.read_bytes())
        self.assertNotEqual(backups.save(self.path,True,datetime(2026,1,2)),f)
        res=self.call("backup-save",destination=str(self.root/"other.db"))
        self.assertEqual(res["count"],3)
        self.assertFalse((self.root/"other.db").exists())
        clone=backups.copy_database(f,self.root/"新 副本.sqlite")
        self.assertEqual(Studio(clone).request(dict(route="export",version=self.version)),self.call("export"))
        self.assertEqual(len(Studio(clone).request(dict(route="state"))["chapters"]),5)
        self.assertEqual(initial,f.read_bytes())

    def test_refuse_unrelated_future_or_broken_databases(self):
        bad=self.root/"bad.db"
        with Ledger(bad,create=True) as db:
            db.db.execute("PRAGMA user_version=100")
        for source in (bad,self.root/"empty.db"):
            source.touch()
            with self.assertRaises(ValueError):
                backups.copy_database(source,self.root/"copy.db")
            self.assertFalse((self.root/"copy.db").exists())
        with Ledger(bad) as db:
            db.db.execute("PRAGMA user_version=0")
            db.db.execute("DROP TABLE notes")
        with self.assertRaises(ValueError):
            backups.copy_database(bad,self.root/"copy.db")

    def test_rollback_never_replaces_a_file_or_creates_phantom_backup(self):
        original=self.path.read_bytes()
        with self.assertRaises(ValueError):
            backups.copy_database(self.path,self.path)
        self.assertEqual(self.path.read_bytes(),original)
        target=self.root/"restore.db"
        with patch.object(backups,"inspect",side_effect=ValueError("故障")),self.assertRaises(ValueError):
            backups.copy_database(self.path,target)
        self.assertFalse(target.exists())

    def test_restore_avoids_unrelated_wal(self):
        target=self.root/"恢复.db"
        side=self.root/"恢复.db-wal"
        side.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError,"日志"):
            backups.copy_database(self.path,target)
        self.assertFalse(target.exists())
        self.assertEqual(side.read_bytes(),b"other")

    def test_restore_includes_wal_commits(self):
        with Ledger(self.path) as db:
            db.db.execute("PRAGMA journal_mode=WAL")
            db.db.execute("UPDATE metadata SET book='新的标题'")
            dest=backups.save(self.path)
            self.assertEqual(backups.inspect(dest,True)["book"],"新的标题")
        self.assertEqual(backups.inspect(dest,True)["book"],"新的标题")

    def test_demo_cannot_create_a_backup_manually_or_on_open(self):
        with make_server(self.path,demo=True) as server:
            with self.assertRaises(ValueError):
                server.studio.request(dict(route="backup-save",version=self.version))
        self.assertFalse(backups.folder(self.path).exists())
        with make_server(self.path):
            self.assertEqual(backups.status(self.path)["count"],1)


class Limits(Workspace):
    def setUp(self):
        super().setUp()
        self.call("write-config",**CONFIG)

    def limit(self,action="save",**kw):
        return self.call("write-limits",action=action,**PAIR,**kw)

    def plan(self):
        tick=self.call("agent-preview",goal="写后续，方案和细纲各不超过200字",view="author",at="drawer",repair=True)
        return self.call("agent-start",ticket=tick["ticket"],mode="auto")

    def answer(self,*a,**kw):
        usage.observe({"usage":{"prompt_tokens":100,"completion_tokens":20,"prompt_cache_hit_tokens":40}},
                      PAIR["model"],PAIR["service"])
        return json.dumps(dict(stage="plan",text="上楼寻找同伴",refs=[],proposals=[]))

    def test_continuous_task_stops_before_second_request(self):
        self.limit(calls=1)
        a=self.plan()
        with patch("novel_agent.assistant.complete",side_effect=self.answer) as model:
            b=self.call("agent-step",ticket=a["ticket"])
            with self.assertRaisesRegex(ValueError,"次数上限"):
                self.call("agent-step",ticket=b["ticket"])
            self.assertEqual(model.call_count,1)
        self.app=Studio(self.path)
        self.assertEqual(len(self.call("agent-get",id=b["job"]["id"])["steps"]),1)
        self.assertEqual(self.call("write-budget")["attempts"],1)
        self.assertEqual(self.limit(calls=3)["attempts"],1)
        self.assertFalse(self.limit("reset")["attempts"])
        self.assertEqual(self.call("write-usage")["rows"][0]["responses"],1)
        self.assertFalse(self.limit("disable")["enabled"])

    def test_estimate_before_next_call_and_no_double_metering(self):
        self.limit(cost="0.00025",prices=["2","5","1"])
        a=self.plan()
        with patch("novel_agent.assistant.complete",side_effect=self.answer) as model:
            b=self.call("agent-step",ticket=a["ticket"])
            with self.assertRaisesRegex(ValueError,"费用上限"):
                self.call("agent-step",ticket=b["ticket"])
            self.assertEqual(model.call_count,1)
        self.assertEqual(Decimal(self.call("write-budget")["spent"]),Decimal("0.00026"))
        self.assertEqual(self.call("write-usage")["rows"][0]["responses"],1)

    def test_zero_limit_across_writer_and_editor(self):
        self.limit(calls=0)
        with patch("novel_agent.assistant.complete") as model:
            t=self.call("write-preview",view="author",at="drawer",request="续写",mode="discuss")
            with self.assertRaisesRegex(ValueError,"次数上限"):
                self.call("write-send",ticket=t["ticket"])
            t=self.call("editor-preview",title="审核",body="她借走了一把钥匙。")
            with self.assertRaisesRegex(ValueError,"次数上限"):
                self.call("editor-save",ticket=t["ticket"],mode="model")
            model.assert_not_called()
        self.assertFalse(self.call("write-budget")["attempts"])

    def test_unknown_outcome_stays_blocked_until_reset(self):
        self.limit(cost=1,prices=[1,2])
        a=self.plan()
        with patch("novel_agent.assistant.complete",side_effect=ValueError("断线")):
            with self.assertRaisesRegex(ValueError,"断线"):
                self.call("agent-step",ticket=a["ticket"])
        self.assertEqual(self.call("write-budget")["unknown"],1)
        with self.assertRaisesRegex(ValueError,"不明"):
            budget.reserve(self.path,CONFIG)
        self.assertFalse(self.limit("reset")["blocked"])

    def test_durable_reservation_and_stale_return(self):
        self.limit(calls=5)
        with patch("novel_agent.budget.time.time",return_value=100):
            reservation=budget.reserve(self.path,CONFIG)
            with self.assertRaisesRegex(ValueError,"尚未结算"):
                budget.reserve(self.path,CONFIG)
            with self.assertRaises(ValueError):
                self.limit("reset")
        self.limit("reset")
        fresh=budget.reserve(self.path,CONFIG)
        budget.settle(self.path,CONFIG,reservation,[])
        self.assertTrue(self.call("write-budget")["pending"])
        budget.settle(self.path,CONFIG,fresh,[])
        self.assertFalse(self.call("write-budget")["pending"])

    def test_invalid_config_model_isolation_and_rates(self):
        for params in (dict(calls=-1),dict(calls=True),dict(cost="NaN"),dict(cost="3"),
                       dict(cost="1",prices=[0,0]),dict(calls="2"),dict()):
            with self.assertRaises(ValueError):
                self.limit(**params)
        self.limit(calls=0)
        self.call("write-config",model="other",port=1234)
        self.assertFalse(self.call("write-budget")["enabled"])
        with self.assertRaises(ValueError):
            self.limit(action="disable")

    def test_diagnostics_are_explicit_and_send_no_manuscript(self):
        with patch("novel_agent.writing.models",return_value=["fixture-local"]) as models:
            with patch("novel_agent.assistant.complete") as generate:
                self.assertTrue(self.call("write-diagnose",**CONFIG)["listed"])
                models.assert_called_once_with(1234,None)
                generate.assert_not_called()
        self.assertFalse(self.call("write-usage")["rows"])
