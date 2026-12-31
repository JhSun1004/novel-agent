import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from novel_agent.archive import archive
from novel_agent.ledger import Ledger
from novel_agent.reading import rules
from novel_agent.review import review, markdown

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "examples/harbor/catalog.json"


class ArchiveTests(unittest.TestCase):
    def test_seated_action_does_not_extend_the_name(self):
        notes,_=rules({"body":"林牧端坐在窗前。\n陈小安端坐在台上。\n沈端坐在车里。"}, {})
        self.assertEqual([r["people"] for r in notes],[["林牧"],["陈小安"],["沈端"]])

    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = Path(work.name)
        self.path = self.dir / "book.db"
        self.db = Ledger(self.path, create=True)
        self.addCleanup(self.db.db.close)
        self.db.sync(CATALOG, apply=True)
        self.data = json.loads(CATALOG.read_text(encoding="utf-8"))

    def sync(self, allow_missing=False):
        path = self.dir / "catalog.json"
        path.write_text(json.dumps(self.data), encoding="utf-8")
        return self.db.sync(path, apply=True, allow_missing=allow_missing)

    def test_only_raw_chapters_no_manual_file_or_approval(self):
        out = archive(self.db)
        self.assertEqual(out["excluded"], ["idea", "scratch"])
        report = review(self.db)
        self.assertEqual(report["counts"], {"pending": 6})
        self.assertEqual(set(report["people"]), {"顾遥", "陈舟", "方槿"})
        k1, k2, k3 = report["people"]["陈舟"]
        self.assertEqual([(e["parent"], e["child"]) for e in report["links"]], [(k1,k2),(k2,k3)])
        self.assertEqual(report["notes"][k1]["line"], 2)
        self.assertNotIn("陌生人", markdown(report))
        for view in ("author", "reader", "character:顾遥"):
            self.assertFalse(self.db.brief("lighthouse", view)["records"])
        with self.assertRaises(ValueError):
            self.db.decide([k2], "accept")
        self.db.decide(list(report["notes"]), "accept")
        self.assertFalse(self.db.brief("lighthouse", "reader")["records"])
        self.assertEqual(self.db.brief("pier", "character:顾遥")["records"],
                         [dict(pos=1, text="顾遥以为末班船已经开走了。")])
        self.assertEqual(len(self.db.brief("window", "author")["records"]), 3)
        self.assertEqual(len(self.db.brief("lighthouse", "author")["records"]), 6)

    def test_preview_is_read_only_batch_resume_and_idempotency(self):
        self.assertFalse(self.db.has_archive())
        self.assertEqual(archive(self.db, preview=True)["queue"], ["pier", "window", "lighthouse"])
        self.assertFalse(self.db.has_archive())
        with self.assertRaises(ValueError):
            archive(self.db, limit=0)
        self.assertEqual(archive(self.db, limit=1)["remaining"], ["window", "lighthouse"])
        with Ledger(self.path) as reopened:
            self.assertEqual(archive(reopened)["queue"], ["window", "lighthouse"])
            self.assertEqual(len(review(reopened)["links"]), 2)
            old = reopened.version()
            self.assertFalse(archive(reopened)["processed"])
            self.assertEqual(old, reopened.version())

    def test_person_card_is_author_only_and_exact(self):
        archive(self.db)
        result = review(self.db, person="顾遥")
        self.assertEqual(len(result["notes"]), 2)
        self.assertEqual(list(result["chapters"]), ["pier"])
        text = markdown(result)
        self.assertIn("顾遥把蓝色票根", text.split("## 本人知情与误信")[0])
        self.assertIn("顾遥以为", text.split("## 本人知情与误信")[1])
        self.assertNotIn("方槿", text)
        with self.assertRaises(ValueError):
            review(self.db, person="顾")

    def test_no_work_for_renames_or_draft_edits_and_append_only(self):
        archive(self.db)
        self.data["chapters"][0]["title"] = "岸边"
        self.data["chapters"][-1]["body"] = "方槿拿走信封。"
        self.data["chapters"].append(dict(id="blank", kind="final", body="　"))
        self.sync()
        result = archive(self.db)
        self.assertEqual(result["blank"], ["blank"])
        self.assertFalse(result["queue"])
        self.data["chapters"][-1]["body"] = "方槿决定等到天明。"
        self.sync()
        self.assertEqual(archive(self.db)["queue"], ["blank"])
        self.assertEqual(len(self.db.notes()), 7)

    def test_same_size_edit_before_acceptance_blocks_old_batch(self):
        archive(self.db)
        k1, k2, k3 = review(self.db)["people"]["陈舟"]
        before = self.data["chapters"][1]
        before["body"] = before["body"].replace("铜钥匙", "铁钥匙")
        self.sync()
        with self.assertRaisesRegex(ValueError, "重新运行"):
            self.db.decide([k1, k2, k3], "accept")
        self.assertEqual(archive(self.db, limit=1)["queue"], ["window"])
        with self.assertRaises(ValueError):
            self.db.decide([k3], "accept")
        self.assertEqual(archive(self.db)["queue"], ["lighthouse"])
        result = review(self.db)
        self.assertEqual(result["counts"], {"pending": 6})
        self.assertIn("无法唯一确认", markdown(result))
        self.assertEqual(len(result["links"]), 1)
        self.assertEqual(self.db.notes()[k3]["status"], "superseded")
        self.assertEqual(self.db.notes()[k1]["status"], "pending")

    def test_existing_author_decisions_survive_revision(self):
        archive(self.db)
        info = review(self.db)
        self.db.decide(list(info["notes"]), "accept")
        a, b, c = info["people"]["陈舟"]
        chapter = self.data["chapters"][0]
        chapter["body"] = chapter["body"].replace("蓝色", "红色")
        self.sync()
        archive(self.db)
        result = review(self.db)
        self.assertEqual({a, b, c}, {k for k, row in result["notes"].items() if row["state"] == "check"})
        self.assertEqual(len(self.db.brief("lighthouse", "author")["records"]), 3)
        self.assertEqual(self.db.db.execute("SELECT count(*) FROM decisions").fetchone()[0], 6)
        self.assertEqual(result["counts"]["ready"], 3)
        self.assertNotIn(info["notes"][b]["text"], [
            n["text"] for n in result["notes"].values() if n["state"] == "pending"])

    def test_correction_and_rejection_are_not_reproposed(self):
        archive(self.db)
        info = review(self.db)
        a, b, c = info["people"]["陈舟"]
        denied = info["people"]["方槿"][0]
        self.db.decide([denied], "reject")
        self.db.decide([a,b,c], "accept")
        self.db.decide([a], "correct", text="那是道具。", reason="道具清单")
        self.data["chapters"][0]["body"] += "\n雨又落了下来。"
        self.sync()
        archive(self.db)
        report = review(self.db)
        for k in (a, denied):
            self.assertNotIn(info["notes"][k]["text"], [r["text"] for r in report["notes"].values()])
        self.assertEqual(report["notes"][c]["state"], "check")
        self.assertNotIn("道具", str(self.db.brief("lighthouse", "reader")))

    def test_an_unrelated_manual_candidate_is_neither_context_nor_replaced(self):
        self.db.propose(dict(book=self.db.book, notes=[
            dict(id="other", doc="pier", quote="顾遥把蓝色票根交给陈舟。", text="手工候选", layer="fact")]))
        archive(self.db)
        self.assertNotIn("other", str(review(self.db)))
        self.assertEqual(self.db.notes()["other"]["status"], "pending")

    def test_order_changes_and_repeated_quote(self):
        archive(self.db)
        docs = self.data["chapters"]
        docs[0], docs[1] = docs[1], docs[0]
        docs.append(dict(id="double", kind="final", body="方槿离开了。\n方槿离开了。"))
        self.sync()
        result = archive(self.db)
        self.assertEqual(result["queue"], ["window", "pier", "lighthouse", "double"])
        info = review(self.db)
        self.assertIn("重复引文", markdown(info))
        self.assertFalse(info["chapters"]["double"]["ids"])
        self.assertEqual(len(info["links"]), 1)

    def test_new_people_and_ambiguous_object(self):
        self.data["chapters"] = [dict(id="test", kind="final", body=(
            "周砚把牛皮纸袋交给贺星河。苏岚把牛皮纸袋递给贺星河。\n"
            "贺星河拿着牛皮纸袋进入礼堂。\n阿梨误以为那是邀请函。\n"
            "老何没有离开。\n周砚说：“贺星河在撒谎。”"))]
        self.sync(allow_missing=True)
        archive(self.db)
        report = review(self.db)
        self.assertTrue({"周砚", "贺星河", "苏岚", "阿梨", "老何"} <= set(report["people"]))
        self.assertNotIn("老何没", report["people"])
        self.assertFalse(report["links"])
        self.assertIn("无法唯一确认", markdown(report))
        self.assertEqual(report["notes"][report["people"]["阿梨"][0]]["who"], "阿梨")
        self.assertFalse(any(r["text"] == "贺星河在撒谎。" for r in report["notes"].values()))

    def test_markdown_does_not_embed_source_images_or_html(self):
        self.data["chapters"][0]["title"] = "![图](https://invalid.example/)"
        self.data["chapters"][0]["body"] = "方槿写下<script>。"
        self.sync()
        archive(self.db)
        output = markdown(review(self.db))
        self.assertNotIn("<script>", output)
        self.assertNotIn("![图](", output)

    def test_cli_and_create_only_export(self):
        out = self.dir / "审阅.md"
        def cmd(*args):
            return subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "novel_agent",
                                   *args, "--db", self.path], cwd=ROOT, encoding="utf8",
                                  capture_output=True)
        a = cmd("archive", "--json")
        self.assertEqual(a.returncode, 0, a.stderr)
        self.assertEqual(len(json.loads(a.stdout)["processed"]), 3)
        res = cmd("review", "--out", out)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(out.read_text(encoding="utf8"), markdown(review(self.db)))
        out.write_text("请保留", encoding="utf8")
        self.assertEqual(cmd("review", "--out", out).returncode, 1)
        self.assertEqual(out.read_text(encoding="utf8"), "请保留")
