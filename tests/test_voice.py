import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import voice
from novel_agent.ledger import Ledger, read_catalog
from novel_agent.studio import Studio, seed


SAMPLE = Path(__file__).resolve().parents[1]/"examples/cadence/catalog.json"
LONG = ("你绕过街道尽头那座已经废弃多年的工厂走进一间从来没有人来过的屋子。\n"*30).strip()


def fields(**kw):
    return {**dict(title="个人用稿",ids=["letter-3","letter-1","letter-2"],
                   groups=list(voice.GROUPS),note="动作接续对白。"),**kw}


class Measurements(unittest.TestCase):
    def test_quotes_solo_and_narrative_pronouns(self):
        s = voice.measure('“我听见铃声。”她看见影子。\n"你呢?"\n\n我们等您。').summary()
        self.assertEqual(s["pronouns"],[1,1,1])
        self.assertEqual((s["quoted"],s["solo"],s["turns"],s["narrated"]),(2,1,2,2))
        self.assertEqual((s["values"]["ask"],s["values"]["sense"],s["values"]["solo"]),(50,50,50))
        self.assertEqual(s["senses"],dict(视觉=1,听觉=0,触觉=0,嗅味=0))
        self.assertEqual(s["missing"],0)

    def test_optional_corner_nested_multiline_and_unclosed_marks(self):
        text = '「她」走过来。“我说的是「我」。”\n“第一句，\n“第二句。”\n“她和我继续等。'
        a = voice.measure(text,True).summary()
        self.assertEqual((a["turns"],a["pronouns"],a["missing"]),(3,[1,0,1],1))
        self.assertEqual(voice.measure(text).summary()["pronouns"],[1,0,2])
        self.assertEqual(voice.measure("3.14……他走了？！\n——\n\n").summary()["sentences"],2)

    def test_chapter_thirds_are_local_and_comparison_has_line_numbers(self):
        _, docs = read_catalog(SAMPLE)
        p = voice.build(docs,fields())
        self.assertEqual([r["id"] for r in p["samples"]],list(docs))
        self.assertTrue(all(m["usable"] for m in p["guide"]["metrics"]))
        counts = [sum(r["summary"]["zoneCounts"][i] for r in p["samples"]) for i in range(3)]
        self.assertEqual(p["summary"]["zoneCounts"],counts)
        self.assertEqual(sum(counts),p["summary"]["sentences"])
        report = voice.compare(p["guide"],LONG)
        levels = {c["key"]:c["level"] for c in report["checks"]}
        for key in ["sentence","second",*voice.ZONES]:
            self.assertEqual(levels[key],"high")
        self.assertEqual(levels["first"],"low")
        self.assertEqual(levels["ask"],"few")
        self.assertEqual(report["sites"]["opening"],1)
        self.assertGreater(report["sites"]["ending"],report["sites"]["middle"])
        self.assertNotIn("废弃多年",str(report))

    def test_short_or_sparse_samples_skip_judgment(self):
        _, docs = read_catalog(SAMPLE)
        p = voice.build(docs,fields())
        r = voice.compare(p["guide"],"快走！")
        self.assertEqual(r["count"],0)
        self.assertTrue(all(c["level"]=="few" for c in r["checks"]))
        docs["letter-1"]["body"]="“好。”"
        small=voice.build(docs,fields(ids=["letter-1"],note=""))
        self.assertEqual(list(voice.model_style(small["guide"])),["提示"])
        self.assertEqual(voice.compare(small["guide"],LONG)["count"],0)
        for bad in [None,0,"",LONG+"\0","a"*160001]:
            with self.assertRaises(ValueError):
                voice.compare(p["guide"],bad)

    def test_range_self_check_and_percentage_bounds(self):
        _, docs = read_catalog(SAMPLE)
        p = voice.build(docs,fields(ids=["letter-1"]))
        result = voice.compare(p["guide"],docs["letter-1"]["body"])
        self.assertEqual(result["count"],0)
        for c in result["checks"]:
            if c["usable"] and c["unit"]=="%":
                self.assertTrue(0<=c["range"][0]<=c["actual"]<=c["range"][1]<=100)


class VoiceStudio(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"archive.db"
        with Ledger(self.path,create=True) as db:
            db.sync(SAMPLE,apply=True)
        self.refresh()

    def refresh(self):
        self.app = Studio(self.path)
        self.state = self.app.request(dict(route="state"))
        self.version = self.state["version"]

    def call(self,route,**kw):
        return self.app.request(dict(route=route,version=self.version,**kw))

    def commit(self,action):
        p = self.call("preview",action=action)
        self.assertEqual(self.state,self.app.request(dict(route="state")))
        result = self.call("apply",action=action,ticket=p["ticket"])
        self.refresh()
        return result

    def save(self,prior=None,**kw):
        action = dict(op="voice-save",fields=fields(**kw))
        if prior:
            action.update(id=prior["id"],rev=prior["rev"])
        return self.commit(action)["profile"]

    def preview(self,key,**kw):
        options = dict(mode="draft",request="写一段对话",at="letter-3",view="author",style=key)
        return self.call("write-preview",**{**options,**kw})

    def test_selection_and_persistence(self):
        old=self.state
        p=self.save(ids=["letter-1"])
        self.assertEqual(self.state["voices"][0]["state"],"ready")
        self.assertEqual(old["notes"],self.state["notes"])
        self.assertEqual(old["chapters"],self.state["chapters"])
        key=p["id"]
        r=self.call("voice-get",id=key)
        self.assertNotIn("把一封信送错",str(r))
        snippets=self.call("voice-source",id=key,chapter="letter-1")["examples"]
        self.assertTrue(snippets)
        with self.assertRaisesRegex(ValueError,"不在"):
            self.call("voice-source",id=key,chapter="letter-2")
        self.assertTrue(self.call("voice-compare",id=key,text=LONG)["count"])
        with Ledger(self.path) as db:
            stored=db.db.execute("SELECT body FROM prose_styles").fetchone()[0]
            self.assertNotIn("把一封信送错",stored)
            self.assertNotIn("废弃多年",stored)

    def test_invalid_fields_and_non_final_documents(self):
        self.commit(dict(op="import",chapters=[dict(kind=k,title=k,body="不作为样本") for k in ("draft","outline")]))
        for change in [dict(ids=[]),dict(ids=["part-4"]),dict(ids=["part-5"]),dict(ids=["unknown"]),
                       dict(ids=["letter-1"]*2),dict(groups=[]),dict(groups=["voice","voice"]),
                       dict(groups=["magic"]),dict(note="字"*801),dict(corner=1),dict(metrics=[])]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.call("preview",action=dict(op="voice-save",fields=fields(**change)))
        self.assertFalse(self.state["voices"])

    def test_archiving_restoring_and_revision_guard(self):
        p=self.save()
        archived=self.commit(dict(op="voice-archive",id=p["id"],rev=p["rev"]))["profile"]
        self.assertEqual(self.state["voices"][0]["state"],"archived")
        with self.assertRaisesRegex(ValueError,"新版本"):
            self.save(p)
        with self.assertRaises(ValueError):
            self.preview(p["id"])
        restored=self.save(archived)
        self.assertEqual(restored["id"],p["id"])
        self.assertGreater(restored["rev"],archived["rev"])
        self.assertEqual(self.state["voices"][0]["state"],"ready")

    def test_import_warns_blocks_and_reanalysis_reenables(self):
        p=self.save()
        key=p["id"]
        action=dict(op="import",chapters=[dict(id="letter-2",body=LONG)])
        self.assertIn("暂停引用",str(self.call("preview",action=action)["tracking"]))
        self.assertTrue(self.preview(key))
        self.commit(action)
        self.assertEqual(self.state["voices"][0]["changed"],["letter-2"])
        self.assertEqual(self.state["voices"][0]["state"],"check")
        with self.assertRaises(ValueError):
            self.call("voice-source",id=key,chapter="letter-2")
        with self.assertRaises(ValueError):
            self.call("voice-compare",id=key,text="候选")
        with self.assertRaises(ValueError):
            self.preview(key)
        self.assertNotEqual(self.save(p)["summary"],p["summary"])
        self.assertTrue(self.preview(key))

    def test_demo_read_only_and_no_implicit_reference(self):
        path=self.path.parent/"demo.db"
        seed(path)
        demo=Studio(path,demo=True)
        state=demo.request(dict(route="state"))
        def request(route,**kw):
            return demo.request(dict(route=route,version=state["version"],**kw))
        self.assertEqual(request("voice-get",id="example")["count"],3)
        self.assertEqual(state,demo.request(dict(route="state")))
        args=dict(view="author",at="drawer",goal="构思")
        self.assertNotIn("style",json.loads(request("agent-preview",**args)["messages"][1]["content"]))
        with self.assertRaises(ValueError):
            request("agent-preview",style="example",**args)
        with self.assertRaises(ValueError):
            self.call("voice-get",id="example")

    def test_scope_and_minimal_prompt(self):
        p=self.save(groups=["syntax"])
        key=p["id"]
        for kw in [dict(view="reader"),dict(view="person:abc:甲"),dict(at=None),dict(at="letter-2")]:
            with self.assertRaises(ValueError):
                self.preview(key,**kw)
        messages=self.preview(key)["messages"]
        style=json.loads(messages[1]["content"])["context"]["style"]
        self.assertEqual(set(style),{"句长中位数","短句占比","每百字逗号","作者备注"})
        self.assertEqual(style["作者备注"],"动作接续对白。")
        for phrase in ["个人用稿","letter-1","伞架上的信","接夜班的头一天",key]:
            self.assertNotIn(phrase,str(messages))
        args=dict(at="letter-3",view="author",goal="续写",style=key)
        a=self.call("agent-preview",**args)
        self.assertEqual(json.loads(a["messages"][1]["content"])["style"],style)
        self.assertEqual(a["job"]["evidence"],[])
        with self.assertRaises(ValueError):
            self.call("agent-preview",**dict(args,at="letter-1"))

    @patch("novel_agent.assistant.call_local",return_value=LONG)
    def test_chat_reports_and_invalidates_on_edit(self,model):
        p=self.save()
        self.call("write-config",port=1234,model="fixture")
        preview=self.preview(p["id"])
        answer=self.call("write-send",ticket=preview["ticket"])
        self.assertEqual(model.call_args.args[0],preview["messages"])
        key=answer["thread"]
        saved=self.call("write-thread",thread=key)
        self.assertFalse(saved["stale"])
        self.assertGreater(saved["turns"][0]["styleReport"]["count"],0)
        self.save(p,note="允许场景节奏变化。")
        old=self.call("write-thread",thread=key)
        self.assertTrue(old["stale"])
        self.assertNotIn("styleReport",old["turns"][0])

    def test_manual_creator_branch_and_revision(self):
        p=self.save()
        args=dict(at="letter-3",view="author",goal="继续",style=p["id"])
        for answer in ["方案","细纲",LONG]:
            preview=self.call("agent-preview",**args)
            job=self.call("agent-start",ticket=preview["ticket"],mode="manual",answer=answer)["job"]
            args=dict(id=job["id"],count=len(job["steps"]))
        self.assertGreater(job["styleReports"]["draft"]["count"],0)
        branch=self.call("agent-branch",index=2,answer="只写一句。",**args)
        self.assertEqual(branch["styleReports"]["draft"]["count"],0)
        self.assertEqual(job,self.call("agent-get",id=job["id"]))
        self.save(p)
        self.assertTrue(self.call("agent-get",id=job["id"])["stale"])
        with self.assertRaises(ValueError):
            self.call("agent-preview",**args)
