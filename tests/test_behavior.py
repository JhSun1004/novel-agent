import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import (api_check, behavior, behavior_check, craft, craft_check,
                         creator, editor, semantic, usage, voice, writing)
from novel_agent.edit_checks import AREAS
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, chapter, seed

BODY='顾桥问：“几点打烊？”\n\n沈遥说：“船六点开。”'
ROW=dict(line=3,quote="船六点开",beforeLine=1,before="几点打烊",reason="借船期岔开话题。",fix="根据船期追问。")


def review(**changes):
    content={key:None for key in semantic.TOPICS}
    content.update(exchange=dict(ROW))
    content.update(changes)
    return dict(assessment={key:"材料有限。" for key in AREAS},issues=[],readings=content)


def prepared(db):
    craft_check.setup(db)
    fields=dict(title="夜班",groups=["dialogue"],ids=["scene"],cast=behavior_check.CAST,
                behavior=behavior_check.BEHAVIOR)
    return voice.change(db,dict(op="voice-save",fields=fields))["profile"]


class Behavior(unittest.TestCase):
    def setUp(self):
        self.db=Ledger()
        self.addCleanup(self.db.db.close)
        self.profile=prepared(self.db)
        self.guide=self.profile["guide"]

    def test_optional_schema(self):
        self.assertEqual(behavior.parse(""),[])
        row=behavior.parse("顾桥|信任｜有矛盾|核对")[0]
        self.assertIsNone(row["limit"])
        self.assertIn("核对",behavior.describe(row))
        for data in (False,["名"],"他|信任|有矛盾|核对","顾桥|信任||核对","顾桥|信任|触发|回应|看表",
                     "顾桥|信任|触发|回应|看表|10","顾桥|信任|触发|回应|看表|-1","名字|甲|乙|丙\n"*2,
                     "名字|甲|乙|丙\x00", "名"+"字"*3001,"\n".join(f"人{i}|甲|乙|丙" for i in range(13))):
            with self.subTest(data=str(data)[:50]),self.assertRaises(ValueError):
                behavior.parse(data)

    def test_only_explicit_actors_scoped_and_bounded(self):
        body='顾桥说：“顾桥看表。”\n沈遥看表。小顾桥看表。顾桥没有看表。顾桥看表。\n\n顾桥又看表。'
        r=craft.analyze(body,guide=self.guide)
        self.assertEqual(r["habits"][0]["lines"],[2,4])
        hint=next(h for h in r["findings"] if h["code"]=="habit-顾桥")
        self.assertEqual((hint["line"],hint["other"]),(4,2))
        self.assertIn(hint["quote"],body.splitlines()[3])
        self.assertEqual(craft.analyze(body)["habits"],[])
        never=dict(behavior=behavior.parse("顾桥|甲|乙|丙|看表|0"))
        self.assertEqual(craft.analyze("顾桥看表。",guide=never)["findings"][0]["area"],"motive")

    def test_reference_reaches_only_selected_views_and_not_evidence(self):
        options=dict(view="author",at="scene",style=self.profile["id"],goal="续写")
        options2=dict(options,mode="draft",request="试写")
        msg=writing.compose(self.db,options2)["messages"]
        job=creator.prepare(self.db,options)
        report=editor.prepare(self.db,dict(options,title="审核",body=BODY))
        for prompt in (msg,creator.prompt(job),editor.messages(report,literary=True)):
            self.assertIn("避免冤枉人",str(prompt))
            self.assertNotIn("豆浆还热",str(prompt))
            self.assertIn("触发",prompt[0]["content"])
        self.assertEqual(report["evidence"],[])
        self.assertNotIn("避免冤枉人",str(editor.messages(editor.prepare(self.db,dict(title="新稿",body=BODY)))))
        for view in ("reader","顾桥"):
            with self.assertRaises(ValueError):
                writing.compose(self.db,dict(options2,view=view))
        docs=self.db.docs()
        docs["older"]=chapter("older","昨天",0,"天亮了。")
        self.db.sync_documents("钟表铺",docs,apply=True)
        with self.assertRaises(ValueError):
            creator.prepare(self.db,dict(options,at="older"))

    def test_shared_tag_does_not_double_count_or_fabricate_quotes(self):
        body='“这件事我再想一想，”顾桥说，“先别急着下结论。”\n'*3
        result=craft.analyze(body,guide=self.guide)
        self.assertEqual(result["dialogue"]["parts"],6)
        self.assertEqual(result["dialogue"]["explicit"],3)
        self.assertEqual(result["speakers"][0]["count"],3)
        self.assertEqual(result["speakers"][0]["state"],"建议回看")
        row=next(h for h in result["findings"] if h["code"]=="speaker-顾桥")
        self.assertIn(row["quote"],body.splitlines()[row["line"]-1])
        self.assertEqual(len(list(craft.attributed('顾桥说：“甲。”顾桥说：“乙。”',["顾桥"]))),2)

    def test_no_inferred_speech_in_training(self):
        example="顾桥把伞挂起来。“避雨？”他问。\n“有事。”\n沈遥拿起伞。“走吧。”"
        r=craft.analyze(example,guide=self.guide)
        self.assertEqual(r["dialogue"]["possible"],2)
        self.assertEqual(r["dialogue"]["unknown"],1)
        self.assertTrue(all(s["state"]=="未识别到明确发言" for s in r["speakers"]))
        profiles=craft.learn(craft.cast_lines(behavior_check.CAST,["dialogue"]),[example]*6,False)
        self.assertTrue(all(s["count"]==0 for s in profiles))

    def test_short_and_comparable_and_old_profiles_distinguished(self):
        short=craft.analyze(BODY,guide=self.guide)
        self.assertTrue(all(s["state"]=="样本不足" for s in short["speakers"]))
        good=craft.analyze(craft_check.SAMPLE,guide=self.guide)
        self.assertTrue(all("未见明显偏移" in s["state"] for s in good["speakers"]))
        legacy=dict(self.guide)
        del legacy["castUnit"]
        self.assertNotIn("引语长度中位数",str(voice.model_style(legacy)["人物口吻与动作"]))
        self.assertTrue(all("旧口径" in s["state"] for s in craft.analyze(BODY,guide=legacy)["speakers"]))

    def test_indirect_restraint_and_senses_remain_advisory(self):
        goal="不要打开纸袋。"
        body="雨声近了。纸袋搁在两人中间，谁也没碰。顾桥没动。"
        r=craft.analyze(body,goal)
        self.assertEqual(r["findings"][0]["code"],"echo")
        self.assertEqual(r["scene"]["type"],"听觉")
        self.assertEqual(r["cues"][0]["word"],"没动")
        for case in ("纸袋折好。谁也没碰茶壶。","谁也没碰。","纸袋折好。“谁也没碰。”"):
            self.assertFalse(craft.analyze(case,goal)["findings"])
        self.assertFalse(craft.analyze(body,goal+"保留原话。")["findings"])


class Semantic(unittest.TestCase):
    def read(self,content,body=BODY,model=True):
        with Ledger() as db:
            report=editor.prepare(db,dict(title="试读",body=body))
            _,issues=editor.validate(report,json.dumps(content),model=model,literary=True)
            return report["readings"],issues

    def test_advice_is_grounded_and_optional(self):
        praise=dict(ROW,beforeLine=None,before="",fix="")
        rows,issues=self.read(review(choice=praise))
        self.assertEqual([r["state"] for r in rows],["located","located"]+["insufficient"]*3)
        self.assertEqual(len(issues),1)
        self.assertEqual((issues[0]["kind"],issues[0]["origin"],issues[0]["refs"]),("suggestion","semantic",[]))
        self.assertEqual(issues[0]["before"],"几点打烊")
        self.assertEqual(issues[0]["other"],1)

    def test_invalid_anchors_are_isolated(self):
        for change in (dict(quote="不存在"),dict(before="别的行"),dict(line=True),dict(beforeLine=None,before=""),
                       dict(quote="。"),dict(line=2),dict(reason=""),dict(fix="长"*301),
                       dict(kind="conflict"),dict(beforeLine=3,before="船六")):
            raw=review(exchange=dict(ROW,**change),choice=dict(ROW))
            rows,issues=self.read(raw)
            self.assertEqual(rows[1]["state"],"excluded")
            self.assertNotIn("reason",rows[1])
            self.assertEqual([s["title"] for s in issues],["人物选择"])
            with self.assertRaises(ValueError):
                self.read(raw,model=False)

    def test_in_line_order(self):
        raw=review(exchange=dict(ROW,line=1))
        self.assertEqual(self.read(raw,"几点打烊？船六点开。")[0][1]["state"],"located")
        self.assertEqual(self.read(raw,"船六点开。几点打烊？")[0][1]["state"],"excluded")

    def test_missing_is_distinct_from_insufficient(self):
        result=review()
        del result["readings"]
        rows,issues=self.read(result)
        self.assertTrue(all(r["state"]=="missing" for r in rows))
        self.assertFalse(issues)
        with self.assertRaises(ValueError):
            self.read(result,model=False)

    def test_opt_in_one_call_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.assistant.complete",return_value=json.dumps(review())) as model:
            path=Path(tmp)/"book.db"
            seed(path)
            app=Studio(path)
            def call(route,**kw):
                return app.request(dict(route=route,version=app.request(dict(route="state"))["version"],**kw))
            call("write-config",model="fixture",port=1234)
            p=call("editor-preview",title="独立稿",body=BODY)
            model.assert_not_called()
            self.assertNotIn("readings",p["messages"][0]["content"])
            with self.assertRaises(ValueError):
                call("editor-save",ticket=p["ticket"],mode="local",literary=True)
            saved=call("editor-save",ticket=p["ticket"],mode="model",literary=True)
            self.assertEqual(model.call_count,1)
            received=model.call_args.args[0]
            self.assertEqual(received[0]["content"],p["messages"][0]["content"]+p["literaryRule"])
            self.assertEqual(received[1],p["messages"][1])
            self.assertEqual(saved["readings"],call("editor-get",id=saved["id"])["readings"])
            self.assertTrue(all(r["decision"]=="open" for r in saved["issues"]))
            with self.assertRaises(ValueError):
                call("editor-save",ticket=p["ticket"],mode="model",literary=True)
            self.assertEqual(model.call_count,1)

    def test_manual_invalid_rows_can_be_corrected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"demo.db"
            seed(path)
            app=Studio(path)
            version=app.request(dict(route="state"))["version"]
            p=app.request(dict(route="editor-preview",version=version,body=BODY,title="稿件"))
            payload=dict(route="editor-save",version=version,ticket=p["ticket"],mode="manual",literary=True)
            with self.assertRaises(ValueError):
                app.request(dict(payload,answer=json.dumps(review(exchange=dict(ROW,line=2)))))
            r=app.request(dict(payload,answer=json.dumps(review())))
            self.assertEqual(r["readings"][1]["state"],"located")


class Scenes(unittest.TestCase):
    def test_offline_no_config_or_model(self):
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.assistant.complete") as model, \
                patch("novel_agent.provider.validate_key") as key:
            path=api_check.run_test("","","","behavior",Path(tmp),None)
            result=json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(result["passed"],result["checks"])
            self.assertEqual(result["usage"]["responses"],0)
            self.assertEqual(len(result["scenes"]),3)
            self.assertTrue(all("readings" not in s for s in result["scenes"]))
            model.assert_not_called()
            key.assert_not_called()

    def test_api_six_calls_isolated_and_metered(self):
        def generate(messages,model,endpoint):
            usage.observe({"usage":{"prompt_tokens":50,"completion_tokens":20}},model,endpoint)
            if "readings" in messages[0]["content"]:
                return json.dumps(review())
            goal=json.loads(messages[1]["content"])["goal"]
            return BODY+("\n顾桥看表。" if "雨伞" in goal else "\n警报响起。" if "警报" in goal else "")
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.provider.chat",side_effect=generate) as model:
            path=api_check.run_test("https://example.invalid/v1","test-placeholder","fixture",
                "scenes",Path(tmp),None,["2","3"])
            raw=path.read_text(encoding="utf-8")
        self.assertNotIn("test-placeholder",raw)
        r=json.loads(raw)
        self.assertTrue(r["passed"],r["checks"])
        self.assertEqual((model.call_count,r["usage"]["total"]),(6,420))
        self.assertEqual(len(r["comparison"]["byScene"]),3)
        self.assertEqual([n["count"] for n in r["comparison"]["acrossScenes"]],[3,3])
        prompts=[m.args[0] for m in model.call_args_list]
        for i,chat in enumerate(prompts):
            self.assertEqual("readings" in chat[0]["content"],i%2==1)
            if not i%2:
                self.assertNotIn("船六点开",str(chat))
            self.assertNotIn("豆浆还热",str(chat))
        self.assertNotIn("堤岸决口",str(prompts[:4]))

    def test_bad_reading_fails_coverage_and_keeps_other_scenes(self):
        bad=review(exchange=dict(ROW,line=1))
        with patch("novel_agent.assistant.complete",side_effect=[BODY,json.dumps(bad)]+[BODY,json.dumps(review())]*2):
            r=behavior_check.run("fixture")
        self.assertFalse(r["passed"])
        self.assertFalse(r["checks"]["routine_exchange"])
        self.assertTrue(r["checks"]["danger_exchange"])

    def test_repeated_scene_is_not_a_pass(self):
        draft=BODY+"\n“你何必问这么多？”"
        with patch("novel_agent.assistant.complete",side_effect=[draft,json.dumps(review())]*3):
            r=behavior_check.run("fixture")
        self.assertFalse(r["passed"])
        self.assertFalse(r["checks"]["distinct_scenes"])
        self.assertEqual(r["comparison"]["sharedDialogue"][0]["scenes"],["日常","试探","险情"])

    def test_transport_failure_keeps_partial_result_and_stops(self):
        with patch("novel_agent.assistant.complete",side_effect=[BODY,ValueError("中断")]) as model:
            result=behavior_check.run("fixture")
        self.assertFalse(result["passed"])
        self.assertEqual(result["scenes"][0]["draft"],BODY)
        self.assertEqual(model.call_count,2)
        with self.assertRaises(ValueError):
            behavior_check.run(endpoint="https://example.invalid/v1")
