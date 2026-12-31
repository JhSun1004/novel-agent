import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import api_check, craft, craft_check, creator, editor, usage, voice, writing
from novel_agent.ledger import Ledger
from novel_agent.studio import chapter


def codes(body,*args):
    return [r["code"] for r in craft.analyze(body,*args)["findings"]]


class ProseTests(unittest.TestCase):
    def test_cast_parsing_boundaries(self):
        self.assertEqual(craft.cast_lines(" 顾桥|追问｜看表\n沈遥",["dialogue"])[0],
                         dict(name="顾桥",speech="追问",action="看表"))
        for text in ("她","顾桥\n顾桥","顾桥｜"+"问"*121,"顾桥｜问｜看｜走",None,["顾桥"],"｜姓名",
                     "顾桥｜问\x00", "顾桥。", "\n".join("名字"+str(i) for i in range(13))):
            with self.subTest(text=text), self.assertRaises(ValueError):
                craft.cast_lines(text,["dialogue"])
        with self.assertRaises(ValueError):
            craft.cast_lines("顾桥",["syntax"])

    def test_only_adjacent_tags_with_unambiguous_names(self):
        body=('顾桥问：“哪一班？”沈遥说：“末班。”\n“开门！”小顾桥喊道。\n'
              '“不对。”她说。\n顾桥走到窗前。“下雨了。”\n顾桥说：“等等。”沈遥说。\n'
              '“坏引号。\n沈遥问：“有“坏引号。”\n沈遥说：「明天。」')
        got=list(craft.attributed(body,["顾桥","沈遥","小顾桥"],True))
        self.assertEqual(got,[("顾桥",1,"哪一班？"),("沈遥",1,"末班。"),("小顾桥",2,"开门！"),("沈遥",8,"明天。")])
        self.assertEqual(list(craft.attributed("“开门！”小顾桥喊道。\n沈遥说：「明天。」",["顾桥","沈遥"])),[])

    def test_speech_thresholds_and_unattributed_text(self):
        cast=craft.cast_lines("顾桥",["dialogue"])
        def learn(n):
            return craft.learn(cast,['顾桥说：“分针？”\n'*n+'“没有。”\n'*10],False)[0]
        self.assertIsNone(learn(2)["length"])
        self.assertEqual(learn(3)["length"],2)
        self.assertIsNone(learn(4)["questions"])
        self.assertEqual(learn(5)["questions"],100)
        baseline=dict(cast=[learn(5)])
        self.assertEqual(codes("顾桥说：“早。”\n"*4,"用全名。",baseline),[])
        self.assertEqual(codes("顾桥说：“早。”\n"*5,"用全名。",baseline),["speaker-顾桥"])

    def test_adjacent_names_and_echo_respect_full_name_and_dialogue(self):
        s="沈遥走进值班室。门响了一声。沈遥看见墙边的柜子。沈遥没有碰柜子里的银钥匙。"
        self.assertEqual(codes(s,"别碰银钥匙。"),["names","echo"])
        self.assertEqual(codes(s,"别碰银钥匙。用全名和物件全称。"),["echo"])
        self.assertEqual(codes("“"+s+"”","别碰银钥匙。"),[])
        self.assertEqual(codes(s,'指定原句“别碰银钥匙”。用全名。'),[])
        self.assertNotIn("ending",codes("“故事才刚刚开始。”"))
        self.assertNotIn("ending",codes("故事才刚刚开始。","使用章回体。"))

    def test_cues_scene_zones_beats_and_evidence(self):
        body="灯光亮起。她很紧张。\n她很害怕。她很焦虑。\n\n她改口了。\n她松开手。门开了。\n“来了吗？”"
        plan=dict(items=[dict(kind="伏笔",title="雨伞",pending=[dict(move="推进",chapter=4)]),
                         dict(kind="长期约定",title="不切视角")])
        r=craft.analyze(body,memory=plan)
        self.assertEqual(r["scene"]["type"],"视觉")
        self.assertEqual(len(r["zones"]),3)
        self.assertEqual([e["word"] for e in r["cues"]],["紧张","害怕","改口","松开"])
        self.assertEqual(r["closing"],dict(line=6,type="问句",quote="“来了吗？”"))
        self.assertEqual(r["beats"],[dict(kind="伏笔",title="雨伞",move="推进",chapter=4)])
        self.assertEqual(r["findings"][0]["other"],1)
        self.assertEqual(r["findings"][0]["line"],2)
        self.assertEqual(r["findings"][0]["area"],"motive")
        self.assertNotIn("雨伞",str(craft.hints(r)))

    def test_dialogue_mask_and_distance(self):
        self.assertNotIn("gesture",codes("她点了点头。"*2+"“他点了点头。”"))
        self.assertNotIn("gesture",codes("她点了点头。"*2+"灯灭了。"*6+"她点了点头。"))
        self.assertNotIn("feeling",codes("她很焦虑。"*3,"排比"))
        self.assertEqual(codes("我突然"+"走"*30+"。"*3),[])

    def test_late_transfer_echo_keeps_matching_excerpt(self):
        s="他在原地等了很久，"*32+"没有递给沈遥。"
        finding=craft.analyze(s,"取出信封，暂不转交。")["findings"][0]
        self.assertIn("没有递给",finding["quote"])
        self.assertIn(finding["quote"],s)
        self.assertEqual(codes(s,"取出信封。"),[])

    def test_paired_ending_keeps_both_sounds(self):
        for tail in ("笃。笃。","笃。\n笃。"):
            report=craft.analyze("门轴响了一声。\n"+tail)
            self.assertEqual(report["scene"]["type"],"听觉")
            self.assertEqual(report["closing"]["quote"],tail)
            self.assertEqual(report["closing"]["line"],2)
            self.assertFalse(report["findings"])


class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.db=Ledger()
        self.addCleanup(self.db.db.close)
        self.basic,self.profile=craft_check.setup(self.db)
        self.options=dict(at="scene",style=self.profile["id"],title="夜班",body="他没有打开纸袋。",goal=craft_check.GOAL)

    def test_no_sample_in_model_inputs_and_no_extra_fact(self):
        report=editor.prepare(self.db,self.options)
        self.assertEqual(report["evidence"],[])
        self.assertEqual(report["issues"][0]["kind"],"suggestion")
        self.assertEqual(report["issues"][0]["refs"],[])
        job,messages=craft_check.request(self.db,self.profile)
        chat=writing.compose(self.db,dict(view="author",mode="draft",request=craft_check.GOAL,**self.options))
        for prompt in (messages,editor.messages(report),chat["messages"]):
            self.assertIn("表盘转向掌心",str(prompt))
            self.assertNotIn("你要真想知道",str(prompt))
            self.assertNotIn("早班",str(prompt))
        self.assertNotIn("怀表",str(self.profile["guide"]))
        self.assertNotIn("cast",self.basic["guide"])
        self.assertNotIn("人物口吻与动作",voice.model_style(self.basic["guide"]))
        self.assertEqual(self.db.notes(),{})

    def test_editor_snapshot_marks_style_changes(self):
        report=editor.persist(self.db.db,editor.prepare(self.db,self.options))
        self.assertFalse(editor.stale(self.db,report))
        updated=editor.decide(self.db,dict(id=report["id"],rev=report["rev"],index=0,decision="accept"))
        self.assertEqual(updated["issues"][0]["decision"],"accept")
        voice.change(self.db,dict(op="voice-archive",id=self.profile["id"],rev=self.profile["rev"]))
        self.assertTrue(editor.stale(self.db,report))
        with self.assertRaises(ValueError):
            editor.prepare(self.db,self.options)

    def test_future_and_character_view_refused(self):
        docs=self.db.docs()
        docs["next"]=chapter("next","后一章",2,craft_check.SAMPLE)
        self.db.sync_documents("钟表铺",docs,apply=True)
        later=voice.change(self.db,dict(op="voice-save",fields=dict(title="未来",ids=["next"],
            groups=["dialogue"],cast="顾桥｜新习惯")))["profile"]
        with self.assertRaises(ValueError):
            editor.prepare(self.db,dict(self.options,style=later["id"]))
        with self.assertRaises(ValueError):
            writing.context(self.db,dict(self.options,mode="draft",view="reader"))

    def test_actionable_advice_is_not_automatic_repair(self):
        job,_=craft_check.request(self.db,self.profile)
        job["spec"]["repair"]=True
        job["steps"].append(dict(stage="draft",output=self.options["body"]))
        status=creator.status(job)
        self.assertEqual(status["proseReports"]["draft"]["findings"][0]["code"],"echo")
        self.assertIn("可能在复述",creator.prompt(job)[1]["content"])
        job["steps"].append(dict(stage="audit",output=dict(summary="待作者确认",issues=[dict(kind="question")])))
        self.assertEqual(creator.remaining(job),[])
        job["steps"][-1]["output"]["issues"]=[dict(kind="conflict")]
        self.assertNotIn("prose",json.loads(creator.prompt(job)[1]["content"]))
        job["steps"].append(dict(stage="revise",output="她站在门外。"))
        content=json.loads(creator.prompt(job)[1]["content"])
        self.assertEqual(content["prose"]["signals"],[])
        self.assertNotIn(self.options["body"],str(content))
        self.assertEqual(set(creator.status(job)["proseReports"]),{"draft","revise"})

    def test_standalone_profile_comparison_limit(self):
        payload=dict(route="voice-compare",id=self.profile["id"],text="雨停了。")
        self.assertIn("prose",voice.read(self.db,payload))
        self.assertNotIn("prose",voice.read(self.db,dict(payload,text="雨停了。"*6001)))


class ProbeTests(unittest.TestCase):
    def test_offline_and_no_secrets(self):
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.assistant.complete") as answer, \
                patch("novel_agent.provider.validate_key") as key:
            path=api_check.run_test("","","","craft",Path(tmp),None)
            report=json.loads(path.read_text(encoding="utf-8"))
        answer.assert_not_called()
        key.assert_not_called()
        self.assertTrue(report["passed"],report["checks"])
        self.assertEqual(report["usage"]["responses"],0)
        self.assertEqual(report["drafts"],{})

    def test_paired_generation_single_variable_and_usage(self):
        def generate(messages,model,endpoint):
            usage.observe({"usage":{"prompt_tokens":100,"completion_tokens":20}},model,endpoint)
            return "顾桥把表盘转向掌心。门铃响了。" if "人物口吻与动作" in messages[1]["content"] else "门铃响了。"
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.provider.chat",side_effect=generate) as model:
            path=api_check.run_test("https://example.invalid/v1","test-placeholder","fixture","prose",Path(tmp),None)
            raw=path.read_text(encoding="utf-8")
        self.assertNotIn("test-placeholder",raw)
        data=json.loads(raw)
        self.assertTrue(data["passed"])
        self.assertEqual(model.call_count,2)
        self.assertEqual(data["usage"]["total"],240)
        self.assertEqual(set(data["answerKey"]),{"A","B"})
        for k,v in data["answerKey"].items():
            self.assertEqual("表盘" in data["drafts"][k],v=="附加人物参考")
        inputs=[json.loads(call.args[0][1]["content"]) for call in model.call_args_list]
        for request in inputs:
            request["style"].pop("人物口吻与动作",None)
        self.assertEqual(inputs[0],inputs[1])

    def test_failed_generation_stops_and_keeps_first_draft(self):
        with patch("novel_agent.assistant.call_local",side_effect=["屋里只剩两人。",ValueError("中断")]) as model:
            report=craft_check.run("fixture")
        self.assertFalse(report["passed"])
        self.assertEqual(model.call_count,2)
        self.assertEqual(report["drafts"],{"A":"屋里只剩两人。"})
        with patch("novel_agent.assistant.call_local",return_value="") as model:
            self.assertFalse(craft_check.run("fixture")["passed"])
            self.assertEqual(model.call_count,1)
        with self.assertRaises(ValueError):
            craft_check.run(endpoint="https://example.invalid/v1")
