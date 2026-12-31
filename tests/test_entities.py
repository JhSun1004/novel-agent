import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from novel_agent import entities
from novel_agent.assistant import prepare
from novel_agent.archive import archive
from novel_agent.dossier import markdown
from novel_agent.ledger import Ledger

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/atelier/catalog.json"


class EntityTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.path = self.folder / "book.db"
        self.db = Ledger(self.path, create=True)
        self.addCleanup(self.db.db.close)
        self.data = json.loads(SAMPLE.read_text(encoding="utf8"))
        self.db.sync(SAMPLE, apply=True)
        archive(self.db)
        self.sheet = entities.sheet(self.db)
        self.reporter = self.sheet["bindings"][0]["to"]
        self.restorer = self.sheet["bindings"][2]["to"]

    def change(self):
        cat = self.folder / "changed.json"
        cat.write_text(json.dumps(self.data), encoding="utf8")
        self.db.sync(cat, apply=True)

    def approve(self):
        self.db.decide([k for k, n in self.db.notes().items() if n["status"] == "pending"], "accept")

    def apply(self, sheet=None):
        return entities.resolve(self.db, sheet or self.sheet, apply=True)

    def test_separate_offsets_alias_and_unknown(self):
        sheet = self.sheet
        self.assertEqual(len(sheet["bindings"]), 22)
        self.assertEqual(len(sheet["events"]), 8)
        self.assertNotEqual(self.reporter, self.restorer)
        self.assertTrue(all(b["to"] == self.reporter for b in sheet["bindings"] if b["name"] == "阿翎"))
        self.assertEqual(len([b for b in sheet["bindings"] if not b["to"]]), 1)
        self.assertNotIn("记者周岚拿走木盒", str(sheet))
        self.assertFalse(entities.index(self.db)["cards"])
        self.assertEqual(entities.resolve(self.db, sheet)["changes"], 29)
        self.assertEqual(entities.journal(self.db.db), [])
        self.apply()
        info = entities.index(self.db)
        self.assertEqual(len(info["cards"]), 6)
        self.assertEqual(info["cards"][self.reporter]["names"], ["周岚", "阿翎"])
        self.assertTrue(all(e["state"] == "pending" for e in info["events"].values()))
        self.assertFalse(any(c["state"] for c in info["cards"].values()))
        self.assertEqual(self.apply(entities.sheet(self.db))["changes"], 0)
        self.assertFalse(self.db.brief("byline", "author")["records"])

    def test_name_collision_blocks_leak_even_before_assignment(self):
        self.approve()
        with self.assertRaisesRegex(ValueError, "歧义"):
            self.db.brief("arrival", "character:周岚")
        with self.assertRaises(ValueError):
            self.db.brief("arrival", "person:" + self.reporter)
        self.apply(entities.sheet(self.db))
        base = self.db.brief("arrival", "person:" + self.reporter)
        self.assertEqual(base, {"through":1, "view":"character:周岚",
                         "records":[{"pos":1, "text":"记者周岚以为展览明天开幕。"}]})
        with self.assertRaisesRegex(ValueError, "原称"):
            self.db.brief("byline", "person:" + self.reporter)
        with self.assertRaises(ValueError):
            self.db.brief("arrival", "person:" + self.reporter + ":阿翎")
        chat = str(prepare(self.db, "byline", "person:" + self.reporter + ":阿翎",
                           "discuss", "她想确认什么？"))
        self.assertIn("旧报纸", chat)
        for x in ["周岚", self.reporter, "底片", "记者", "听纹"]:
            self.assertNotIn(x, chat)
        other = self.db.brief("byline", "person:" + self.restorer)
        self.assertIn("底片", str(other))
        self.assertNotIn("展览", str(other))
        self.assertFalse(self.db.brief("byline", "reader")["records"])
        self.assertNotIn("阿翎", markdown(entities.index(self.db, at="paper")))

    def test_state_cutoffs_and_single_card(self):
        self.apply()
        self.approve()
        start = entities.index(self.db, at="arrival")["cards"]
        item = next(k for k, c in start.items() if c["kind"] == "item")
        self.assertEqual(start[item]["state"]["holder"], self.restorer)
        mid = entities.index(self.db, at="paper")["cards"]
        thread = next(k for k, c in mid.items() if c["kind"] == "thread")
        ability = next(k for k, c in mid.items() if c["kind"] == "ability")
        self.assertEqual(mid[thread]["state"]["stage"], "open")
        self.assertEqual(mid[ability]["state"]["actors"], {self.restorer: "learn"})
        end = entities.index(self.db)
        self.assertFalse(end["issues"])
        final = end["cards"]
        self.assertEqual(final[thread]["state"]["stage"], "closed")
        self.assertEqual(final[ability]["state"]["actors"], {self.restorer: "cast"})
        self.assertEqual(final[final[item]["state"]["holder"]]["names"], ["林牧"])
        self.assertTrue(any(e["relation"] == "老师" for e in end["events"].values()))
        filtered = entities.index(self.db, key=self.restorer)
        self.assertNotIn("旧报纸", str(filtered))
        self.assertNotIn("展览明天", markdown(filtered))

    def test_editing_sheet_can_split_move_and_ignore(self):
        first = self.sheet["bindings"][0]
        first["to"] = "external"
        self.sheet["events"][1]["vote"] = "ignore"
        self.apply()
        self.approve()
        doc = entities.index(self.db)
        self.assertEqual(len(doc["cards"]["external"]["mentions"]), 1)
        self.assertNotIn("**人物关系 · 老师**", markdown(doc))
        self.assertIn("林牧是修复师周岚的老师。", markdown(doc))  # Original source remains visible.
        edited = entities.sheet(self.db)
        edited["bindings"][0]["to"] = self.reporter
        result = self.apply(edited)
        self.assertIn("绑定已移动", str(result["warnings"]))
        event = next(iter(entities.index(self.db)["events"].values()))
        self.assertEqual(event["state"], "pending")
        self.apply(entities.sheet(self.db))
        with Ledger(self.path) as fresh:
            self.assertEqual(next(iter(entities.index(fresh)["events"].values()))["state"], "ready")
            log = entities.journal(fresh.db)
            self.assertTrue(any(r["value"].get("previous") == "external" for r in log))

    def test_partial_sheet_cannot_move_approval_to_new_owner(self):
        self.apply()
        self.approve()
        batch = entities.sheet(self.db)
        batch["bindings"] = batch["bindings"][:1]
        batch["bindings"][0]["to"] = "elsewhere"
        batch["events"] = []
        self.apply(batch)
        event = next(iter(entities.index(self.db)["events"].values()))
        self.assertEqual(event["state"], "check")
        self.assertEqual(entities.sheet(self.db)["events"][0]["vote"], "")

    def test_conflicting_self_transfer_stays_unapproved(self):
        self.sheet["bindings"][0]["to"] = self.restorer
        result = self.apply()
        self.assertIn("角色冲突", str(result["warnings"]))
        self.approve()
        self.assertNotEqual(next(iter(entities.index(self.db)["events"].values()))["state"], "ready")

    def test_stale_sheet_and_invalid_changes_rollback(self):
        for field, value in [("kind", "ability"), ("ref", "unknown"), ("to", "a/b"),
                             ("to", self.reporter), ("quote", "杜撰")]:
            with self.subTest(field=field):
                changed = copy.deepcopy(self.sheet)
                changed["bindings"][1][field] = value
                with self.assertRaises(ValueError):
                    self.apply(changed)
        changed = copy.deepcopy(self.sheet)
        changed["events"][-1]["vote"] = "approve"
        with self.assertRaises(ValueError):
            self.apply(changed)
        self.assertFalse(entities.journal(self.db.db))
        self.apply()
        with self.assertRaisesRegex(ValueError, "重新导出"):
            self.apply()
        new = entities.sheet(self.db)
        self.approve()
        with self.assertRaises(ValueError):
            self.apply(new)

    def test_changed_evidence_does_not_keep_old_state(self):
        self.apply()
        self.approve()
        original = entities.index(self.db)
        chapter = self.data["chapters"][-1]
        chapter["body"] = chapter["body"].replace("解开了谜题", "记得").replace("记者周岚的化名是", "林牧忘记了")
        self.change()
        changed = entities.index(self.db)
        self.assertTrue(changed["stale"])
        self.assertTrue(changed["detached"])
        self.assertTrue(changed["cards"][self.reporter]["unverified_alias"])
        self.assertIn("多称归属", markdown(changed))
        thread = next(k for k, c in original["cards"].items() if c["kind"] == "thread")
        self.assertEqual(changed["cards"][thread]["state"]["stage"], "open")
        archive(self.db)
        self.assertEqual(entities.index(self.db)["cards"][thread]["state"]["stage"], "open")

    def test_unrelated_line_shift_and_rename_keep_bindings(self):
        self.apply()
        chapter = self.data["chapters"][0]
        chapter["body"] = "离闭馆还有五分钟。\n" + chapter["body"]
        chapter["title"] = "临近闭馆"
        self.change()
        self.assertFalse(entities.index(self.db)["cards"])
        archive(self.db)
        updated = entities.sheet(self.db)
        self.assertEqual(self.reporter, updated["bindings"][0]["current"])
        self.assertIn("2 行", updated["bindings"][0]["source"])
        self.assertFalse(any(e["state"] == "ready" for e in entities.index(self.db)["events"].values()))

    def test_gaps_in_transfers_abilities_and_threads(self):
        self.data["chapters"].append(dict(id="later", kind="final", body=(
            "林牧失去了「拓印」。\n林牧施展了「拓印」。\n林牧解开谜题「蓝灯」。\n"
            "夏鸣把木盒交给丁雨。")))
        self.change()
        archive(self.db)
        self.apply(entities.sheet(self.db))
        self.approve()
        result = entities.index(self.db)
        for warning in ("上次接收者不同", "恢复依据", "未解线索"):
            self.assertIn(warning, str(result["issues"]))
        self.assertEqual(len(result["issues"]), 3)

    def test_exchange_tracks_both_items(self):
        with Ledger() as db:
            db.sync(ROOT / "examples/harbor/catalog.json", apply=True)
            archive(db)
            entities.resolve(db, entities.sheet(db), apply=True)
            db.decide(list(db.notes()), "accept")
            index = entities.index(db)
            actual = {c["names"][0]:index["cards"][c["state"]["holder"]]["names"][0]
                      for c in index["cards"].values() if c["kind"] == "item"}
            self.assertEqual(actual, {"蓝色票根":"陈舟", "铜钥匙":"陈舟"})

    def test_split_invalidates_existing_object_premise_and_downstream(self):
        for kind in ("person", "item"):
            with self.subTest(kind=kind), Ledger() as db:
                db.sync(ROOT / "examples/harbor/catalog.json", apply=True)
                archive(db)
                db.decide(list(db.notes()), "accept")
                s = entities.sheet(db)
                target = next(b for b in s["bindings"] if b["source"].startswith("window")
                              and b["kind"] == kind)
                old = target["to"]
                target["to"] = "another"
                entities.resolve(db, s, apply=True)
                out = entities.index(db)
                self.assertIn("原有前提待核", markdown(out))
                self.assertEqual(len([n for n in db.report()["notes"].values() if n["state"] == "check"]), 2)
                self.assertNotIn("打开灯塔", str(db.brief("lighthouse", "author")))
                edit = entities.sheet(db)
                next(b for b in edit["bindings"] if b["ref"] == target["ref"])["to"] = old
                entities.resolve(db, edit, apply=True)
                self.assertIn("打开灯塔", str(db.brief("lighthouse", "author")))

    def test_cli_roundtrip_and_no_overwrite(self):
        path = self.folder / "sheet.json"
        def cli(*args):
            return subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "novel_agent",
                                  *args, "--db", self.path], cwd=ROOT, capture_output=True, encoding="utf8")
        self.assertEqual(cli("entities", "--sheet", "--out", path).returncode, 0)
        self.assertEqual(cli("entities", "--sheet", "--out", path).returncode, 1)
        self.assertEqual(cli("entities", "--sheet", "--at", "arrival").returncode, 1)
        self.assertEqual(cli("resolve", path).returncode, 0)
        self.assertFalse(entities.journal(self.db.db))
        self.assertEqual(cli("resolve", path, "--apply").returncode, 0)
        self.assertIn("人物", cli("entities", "--id", self.reporter).stdout)
        self.assertEqual(len(json.loads(cli("entities", "--history").stdout)), 29)
