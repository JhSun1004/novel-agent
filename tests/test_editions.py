import json
import tempfile
import unittest
from pathlib import Path

from novel_agent import editions, planning
from novel_agent.ledger import Ledger
from novel_agent.studio import Conflict, Studio, seed


class EditionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"library.db"
        seed(self.path)
        self.app = Studio(self.path)
        self.v = self.app.request(dict(route="state"))["version"]

    def call(self, route, **payload):
        return self.app.request(dict(route=route, version=self.v, **payload))

    def texts(self, left, right):
        return self.call("voice-diff", draft=dict(text=left), final=dict(text=right))

    def commit(self, **action):
        preview = self.call("preview", action=action)
        self.assertEqual(self.v, self.app.request(dict(route="state"))["version"])
        result = self.call("apply", action=action, ticket=preview["ticket"])
        self.v = self.app.request(dict(route="state"))["version"]
        return result

    def test_side_by_side_preserves_line_numbers_and_never_saves(self):
        initial = self.app.request(dict(route="state"))
        diff = self.texts("雨。 \r\n\r\n显然他在等人。\n门开了。\n他接过杯子。\n灯灭了。",
                          "天黑。\n　雨。\n“你来了。”\n门开了。\n灯灭了。")
        self.assertEqual(diff["counts"], dict(insert=1, replace=1, delete=1))
        add, change, remove = diff["changes"]
        self.assertIsNone(add["before"])
        self.assertIsNone(remove["after"])
        self.assertEqual(change["before"], dict(first=3, last=3, text="显然他在等人。"))
        self.assertEqual(change["after"]["first"], 3)
        self.assertEqual([x["title"] for x in change["ideas"]], ["减少解释", "加入对白"])
        self.assertIsNone(diff["sample"])
        self.assertEqual(self.app.request(dict(route="state")), initial)
        with Ledger(self.path) as db:
            self.assertNotIn("你来了", str(list(db.db.iterdump())))

    def test_space_and_repeated_lines(self):
        self.assertEqual(self.texts("甲。\n乙。\r\n", "　甲。\r  乙。 \n\n")["changes"], [])
        repeated = "原地。\n"*240
        out = self.texts(repeated+"听。\n"+repeated, repeated+"看。\n"+repeated)
        self.assertEqual(len(out["changes"]), 1)
        self.assertEqual(out["changes"][0]["after"]["first"], 241)
        split = self.texts("门响了。她醒了。", "门响了。\n她醒了。")["changes"][0]
        self.assertEqual(split["ideas"][0]["title"], "拆段")
        self.assertEqual(split["after"]["last"], 2)
        self.assertEqual(self.texts("甲。\n乙。","甲。乙。")["changes"][0]["ideas"][0]["title"],"合段")
        many = self.texts("雨。\n门。\n"*600, "雨。\n窗。\n"*600)
        self.assertEqual(many["counts"], dict(insert=0, replace=600, delete=0))
        self.assertEqual(many["changes"][-1]["after"]["first"], 1200)

    def test_fact_markers_and_fragment(self):
        row = self.texts("第3天，她没有等。", "第4天，她等。")["changes"][0]
        self.assertEqual(row["flags"], ["数字或时间","否定用词"])
        self.assertFalse(row["ideas"])
        row = self.texts("窗开了。", "“窗开了。")["changes"][0]
        self.assertFalse(row["ideas"])
        self.assertEqual(self.texts("空。", "<b>雨。</b>")["changes"][0]["after"]["text"], "<b>雨。</b>")

    def test_invalid_input_and_scope(self):
        for text in ("", " ", "a\0", True, ["x"], "一"*(editions.LIMIT+1), "一\n"*(editions.LINES+1)):
            with self.subTest(text=type(text)), self.assertRaises(ValueError):
                self.texts(text, "雨。")
        for spec in (None, {}, {"doc":"guess","text":"字"}, {"doc":"arrival"}, {"doc":"missing"}):
            with self.assertRaises(ValueError):
                self.call("voice-diff", draft=spec, final=dict(text="风。"))
        with self.assertRaises(ValueError):
            self.call("voice-diff", draft=dict(text="雨。"), final=dict(doc="guess"))
        with self.assertRaises(Conflict):
            self.app.request(dict(route="voice-diff", version="old", draft=dict(text="甲"), final=dict(text="乙")))

    def test_reference_is_manual_style_only(self):
        for kind, sample in (("promise","drawer"), ("style","guess"), ("style","invalid")):
            with self.assertRaises(ValueError):
                self.call("preview", action=dict(op="story-save", fields=dict(kind=kind, sample=sample,
                    title="空白", body="等对方先开口。")))
        with self.assertRaises(ValueError):
            planning.parse(json.dumps(dict(kind="thread", title="等", body="等开门。", sample="arrival",
                                           beats=[dict(chapter=4, move="build", text="等待。")])))

    def test_preference_never_rewinds_and_is_suspended_on_edit(self):
        out = self.call("voice-diff", draft=dict(doc="guess"), final=dict(doc="drawer"))
        self.assertEqual(out["sample"], "drawer")
        self.assertTrue(out["changes"])
        fields = dict(kind="style", title="停顿", body="两人争执时，先停一个节拍。", sample=out["sample"])
        row = self.commit(op="story-save", fields=fields)["row"]
        self.assertEqual(row["pins"]["sample"]["chapter"], 4)
        def memory(at, enabled=True):
            return str(self.call("agent-preview", at=at, view="author", goal="写下一场", memory=enabled)["job"].get("memory"))
        self.assertNotIn("节拍", memory("arrival"))
        self.assertNotIn("节拍", memory("drawer", False))
        self.assertIn("节拍", memory("drawer"))
        with Ledger(self.path) as db:
            old = db.docs()["drawer"]["body"]
            self.assertNotIn(old, str(planning.records(db.db, row["id"])))
        self.assertIn("黄铜", old)
        self.commit(op="import", chapters=[dict(id="drawer", body=old.replace("黄铜", "白银"))])
        self.assertNotIn("节拍", memory("drawer"))
        found = next(r for r in self.call("story-board")["rows"] if r["id"]==row["id"])
        self.assertEqual(found["state"], "check")
        self.commit(op="story-save", fields=fields, id=row["id"], rev=row["rev"])
        self.assertIn("节拍", memory("drawer"))
