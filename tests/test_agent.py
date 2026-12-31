import json
import tempfile
import unittest
from pathlib import Path

from novel_agent.assistant import prepare
from novel_agent.demo import FIXTURE, case, demo
from novel_agent.ledger import Ledger, read_catalog, read_object


class BookTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "book.db"
        self.db = Ledger(self.path, create=True)
        self.addCleanup(self.db.db.close)
        self.first = FIXTURE / "first.json"
        self.next = FIXTURE / "revised.json"
        self.db.sync(self.first, apply=True)
        self.bundle = read_object(FIXTURE / "notes.json")
        self.keys = self.db.propose(self.bundle)

    def put(self, chapters, book="radio-lab"):
        file = self.root / "test.json"
        file.write_text(json.dumps({"book": book, "chapters": chapters}), encoding="utf-8")
        return file

    def items(self):
        return read_object(self.first)["chapters"]

    def approve(self):
        self.db.decide(self.keys, "accept")

    def test_same_size_and_chain(self):
        self.approve()
        before = self.db.version()
        self.assertEqual(len(self.db.docs()["air-2"]["body"]), len(read_catalog(self.next)[1]["air-2"]["body"]))
        change = self.db.sync(self.next)
        self.assertEqual(before, self.db.version())
        self.assertEqual(change["changes"]["edited"], ["air-2"])
        self.assertEqual(set(change["impact"]), {"broadcast", "caller", "heard", "permission", "tape"})
        self.assertEqual(change["impact"]["tape"]["via"], ["permission"])
        self.db.sync(self.next, apply=True)
        self.assertEqual(self.db.sync(self.next, apply=True)["impact"], {})
        self.assertEqual(self.db.report()["notes"]["claim"]["state"], "ready")
        self.assertEqual(self.db.report()["notes"]["outage"]["state"], "ready")

    def test_correction_persists_after_restore_and_reopen(self):
        self.approve()
        self.assertEqual(self.db.decide(["names"], "correct", text="两个人", reason="作者核定"), ["leave"])
        self.db.sync(self.next, apply=True)
        self.db.sync(self.first, apply=True)
        with Ledger(self.path) as db:
            self.assertEqual(db.report()["notes"]["leave"]["state"], "check")
            self.assertNotIn("两个人", str(db.brief("air-4")))
            self.assertIn("两个人", str(db.brief("air-4", "author")))
            self.assertNotIn("同一人", str(db.brief("air-4", "author")))
            self.bundle["notes"][0].update(id="repeat", text="老严和严老师是同一人！")
            with self.assertRaises(ValueError):
                db.propose(self.bundle)

    def test_preview_and_pending_do_not_leak(self):
        self.assertEqual(self.db.brief("air-4", "author")["records"], [])
        self.assertEqual(self.db.propose(self.bundle), [])
        with self.assertRaises(ValueError):
            self.db.decide(["power", "caller"], "accept")
        self.assertEqual(self.db.notes()["power"]["status"], "pending")
        self.db.decide(["names"], "reject")
        with self.assertRaises(ValueError):
            self.db.decide(["leave"], "accept")

    def test_draft_barrier(self):
        for obj in [dict(self.bundle["notes"][-1], layer="fact", id="fake"),
                    dict(self.bundle["notes"][0], id="bad", needs=["tape"])]:
            with self.assertRaises(ValueError):
                self.db.propose(dict(self.bundle, notes=[obj]))
        self.approve()
        self.assertNotIn("普通听众", str(self.db.brief("idea-5", "author")))
        self.assertIn("普通听众", str(self.db.brief("idea-5", "author", plans=True)))
        with self.assertRaises(ValueError):
            self.db.brief("idea-5", "reader")
        items = self.items()
        items[-1]["kind"] = "final"
        self.assertEqual(self.db.sync(self.put(items))["impact"]["tape"]["to"], "check")

    def test_character_reader_and_cutoff(self):
        self.approve()
        for audience in ("reader", "character:方禾"):
            with self.assertRaises(ValueError):
                self.db.brief("air-2", audience, plans=True)
            with self.assertRaises(ValueError):
                prepare(self.db, "air-2", audience, "discuss", "下一步", excerpt=True)
            self.assertNotIn("阿棠", str(self.db.brief("air-2", audience)))
        self.assertEqual(self.db.brief("air-4", "character:其他人")["records"], [])
        self.assertIn("阿棠", str(self.db.brief("air-3", "character:方禾")))
        self.db.sync(self.next, apply=True)
        self.assertNotIn("阿棠", str(self.db.brief("air-3", "character:方禾")))
        self.assertIn("阿棠", str(self.db.brief("air-3", "reader")))
        self.assertNotIn("quote", str(self.db.brief("air-4")))
        self.assertNotIn("老严", str(self.db.brief("air-4")))

    def test_unchanged_quote_with_negation(self):
        self.approve()
        items = self.items()
        items[1]["body"] = items[1]["body"].replace("方禾打开", "方禾并没有打开")
        self.db.sync(self.put(items), apply=True)
        row = self.db.report()["notes"]["broadcast"]
        self.assertEqual(row["line"], 2)
        self.assertIn("引文所在行已改写", row["reasons"])

    def test_ambiguous_and_missing_evidence(self):
        self.approve()
        items = self.items()
        items[0]["body"] *= 2
        self.assertIn("power", self.db.sync(self.put(items))["impact"])
        items[0]["body"] = ""
        self.assertEqual(self.db.sync(self.put(items))["changes"]["blank"], ["air-1"])
        item = dict(self.bundle["notes"][0], id="new")
        bad = dict(item, id="bad", quote="不存在的证据")
        with self.assertRaises(ValueError):
            self.db.propose(dict(self.bundle, notes=[item, bad]))
        self.assertNotIn("new", self.db.notes())

    def test_rename_reorder_and_insertion(self):
        self.approve()
        items = self.items()
        items[1]["title"] = "新标题"
        items.insert(0, {"id": "extra", "kind": "final", "body": "开篇"})
        preview = self.db.sync(self.put(items))
        self.assertEqual(preview["changes"]["moved"], [])
        self.assertEqual(preview["changes"]["renamed"], ["air-2"])
        self.assertFalse(preview["impact"])
        items[2], items[3] = items[3], items[2]
        changed = self.db.sync(self.put(items))
        self.assertIn("caller", changed["impact"])
        self.assertIn("tape", changed["impact"])
        self.assertNotIn("outage", changed["impact"])

    def test_missing_fails_closed(self):
        self.approve()
        current = self.db.version()
        with self.assertRaises(ValueError):
            self.db.sync(self.put(self.items()[1:]), apply=True)
        self.assertEqual(current, self.db.version())
        self.db.sync(self.put(self.items()[1:]), allow_missing=True, apply=True)
        self.assertEqual(self.db.report()["notes"]["outage"]["state"], "check")
        self.assertNotIn("备用电池", str(self.db.brief("air-4")))

    def test_wrong_book_duplicate_file_and_escape(self):
        current = self.db.version()
        (self.root / "a.txt").write_text("文字", encoding="utf-8")
        item = {"id": "two", "kind": "final", "file": "a.txt"}
        for rows in [[], self.items() * 2, [dict(item, file="../other.md")],
                     [dict(item, file=str(self.root / "a.txt"))], [item, dict(item, id="three")]]:
            with self.assertRaises(ValueError):
                self.db.sync(self.put(rows), apply=True)
        with self.assertRaises(ValueError):
            self.db.sync(self.put(self.items(), "different-book"), apply=True)
        self.assertEqual(current, self.db.version())
        self.assertEqual(read_catalog(self.put([item]))[1]["two"]["body"], "文字")

    def test_archive_obsolete_judgment(self):
        self.approve()
        self.db.sync(self.next, apply=True)
        self.db.decide(["broadcast"], "retire", reason="新版重新举证")
        self.db.sync(self.first, apply=True)
        self.assertEqual(self.db.report()["notes"]["broadcast"]["state"], "retired")
        self.assertEqual(self.db.report()["notes"]["caller"]["state"], "check")

    def test_existing_duplicates_do_not_revive_correction(self):
        self.approve()
        another = dict(self.bundle["notes"][0], id="again", text="老严和严老师是同一人！")
        self.db.propose(dict(self.bundle, notes=[another, dict(another, id="pending")]))
        self.db.decide(["again"], "accept")
        self.db.decide(["names"], "correct", text="两位职员", reason="作者确认")
        self.assertEqual(self.db.report()["notes"]["again"]["state"], "check")
        self.assertNotIn("同一人", str(self.db.brief("air-4", "author")))
        with self.assertRaises(ValueError):
            self.db.decide(["pending"], "accept")

    def test_foreign_file_is_untouched(self):
        p = self.root / "private.db"
        p.write_bytes(b"")
        with self.assertRaises(ValueError):
            Ledger(p, create=True)
        self.assertEqual(p.read_bytes(), b"")
        with self.assertRaises(ValueError):
            Ledger(self.root / "source.txt", create=True)

    def test_demo_end_state(self):
        data = case()
        final = data["stages"][-1]
        self.assertEqual([n for n, r in final["notes"].items() if r["state"] == "check"], ["tape"])
        self.assertEqual(final["notes"]["ride"]["state"], "ready")
        self.assertIn("来源待查", str(final["briefs"]["air-4"]["character:方禾"]))
        p = self.root / "demo.html"
        p.write_text("original", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            demo(p)
        self.assertEqual(p.read_text(encoding="utf-8"), "original")



class SerialTest(unittest.TestCase):
    def test_long_chain_with_independent_chapters(self):
        # Artificial dependency topology, not a test of model understanding.
        with tempfile.TemporaryDirectory() as root, Ledger() as db:
            src = Path(root) / "catalog.json"
            chapters, notes = [], []
            for i in range(1, 601):
                key = f"item-{i}"
                text = f"第{i}次交班已经登记。"
                chapters.append(dict(id=key, kind="final", body="雨" * 2000 + "\n" + text))
                notes.append(dict(id=key, doc=key, text=text, quote=text, layer="fact",
                                  needs=[f"item-{i-2}"] if i > 2 else []))

            def save():
                src.write_text(json.dumps(dict(book="test", chapters=chapters),
                                          ensure_ascii=False), encoding="utf-8")

            save()
            db.sync(src, apply=True)
            db.decide(db.propose(dict(book="test", notes=notes)), "accept")
            chapters[200]["body"] = chapters[200]["body"].replace("已经", "尚未")
            save()
            diff = db.sync(src, apply=True)
            self.assertEqual(diff["changes"]["edited"], ["item-201"])
            self.assertEqual(set(diff["impact"]), {f"item-{i}" for i in range(201, 601, 2)})
            self.assertEqual(len(db.brief("item-600", "author")["records"]), 400)
