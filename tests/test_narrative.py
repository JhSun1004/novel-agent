"""Independent fixtures. No private library, external server or operator configuration."""
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from novel_agent import api_check, continuity, creator, longform, narrative, threads
from novel_agent.ledger import Ledger
from novel_agent.studio import chapter
from test_stability import interrupted, respond


def states(text):
    return [r for _,r in continuity.events(text) if r]


def sample():
    return {key:chapter(key,key,pos,body,kind) for pos,(key,kind,body) in enumerate((
        ("one","final","十一点零七分，警铃响了。\n沈岚的右手受伤。\n林牧走进车站。\n风筝上写着蓝鲸代号。\n\n原来这是出港凭据。\n他决定改道。\n"+"雨声不停。"*410),
        ("two","draft","草稿独有的蓝鲸代号。沈岚走进库房。"),
        ("three","outline","提纲独有的蓝鲸代号。"),
        ("four","final","零点二十，灯灭了。\n沈岚把信封递进林牧的左手。\n她再次看见蓝鲸代号。"),
        ("five","final","未来独有的蓝鲸代号。沈岚走进医院。")),1)}


class Actions(unittest.TestCase):
    def test_completed_transfer_frames(self):
        for phrase in ("沈岚把信封从自己左手递进林牧的右手","沈岚将信封从自己的右手递到林牧的手里",
                       "沈岚从自己的手里把信封递进林牧的右手","沈岚把信封放入林牧的掌心",
                       "林牧用左手从沈岚手中接过了信封","信封被沈岚放进了林牧的手里"):
            with self.subTest(phrase=phrase):
                move,=states(phrase+"。")
                self.assertEqual((move["actor"],move["action"],move["name"],move["value"]),
                                 ("沈岚","交接","信封","林牧持有"))
                self.assertEqual(move["text"],phrase)

    def test_no_invented_transfers(self):
        line="沈岚把信封递进林牧的手里"
        for s in ("如果"+line,"“"+line+"。”",line+"？","沈岚把信封送到林牧的手边。",
                  "沈岚把信封递到林牧面前，林牧没接。","沈岚试图把信封递进林牧的手里。",
                  "沈岚没把信封递进林牧的手里。","沈岚把信封从别人左手递进林牧的手里。",
                  "沈岚把信封递进她的手里。","沈岚把信封递进沈岚的手里。"):
            self.assertFalse([r for r in states(s) if r["action"]=="交接"],s)

    def test_instrument_and_distinct_item_names(self):
        first,second=states("沈岚把铜钥匙从自己左手递进林牧的左手。\n林牧用左手攥紧钥匙。")
        self.assertEqual((first["value"],second["actor"],second["value"]),("林牧持有","林牧","林牧持有"))
        self.assertNotEqual(first["name"],second["name"])

    def test_offer_and_acceptance(self):
        s="沈岚把信封递到林牧手边。\n\n林牧接过信封。"
        event,=narrative.extract(s)
        self.assertEqual((event["line"],event["offerLine"],event["action"]),(3,1,"交接"))
        for middle in ("次日，","林牧摇了摇头。\n","“先放下。”\n"):
            self.assertFalse(any(r["action"]=="交接" for r in states(s.replace("\n\n","\n"+middle))))


class Threads(unittest.TestCase):
    body="她翻开交班簿。\n\n“这三短笛表示请求联络。”\n\n纸上有个墨点。\n\n“昨天的三声短笛，没有人回应。”\n\n“我去核对。”"
    trace=dict(line=3,quote="三短笛表示请求联络",state="ok")

    def test_dialogue_preserves_literal_warning_and_lines(self):
        track=threads.river_thread(self.body,"交班簿",self.trace)
        self.assertTrue(track["linked"])
        self.assertEqual(track["marker"]["line"],7)
        self.assertEqual(track["evidence"]["reading"]["line"],3)
        self.assertEqual(track["evidence"]["response"]["line"],9)
        self.assertTrue(track["formWarnings"])
        for row in track["evidence"].values():
            self.assertIn(row["quote"],self.body.splitlines()[row["line"]-1])

    def test_variant_with_evidence_still_warns(self):
        track=threads.river_thread(self.body.replace("三声短笛","短笛响了三声"),"交班簿",self.trace)
        self.assertTrue(track["linked"] and track["formWarnings"])

    def test_no_keyword_only_or_cross_scene_pass(self):
        for unrelated in ("她决定回家吃饭","又响起三声短笛"):
            result=threads.river_thread(self.body.replace("三短笛表示请求联络",unrelated),"交班簿",
                                        dict(self.trace,quote=unrelated))
            self.assertFalse(result["linked"])
        for text in (self.body.replace("交班簿","日历"),self.body.replace("\n","\n***\n",1),
                     self.body.replace("她翻开交班簿。","交班簿和笛声毫无关系。")):
            self.assertFalse(threads.river_thread(text,"交班簿",self.trace)["linked"])
        for change in (dict(line=4),dict(state="uncertain"),dict(quote="三短笛"),
                       dict(line=5,quote="纸上有个墨点"),dict(quote="不存在的引文")):
            track=threads.river_thread(self.body,"交班簿",dict(self.trace,**change))
            self.assertFalse(track["linked"])


class Recall(unittest.TestCase):
    def test_clock_roles_and_literal_ambiguity(self):
        src="十一点零七分，电话响了。调度员说零点前还在。\n“昨晚还在。\n23:07 我见过他。”\n快一点。她点头。\n次日，零点二十。"
        stamps=list(narrative.times(src))
        self.assertEqual([s["value"] for s in stamps],["十一点零七分","零点前","昨晚","23:07","次日","零点二十"])
        self.assertEqual([(s["action"],s["context"]) for s in stamps[:2]],
                         [("时刻","叙述"),("界限或约数","转述或非现场")])
        self.assertEqual(stamps[3]["context"],"引语")
        for s in stamps:
            self.assertTrue(src.splitlines()[s["line"]-1][s["column"]-1:].startswith(s["value"]))

    def test_full_timeline_has_verifiable_spans(self):
        docs=sample()
        report=narrative.timeline(docs,"four")
        self.assertEqual([c["doc"] for c in report["chapters"]],["one","four"])
        found=set()
        for c in report["chapters"]:
            doc=docs[c["doc"]]
            self.assertEqual(doc["digest"],c["digest"])
            for e in c["entries"]:
                line=doc["body"].splitlines()[e["line"]-1]
                self.assertTrue(line[e["quoteColumn"]-1:].startswith(e["quote"]))
                found.add(e["kind"])
        self.assertEqual(found,{"时间","位置","伤势","物件"})
        with self.assertRaises(ValueError):
            narrative.timeline(docs,"two")

    def test_preview_and_cache_respect_scope_and_revisions(self):
        docs=sample()
        index=narrative.cache()
        options=dict(at="four",view="author",goal="追踪“蓝鲸代号”，林牧在何处，沈岚伤势如何？",excerpt=True)
        with Ledger() as db:
            db.sync_documents("临时测试",docs,apply=True)
            default=creator.prepare(db,options)
            self.assertNotIn("narrativeMemory",creator.prompt(default)[1]["content"])
            old=creator.prepare(db,dict(options,recall=True),index=index)
            self.assertEqual(default["evidence"],old["evidence"])
            payload=json.loads(creator.prompt(old)[1]["content"])
            memory=payload["narrativeMemory"]
            self.assertEqual(memory["chapters"],2)
            self.assertNotIn("独有",str(memory))
            self.assertIn("十一点零七分",str(memory))
            self.assertIn("出港凭据",str(memory))
            self.assertIn("他决定改道",str(memory))
            self.assertEqual(db.notes(),{})
            self.assertFalse(creator.stale(db,old,index=index))
            docs["one"]=chapter("one","one",1,"22:35，警铃响了。")
            db.sync_documents("临时测试",docs,apply=True)
            self.assertTrue(creator.stale(db,old,index=index))
            new=creator.prepare(db,old["spec"],index=index)
            self.assertNotIn("出港凭据",str(new))
            self.assertIn("22:35",str(new))
            self.assertGreater(index.cache_info().hits,0)

    def test_opt_in_and_view_restrictions(self):
        with Ledger() as db:
            db.sync_documents("临时测试",sample(),apply=True)
            opts=dict(at="four",view="author",goal="蓝鲸代号",recall=True)
            for change in (dict(view="reader"),dict(view="character:林牧"),dict(at=None),
                           dict(focus="unknown"),dict(recall="true")):
                with self.assertRaises(ValueError):
                    creator.prepare(db,dict(opts,**change))
            job=creator.prepare(db,opts)
            self.assertEqual(job["evidence"],[])
            self.assertTrue(job["narrativeMemory"]["entries"])

    def test_budget_and_early_rare_signal(self):
        docs={str(i):chapter(str(i),"第"+str(i)+"章",i,
                             "凌晨三点，河水上涨。\n"+("旧桥下有琥珀色封条。" if i==2 else "旧桥下水流很急。"))
              for i in range(1,101)}
        data=narrative.recall(docs,"99","查明琥珀色封条的来历")
        self.assertIn("琥珀色封条",str(data))
        self.assertLessEqual(len(data["entries"]),14)
        self.assertLessEqual(len(json.dumps(data["entries"],ensure_ascii=False)),4600)
        self.assertTrue(all(x["pos"]<=99 for x in data["entries"]))

    def test_current_draft_hints_are_not_evidence(self):
        with Ledger() as db:
            db.sync_documents("临时测试",sample(),apply=True)
            body="次日，沈岚翻出蓝鲸代号。\n\n原来风筝上留着半枚指印。\n她决定回去。\n***\n他赶往南站。"
            job=creator.prepare(db,dict(at="four",view="author",recall=True,loop=True,
                                goal="追踪“蓝鲸代号”",initial=body))
            info=creator.status(job)["narrativeReports"]["draft"]
            payload=json.loads(creator.prompt(job)[1]["content"])
            self.assertEqual(payload["narrativeHints"],info)
            self.assertEqual([r["line"] for r in info["thread"]["matches"]],[1,3,4])
            self.assertEqual(info["clocks"][0]["value"],"次日")
            self.assertNotIn("半枚指印",str(payload["evidence"])+str(payload["narrativeMemory"]))
            missing=narrative.review(job["narrativeMemory"],"她把代号抄了下来。")
            self.assertEqual(missing["thread"]["matches"],[])
            self.assertNotIn("剧情缺失",missing["thread"]["status"])

    def test_cli_export_is_new_file_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            dbpath=Path(tmp)/"fixture.db"
            with Ledger(dbpath,create=True) as db:
                db.sync_documents("临时测试",sample(),apply=True)
            out=Path(tmp)/"timeline.json"
            cmd=[sys.executable,"-B","-X","utf8","-m","novel_agent","timeline",
                 "--db",str(dbpath),"--at","four","--out",str(out)]
            subprocess.run(cmd,check=True,capture_output=True)
            data=out.read_bytes()
            self.assertEqual(len(json.loads(data)["chapters"]),2)
            self.assertNotEqual(subprocess.run(cmd,capture_output=True).returncode,0)
            self.assertEqual(out.read_bytes(),data)


class Replay(unittest.TestCase):
    def test_missing_unrecognized_and_conflict_are_distinct(self):
        from novel_agent.longform_samples import CHAPTERS
        for change,expected in (("她站在柜前。","指定内容缺失"),
                                ("铜钥匙已换了地方。","动作待核"),
                                ("纪衡从抽屉里取出铜钥匙。","动作冲突")):
            body=CHAPTERS[0].replace("邵晴从抽屉里取出铜钥匙。",change).replace("铜钥匙柄","钥匙柄")
            if expected=="指定内容缺失":
                body=body.replace("铜钥匙","钥匙")
            with patch("novel_agent.longform_samples.CHAPTERS",(body,*CHAPTERS[1:])):
                r=longform.run()
            self.assertFalse(r["passed"])
            assessment=r["chapters"][0]["assessment"]
            self.assertIn(expected,[f["category"] for f in assessment["findings"]])

    def test_evidence_coverage_is_not_retroactive(self):
        row=dict(evidence=[dict(text="值班员说零点前还在。")],priorPassages=[],steps=[],candidate="零点二十。")
        clock="十一点零七分，电话响起。"
        old=longform.clock_coverage(row,clock)
        self.assertFalse(old["outsideEvidence"][0]["recalledIn"])
        self.assertTrue(any("十一点零七分" in s for s in api_check.ruling_lines(dict(timeCoverage=old))))
        row.update(narrativeMemory=dict(entries=[dict(quote=clock)]),steps=[dict(stage="audit",recalled=True)])
        self.assertEqual(longform.clock_coverage(row,clock)["outsideEvidence"][0]["recalledIn"],["audit"])

    def test_replay_preserves_old_prompts_and_checks_new_ones(self):
        source=interrupted(8)
        bad=deepcopy(source)
        bad["chapters"][0]["narrativeMemory"]["entries"][0]["quote"]="伪造的前文"
        with self.assertRaises(ValueError):
            longform.preview(bad)
        for row in source["chapters"]:
            row.pop("narrativeMemory",None)
            for step in row["steps"]:
                step.pop("recalled",None)
        with patch("novel_agent.assistant.complete") as offline:
            verdict=longform.rejudge(source)
            offline.assert_not_called()
        self.assertEqual((verdict["verified"],verdict["resume"]["callLimit"]),(2,4))
        self.assertTrue(all(not c["timeCoverage"]["additionalStages"] for c in verdict["chapters"]))
        with patch("novel_agent.assistant.complete",side_effect=respond) as fixture:
            result=longform.run("fixture",resume=source)
        self.assertTrue(result["passed"],result.get("error"))
        self.assertEqual(fixture.call_count,4)
        for row in result["chapters"][:2]:
            self.assertNotIn("narrativeMemory",row)
        self.assertIn("narrativeMemory",result["chapters"][2])
        rows=result["chapters"][2]["narrativeMemory"]["entries"]
        self.assertEqual({r["doc"] for r in rows if r["reason"]=="前章审读原句"},{"chapter2","chapter3"})
        self.assertNotIn("核对称呼。",str(rows))
        self.assertEqual(longform.rejudge(result)["verified"],3)
