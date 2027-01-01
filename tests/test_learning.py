import json
import tempfile
import unittest
from pathlib import Path

from novel_agent import backups, editions, learning, planning
from novel_agent.ledger import Ledger
from novel_agent.studio import Conflict, Studio, seed


def pair(name, scene="推理", reverse=False):
    a, b = "显然，"+name+"已经离开。", name+"已经离开。"
    if reverse:
        a, b = b, a
    return dict(op="study-add", scene=scene, draft=dict(text=a), final=dict(text=b))


class FeatureTests(unittest.TestCase):
    def features(self, a, b):
        report = editions.compare(None, dict(draft=dict(text=a), final=dict(text=b)))
        return learning.features(report["changes"])

    def test_five_signals_and_ambiguous_quotes(self):
        self.assertEqual(self.features("门开了。灯亮了。", "门开了。\n灯亮了。")["values"]["paragraphs"], [1,2])
        self.assertEqual(self.features("他答应了。", "“好。”")["values"]["talk"], [0,100])
        self.assertIn("sentence", self.features("又一阵潮湿的风扑面而来。"*4,"风来。"*4)["values"])
        self.assertIn("length", self.features("他抬头。","他把头慢慢抬了起来。"*6)["values"])
        self.assertNotIn("talk", self.features("显然，她开了口。","“她开了口。")["values"])

    def test_exclude_non_style_changes(self):
        for a,b in (("只有这里。","只有这里。\n显然。"), ("风。","风。"),
                    ("显然，他没来。","他来了。"), ("显然，2点。","3点。"), ("晴。","阴。")):
            with self.subTest(a=a), self.assertRaises(ValueError):
                self.features(a,b)
        info = self.features("显然，他没来。\n灯亮。\n显然，雨停了。", "他来过。\n灯亮。\n雨停了。")
        self.assertEqual((info["included"],info["skipped"]), (1,1))
        self.assertEqual(info["values"], {"explain":[1,0]})

    def test_one_vote_even_for_repeated_blocks(self):
        info = self.features("显然，雨停了。\n风起。\n显然，门开了。", "雨停了。\n风起。\n门开了。")
        self.assertEqual(info["included"],2)
        self.assertEqual(info["values"]["explain"],[2,0])


class LearningTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"work.db"
        seed(self.path)
        self.app = Studio(self.path)
        self.v = self.version()

    def version(self):
        return self.app.request(dict(route="state"))["version"]

    def call(self, route, **kw):
        return self.app.request(dict(route=route,version=self.v,**kw))

    def save(self, action):
        old = self.v
        review = self.call("preview",action=action)
        self.assertEqual(self.version(), old)
        out = self.call("apply",ticket=review["ticket"],action=action)
        self.v = self.version()
        self.assertNotEqual(self.v, old)
        return out

    def trend(self, scene="推理"):
        return next(t for t in self.call("study-board")["trends"] if t["scene"]==scene and t["metric"]=="explain")

    def collect(self):
        for name in "甲乙丙":
            self.save(pair(name))
        return self.trend()

    def pref(self, trend, **extra):
        return dict(op="story-save",fields=dict(kind="style", title="交锋停顿",body="犹豫时让落笔声停下。",study=trend["id"]),**extra)

    def memory(self, at="drawer", enabled=True):
        return str(self.call("agent-preview",at=at,view="author",goal="写下一场",memory=enabled)["job"].get("memory"))

    def test_private_local_opt_in_preview_validation_and_duplicate(self):
        first = pair("昼夜渡船")
        preview = self.call("preview",action=first)
        self.assertEqual(self.call("study-board"),dict(samples=[],trends=[]))
        with self.assertRaises(Conflict):
            self.call("apply",ticket=preview["ticket"], action=pair("甲"))
        self.save(first)
        self.app = Studio(self.path)
        self.assertEqual(len(self.call("study-board")["samples"]),1)
        with Ledger(self.path) as book:
            self.assertNotIn("昼夜渡船", str(list(book.db.iterdump())))
            self.assertNotIn("昼夜渡船", str(learning.review(book)))
        for action in (first, {**first, "scene":"动作","draft":dict(text="明显，别人在等。")},
                       {**pair("乙"), "draft":dict(text="显然，　昼夜渡船已\n经离开。")}):
            with self.assertRaisesRegex(ValueError, "重复"):
                self.call("preview",action=action)

    def test_separate_scenes_opt_in_and_scope(self):
        self.save(pair("甲"))
        self.save(pair("乙"))
        self.save(pair("丙","环境"))
        self.assertEqual(self.trend()["status"],"collect")
        self.assertEqual(self.trend("环境")["support"],1)
        with self.assertRaises(ValueError):
            self.call("preview",action=self.pref(self.trend()))
        self.save(pair("丁"))
        trend = self.trend()
        self.assertEqual(trend["status"],"ready")
        self.assertIn("“显然”",trend["body"])
        self.assertNotIn(trend["body"],self.memory())
        row = self.save(self.pref(trend))["row"]
        self.assertEqual(self.trend()["card"],row["id"])
        self.assertNotIn("落笔声",self.memory("arrival"))
        self.assertNotIn("落笔声",self.memory(enabled=False))
        self.assertIn("落笔声",self.memory())
        self.assertNotIn(row["pins"]["study"]["refs"][0],self.memory())
        with self.assertRaisesRegex(ValueError,"已有写作偏好"):
            self.call("preview",action=self.pref(trend))
        self.save(dict(op="story-archive",id=row["id"],rev=row["rev"]))
        self.assertNotIn("落笔声",self.memory())

    def test_contrary_votes_show_fragility(self):
        t = self.collect()
        self.save(self.pref(t))
        self.save(pair("丁",reverse=True))
        self.assertEqual(self.trend()["status"],"ready")
        self.assertEqual(self.trend()["opposed"],1)
        self.assertIn("落笔声",self.memory())
        p = self.call("preview",action=pair("戊",reverse=True))
        self.assertIn("交锋停顿",p["paused"])
        self.assertIn("落笔声",self.memory())
        self.save(pair("戊",reverse=True))
        self.assertEqual(self.trend()["status"],"mixed")
        self.assertNotIn("落笔声",self.memory())

    def test_removal_with_other_support_requires_review_or_detach(self):
        t = self.collect()
        pref = self.save(self.pref(t))["row"]
        self.save(pair("丁"))
        self.assertIn("落笔声",self.memory())
        outcome = self.save(dict(op="study-remove",id=t["evidence"][0]["id"]))
        self.assertEqual(outcome["paused"],["交锋停顿"])
        self.assertEqual(self.trend()["status"],"ready")
        self.assertNotIn("落笔声",self.memory())
        again = self.save(self.pref(self.trend(),id=pref["id"],rev=pref["rev"]))["row"]
        self.assertIn("落笔声",self.memory())
        update = self.pref(self.trend(),id=again["id"],rev=again["rev"])
        del update["fields"]["study"]
        self.save(update)
        self.save(dict(op="study-remove",id=self.trend()["evidence"][0]["id"]))
        self.assertIn("落笔声",self.memory())

    def test_both_document_versions_and_stale_preview(self):
        with Ledger(self.path) as book:
            draft = book.docs()["guess"]["body"]
            final = book.docs()["paper"]["body"]
        self.save(dict(op="study-add",scene="推理",draft=dict(doc="guess"),final=dict(text="显然，"+draft)))
        item = self.save(dict(op="study-add",scene="推理",draft=dict(text="显然，"+final),final=dict(doc="paper")))["sample"]
        self.assertEqual(item["through"],2)
        pending = pair("戊")
        prev = self.call("preview",action=pending)
        stale = self.v
        self.save(dict(op="import",chapters=[dict(id="paper",body="另一次改写。")]))
        self.save(dict(op="import",chapters=[dict(id="guess",body="草稿的新版本。")]))
        with self.assertRaises(Conflict):
            self.app.request(dict(route="apply",version=stale,ticket=prev["ticket"],action=pending))
        board = self.call("study-board")
        self.assertFalse(board["trends"])
        self.assertTrue(all(r["reasons"] for r in board["samples"]))

    def test_invalid_or_injected_evidence(self):
        for action in (pair("风"," "), pair("雨","文"*25), dict(op="study-remove",id="missing"),
                       {**pair("丙"),"draft":dict(doc="drawer")}, self.pref(dict(id="missing"))):
            with self.assertRaises(ValueError):
                self.call("preview",action=action)
        with self.assertRaises(ValueError):
            planning.clean(dict(kind="promise",title="假设",body="保证",study="unknown"))
        with self.assertRaises(ValueError):
            planning.parse(json.dumps(dict(kind="thread",study="unknown",title="线索",body="参考",
                                           beats=[dict(chapter=3,move="plant",text="某事")])))

    def test_book_isolation_and_backup_round_trip(self):
        self.collect()
        saved = backups.save(self.path)
        other = self.path.parent/"other.db"
        seed(other)
        def board(path):
            client = Studio(path)
            revision = client.request(dict(route="state"))["version"]
            return client.request(dict(route="study-board",version=revision))
        self.assertEqual(board(other)["samples"],[])
        restored = backups.copy_database(saved, self.path.parent/"copy.db")
        self.assertEqual(board(restored),self.call("study-board"))

    def test_repeated_cue_must_itself_be_supported(self):
        for who, cue in zip("甲乙丙",["显然","也就是说","显然"]):
            a = pair(who)
            a["draft"]["text"] = a["draft"]["text"].replace("显然",cue)
            self.save(a)
        self.assertNotIn("显然", self.trend()["body"])
        self.assertEqual(self.trend()["status"],"ready")
        self.save(pair("丁"))
        self.assertIn("删减了“显然”", self.trend()["body"])

    def test_document_change_can_invalidate_an_adopted_rule(self):
        self.save(pair("甲"))
        self.save(pair("乙"))
        with Ledger(self.path) as book:
            body = book.docs()["arrival"]["body"]
        self.save(dict(op="study-add",scene="推理",draft=dict(text="显然，"+body),final=dict(doc="arrival")))
        self.save(self.pref(self.trend()))
        self.assertIn("落笔声",self.memory())
        change = self.save(dict(op="import",chapters=[dict(id="arrival",body=body.replace("记者","读者"))]))
        self.assertIn("交锋停顿",str(change["tracking"]))
        self.assertNotIn("落笔声",self.memory())
        self.assertTrue(self.call("study-board")["samples"][0]["reasons"])

    def test_remove_last_keeps_old_tickets_invalid(self):
        old = self.v
        uid = self.save(pair("落日"))["sample"]["id"]
        self.save(dict(op="study-remove",id=uid))
        self.assertNotEqual(self.v,old)
        self.assertEqual(self.call("study-board"),dict(samples=[],trends=[]))
