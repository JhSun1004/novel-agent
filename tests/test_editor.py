import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import editor
from novel_agent.edit_checks import analyze, AREAS
from novel_agent.studio import Studio, seed


TEXT = """开门了。

记者周岚知道底片少了一张。
她把登记簿翻到最后一页，手指停在那个空白的格子上。
记者忽然决定把底片交给她。
她把登记簿翻到最后一页，手指停在那个空白的格子上。
18:10，窗外的信号灯由红转绿。
十分钟后，墙上的电子钟跳到了18:25。"""


def item(**kw):
    return {**dict(area="logic",kind="question",title="核对交接",line=3,
                   quote="记者周岚知道",reason="是否有依据？",fix="保留悬念。",refs=[]),**kw}


def answer(*items):
    return json.dumps(dict(assessment={k:"已检查，信息有限" for k in AREAS},issues=items),ensure_ascii=False)


class LocalChecks(unittest.TestCase):
    def test_time_gaps_chinese_digits_rollover_and_exceptions(self):
        for s in ("23:55，十分钟后00:05。","12:30，三分钟后12:33。十分钟后12:43。",
                  "十二点十分，二十分钟后十二点三十分。","12:00，次日十分钟后15:12。",
                  "12:00，约莫十分钟后12:15。","10:00，10:45。"):
            self.assertEqual(analyze(s,[])["issues"],[],s)
        for s in ("十二点十分。\n十一分钟后十二点四十五分。","10:00，20 分钟后 10:30。",
                  "23:54。\n\n十分钟后，00:00。"):
            row,=analyze(s,[])["issues"]
            self.assertEqual(row["area"],"logic")
            self.assertIn(row["quote"],s.splitlines()[row["line"]-1])

    def test_same_speaker_false_positive_and_letter_case(self):
        evidence=[dict(text="记者知道照片已经寄出。",ref="R1",layer="character")]
        self.assertFalse(analyze("记者知道照片已经寄出。",evidence)["issues"])
        self.assertFalse(analyze("记者知道底片尚未冲洗。",evidence)["issues"])
        row,=analyze("邮差知道照片已经寄出。",evidence)["issues"]
        self.assertEqual((row["kind"],row["refs"]),("question",["R1"]))

    def test_repeated_dialogue_and_long_exposition(self):
        result=analyze('“等等！”\n“等等。”\n“等等。”\n'+'一'*250,[])
        self.assertEqual([i["title"] for i in result["issues"]],["相同短对白密集出现","长段集中说明"])
        self.assertEqual(result["issues"][0]["other"],1)
        self.assertFalse(analyze('“等等。”\n“等等。”\n'+'\n'*12+'“等等。”',[])["issues"])

    def test_limit_and_location_preservation(self):
        text="一行文字重复好多次以便核实意见数量。\n"*32
        r=analyze(text,[])
        self.assertEqual((len(r["issues"]),r["omitted"]),(10,21))
        self.assertTrue(all(row["other"]==1 for row in r["issues"]))


class EditorTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"book.db"
        seed(self.path)
        self.refresh()

    def refresh(self):
        self.app=Studio(self.path)
        self.state=self.app.request(dict(route="state"))

    def call(self,name,**kw):
        return self.app.request(dict(route="editor-"+name,version=self.state["version"],**kw))

    def preview(self,**kw):
        options=dict(title="试读",at="drawer",body=TEXT,memory=True)
        return self.call("preview",**{**options,**kw})

    def save(self,preview,mode="local",**kw):
        return self.call("save",ticket=preview["ticket"],mode=mode,**kw)

    def other(self,route,**kw):
        return self.app.request(dict(route=route,version=self.state["version"],**kw))

    def replace(self,key,body):
        action=dict(op="import",chapters=[dict(id=key,body=body)])
        self.other("apply",action=action,ticket=self.other("preview",action=action)["ticket"])
        self.state=self.app.request(dict(route="state"))

    def configure(self,name="test"):
        self.other("write-config",model=name,port=1234)

    @patch("novel_agent.assistant.call_local")
    def test_five_areas_offline_and_no_implicit_changes(self,call):
        p=self.preview(body=TEXT.replace("\n","\r\n"))
        report=p["report"]
        self.assertEqual({r["area"] for r in report["issues"]},set(AREAS))
        self.assertEqual(report["target"],5)
        self.assertTrue(report["due"][0]["line"])
        self.assertNotIn("反光",str(p))
        refs={r["ref"] for r in report["evidence"]}
        for row in report["issues"]:
            self.assertIn(row["quote"],TEXT.splitlines()[row["line"]-1])
            self.assertLessEqual(set(row["refs"]),refs)
        self.assertEqual(self.call("list")["rows"],[])
        saved=self.save(p,body="未预览",issues=[])
        self.assertEqual(saved["body"],TEXT)
        self.assertEqual(len(saved["issues"]),len(report["issues"]))
        with self.assertRaises(ValueError):
            self.save(p)
        self.assertEqual(self.state,self.app.request(dict(route="state")))
        call.assert_not_called()

    def test_due_with_no_candidate_passage_and_no_planning_promotion(self):
        p=self.preview(body="天亮。",target=8)
        self.assertIn("反光",str(p))
        self.assertTrue(p["report"]["due"])
        self.assertTrue(all(b["line"] is None for b in p["report"]["due"]))
        self.assertEqual(p["report"]["evaluation"]["thread"]["status"],"回看节点")
        self.assertFalse(p["report"]["issues"])
        self.assertEqual(self.preview(memory=False)["report"]["due"],[])
        self.assertNotIn("反光",str(self.preview(at="arrival",memory=False)))
        self.assertNotIn("底片",str(self.preview(memory=False,at=None,body="天亮。")))

    def test_coverage_conflict_priority_and_decision(self):
        free=self.preview(at=None,memory=False,body="灯亮了。")["report"]
        self.assertEqual(free["evaluation"]["knowledge"]["status"],"缺少对照")
        p=self.preview()
        ref=next(row["ref"] for row in p["report"]["evidence"] if row["layer"]=="fact")
        r=self.save(p,"manual",answer=answer(item(kind="conflict",refs=[ref])))
        self.assertEqual(r["issues"][0]["kind"],"conflict")
        self.assertEqual(r["evaluation"]["logic"]["status"],"优先核对")
        changed=self.call("mark",id=r["id"],rev=1,index=0,decision="keep")
        self.assertEqual(changed["evaluation"]["logic"]["status"],"有待核项")
        self.assertEqual(self.state,self.app.request(dict(route="state")))

    def test_final_snapshot_excludes_self_and_future(self):
        data=self.call("input",id="paper")
        opts=dict(source="paper",sourceDigest=data["digest"],body=data["body"],memory=False)
        for at in ("paper","drawer","guess"):
            with self.assertRaises(ValueError):
                self.preview(at=at,**opts)
        p=self.preview(at="arrival",**opts)
        self.assertTrue(all(row.get("doc")=="arrival" for row in p["report"]["evidence"]))
        with self.assertRaisesRegex(ValueError,"原稿已更新"):
            self.preview(**dict(opts,sourceDigest="wrong"))
        self.assertEqual(self.call("input",id="paper"),data)

    def test_fact_denial_and_scope(self):
        text="记者周岚没有把木盒交给修复师周岚。"
        p=self.preview(body=text,memory=False)
        negative,=p["report"]["issues"]
        self.assertEqual(negative["title"],"否定了已有记录")
        self.assertEqual(negative["kind"],"question")
        self.assertFalse(self.preview(body=text,memory=False,at=None)["report"]["issues"])
        for bad in [dict(title=""),dict(body=" \n "),dict(body="稿"*24001),dict(view="reader"),
                    dict(view="person:any:甲"),dict(at=None,memory=True),dict(at="guess"),dict(memory="x"),
                    dict(target=1),dict(parent="missing")]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                self.preview(**bad)

    def test_invalid_model_outputs_and_literal_validation(self):
        r=self.preview()["report"]
        weak=next(row["ref"] for row in r["evidence"] if row["layer"]=="character")
        plan=next(row["ref"] for row in r["evidence"] if row["layer"]=="memory")
        for bad in ["无 JSON","{}",answer(*[item()]*16),answer(item(area="jump")),answer(item(quote="伪造")),
                    answer(item(quote="开门了",line=True)),answer(item(line=2)),answer(item(quote="知道",line=1)),
                    answer(item(refs=["R666"])),answer(item(kind="conflict",refs=[weak,plan])),
                    answer(item(kind="conflict")),answer(item(foo="bar")),answer(item(fix=""))]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                editor.validate(r,bad)
        valid=next(row["ref"] for row in r["evidence"] if row["layer"]=="fact")
        _,out=editor.validate(r,answer(item(kind="conflict",refs=[valid])))
        self.assertEqual(out[0]["kind"],"conflict")

    def test_reports_reopen_decisions_optimistic_version_and_repeat(self):
        r=self.save(self.preview())
        self.refresh()
        self.assertEqual(self.call("get",id=r["id"]),r)
        params=dict(id=r["id"],rev=r["rev"],index=0,decision="accept",note="检查消息传递。")
        changed=self.call("mark",**params)
        with self.assertRaisesRegex(ValueError,"其他窗口"):
            self.call("mark",**params)
        self.assertEqual(changed["issues"][0]["note"],params["note"])
        again=self.preview(parent=r["id"],body=TEXT.replace("18:25","18:20"))
        results=again["report"]["comparison"]
        self.assertEqual(results[0]["decision"],"accept")
        self.assertFalse(next(v for v in results if v["title"]=="时间间隔需核对")["again"])
        self.assertTrue(next(v for v in results if v["area"]=="knowledge")["again"])
        newer=self.save(again)
        self.assertTrue(all(t["decision"]=="open" for t in newer["issues"]))
        self.assertEqual(self.call("get",id=r["id"]),changed)
        self.assertEqual(len(self.call("list")["rows"]),2)

    def test_source_or_evidence_change_does_not_overwrite_report(self):
        draft=self.call("input",id="guess")
        p=self.preview(source="guess",sourceDigest=draft["digest"])
        report=self.save(p)
        other=self.save(self.preview(memory=False))
        self.replace("guess","改了草稿。")
        self.assertTrue(self.call("get",id=report["id"])["stale"])
        self.assertFalse(self.call("get",id=other["id"])["stale"])
        self.replace("arrival","一切变了。")
        self.assertTrue(self.call("get",id=other["id"])["stale"])
        with self.assertRaisesRegex(ValueError,"依据"):
            self.call("mark",id=other["id"],index=0,rev=1,decision="keep")

    @patch("novel_agent.assistant.call_local")
    def test_manual_format_error_can_retry(self,model):
        p=self.preview()
        with self.assertRaises(ValueError):
            self.save(p,"manual",answer="bad")
        r=self.save(p,"manual",answer=answer(item()))
        self.assertEqual(r["model"],"手动录入")
        self.assertEqual(r["issues"][-1]["origin"],"deep")
        model.assert_not_called()

    @patch("novel_agent.assistant.call_local")
    def test_model_sees_preview_only_and_invalid_response_is_not_saved(self,model):
        self.configure()
        model.return_value=answer(item())
        p=self.preview()
        model.assert_not_called()
        r=self.save(p,"model",messages=["额外指令"],model="other",port=2222)
        model.assert_called_once_with(p["messages"],"test",1234)
        self.assertEqual(set(r["assessment"]),set(AREAS))
        self.assertEqual(r["issues"][-1]["line"],3)
        model.return_value=answer(item(quote="伪造"))
        with self.assertRaises(ValueError):
            self.save(self.preview(),"model")
        self.assertEqual(len(self.call("list")["rows"]),1)

    @patch("novel_agent.assistant.call_local")
    def test_model_and_document_version_guard(self,model):
        p=self.preview()
        with self.assertRaises(ValueError):
            self.save(p,"model")
        self.configure()
        with self.assertRaises(ValueError):
            self.save(p,"model")
        model.assert_not_called()
        def raced(*args):
            self.replace("arrival","两人都走了。")
            return answer()
        model.side_effect=raced
        with self.assertRaisesRegex(ValueError,"更新"):
            self.save(self.preview(),"model")
        self.assertEqual(self.call("list")["rows"],[])

    @patch("novel_agent.assistant.call_local")
    def test_model_switched_mid_request(self,model):
        self.configure()
        def switched(*args):
            self.configure("other")
            return answer()
        model.side_effect=switched
        with self.assertRaisesRegex(ValueError,"模型设置"):
            self.save(self.preview(),"model")
        self.assertEqual(self.call("list")["rows"],[])
