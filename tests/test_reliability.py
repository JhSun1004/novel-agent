"""Regression checks for generation boundaries, metering and the long-book probe."""
import json
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import api_check, creator, provider, stress, usage, validation
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio


def planning(stage="plan",text="去河边找船",refs=None,ideas=None,**extra):
    return json.dumps(dict(stage=stage,text=text,refs=refs or [],proposals=ideas or [],**extra),
                      ensure_ascii=False)


class Stages(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"test.db"
        validation.initialize(self.path,curated=True)
        self.app=Studio(self.path)
        self.version=self.app.request(dict(route="state"))["version"]
        self.call("write-config",model="test",port=1234)
        stub=patch("novel_agent.assistant.call_local")
        self.model=stub.start()
        self.addCleanup(stub.stop)

    def call(self,route,**kw):
        return self.app.request(dict(route=route,version=self.version,**kw))

    def start(self,goal="写后续，方案和细纲各不超过200字"):
        preview=self.call("agent-preview",goal=goal,view="author",at="dusk",repair=True)
        return self.call("agent-start",ticket=preview["ticket"],mode="auto")

    def step(self,state):
        return self.call("agent-step",ticket=state["ticket"])

    def test_strict_stage_does_not_commit_or_retry(self):
        for malformed in ("文本",planning("outline"),planning(text="前情\n**候选正文**：夹带正文"),
                          planning(other="多余阶段"), planning(refs=["R900"]),
                          planning(text="引用R2隐瞒依据"),planning(ideas=["去河边"]),
                          planning(text="字"*201),planning(ideas=["待定"]*13)):
            with self.subTest(value=malformed):
                state=self.start()
                before=self.model.call_count
                self.model.return_value=malformed
                with self.assertRaises(ValueError):
                    self.step(state)
                self.assertEqual(self.model.call_count,before+1)
                self.assertFalse(self.call("agent-get",id=state["job"]["id"])["steps"])

    def test_isolate_assumptions_and_verify_review_evidence(self):
        idea="船长曾经背叛全体船员"
        self.model.side_effect=[planning(text="寻找渡口（R1）",refs=["R1"],ideas=[idea]),
                                planning("outline","从窗外看去。"),"港口空荡荡的。",
                                json.dumps(dict(summary="核对",issues=[]))]
        result=self.start()
        for _ in range(4):
            result=self.step(result)
        job=result["job"]
        self.assertEqual(job["steps"][0]["proposals"],[idea])
        self.assertEqual(job["steps"][-1]["checked"],["plan","outline","draft"])
        self.assertEqual(job["stageLimits"],dict(plan=200,outline=200))
        self.assertIsNone(result["ticket"])
        for sent in self.model.call_args_list:
            self.assertNotIn(idea,str(sent))
        audit=json.loads(self.model.call_args_list[-1].args[0][1]["content"])
        self.assertEqual(audit["candidateRefs"]["plan"],["R1"])
        self.assertEqual(audit["measurements"],job["lengths"])
        self.assertEqual(audit["candidate"]["plan"],"寻找渡口（R1）")
        with Ledger(self.path) as db:
            self.assertNotIn(idea,str(db.notes()))
            self.assertNotIn(idea,str(db.brief("dusk","author")))

    def test_repeat_proposal_rejected_and_branch_discards_metadata(self):
        idea="顾桥当年另有身份"
        self.model.side_effect=[planning(ideas=[idea]),planning("outline","这里写"+idea)]
        result=self.step(self.start())
        with self.assertRaisesRegex(ValueError,"待定"):
            self.step(result)
        orig=self.call("agent-get",id=result["job"]["id"])
        self.assertEqual(len(orig["steps"]),1)
        branch=self.call("agent-branch",id=orig["id"],count=1,index=0,answer="重写方案")
        self.assertNotIn(idea,str(branch))
        self.assertIn(idea,str(self.call("agent-get",id=orig["id"])))

    def test_previous_mixed_output_cannot_contaminate_next_step(self):
        job=self.start()["job"]
        job["steps"]=[dict(stage="plan",model="previous",output="**方案**：开门\n\n**细纲**：找钥匙")]
        with self.assertRaisesRegex(ValueError,"其他阶段"):
            creator.prompt(job)

    def test_turn_rejected_by_schema_is_still_metered(self):
        state=self.start()
        with patch("novel_agent.creator.assistant.complete") as complete:
            def malformed(*args,**kwargs):
                usage.observe({"usage":{"prompt_tokens":100,"completion_tokens":50,
                                        "prompt_cache_hit_tokens":30}},"test","127.0.0.1:1234")
                return "坏格式"
            complete.side_effect=malformed
            with self.assertRaises(ValueError):
                self.step(state)
        rows=self.call("write-usage")["rows"]
        self.assertEqual(rows[0]["responses"],1)
        prices=dict(service="127.0.0.1:1234",model="test",prices=["2","5","1"])
        data=self.call("write-prices",**prices)["rows"][0]
        self.assertEqual(Decimal(data["estimate"]),Decimal("0.00042"))
        self.assertEqual(self.call("write-usage")["rows"][0],data)
        self.assertEqual(self.version,self.app.request({"route":"state"})["version"])
        self.assertFalse(self.call("agent-get",id=state["job"]["id"])["steps"])

    def test_ending_requires_pair_and_a_real_stop(self):
        self.assertTrue(validation.ending("他转身。有人轻叩了两下。"))
        self.assertTrue(validation.ending("脚步停住。笃，笃。"))
        self.assertFalse(validation.ending("门被敲了一声。"))
        self.assertFalse(validation.ending("叩了两下。她出门了。"))
        self.assertFalse(validation.ending("叩了两下，他没有理会。"))


class MeterTests(unittest.TestCase):
    def test_cache_is_not_charged_twice_and_scopes_are_nested(self):
        with usage.capture() as all_rows:
            with usage.capture() as rows:
                usage.observe({"usage":{"prompt_tokens":1000,"completion_tokens":200,
                               "prompt_tokens_details":{"cached_tokens":500}}},"test","local")
            usage.observe({"usage":{"input_tokens":400,"output_tokens":25,
                            "input_tokens_details":{"cached_tokens":100}}},"test","local")
        self.assertEqual(len(rows),1)
        self.assertEqual(len(all_rows),2)
        result=usage.summary(all_rows,["1.2","5","0.2"])
        self.assertEqual(result["total"],1625)
        self.assertEqual(result["cached"],600)
        self.assertEqual(Decimal(result["estimate"]),Decimal("0.002205"))

    def test_absent_partial_or_malformed_usage_is_not_free(self):
        with usage.capture() as rows:
            usage.observe({"usage":{"total_tokens":987}},"m","s")
            usage.observe({"usage":{"prompt_tokens":True,"completion_tokens":-1}},"m","s")
            usage.observe({},"m","s")
        r=usage.summary(rows,["1","2"])
        self.assertEqual((r["total"],r["missing"],r["unknownTotal"]),(987,3,2))
        self.assertIsNone(r["estimate"])
        self.assertIsNone(usage.summary([],["1","2"])["estimate"])
        with usage.capture() as data:
            usage.observe({"usage":{"prompt_tokens":100,"completion_tokens":2}},"m","s")
        self.assertIsNone(usage.summary(data,["1","2","0.5"])["estimate"])
        self.assertIsNotNone(usage.summary(data,["1","2"])["estimate"])

    def test_unusable_prices(self):
        for rates in (["NaN",1],[-1,1],["bogus",1],["",2],["0","Inf"],["1"],{},[1,2,3,4]):
            with self.assertRaises(ValueError):
                usage.rates(rates)

    def test_truncated_remote_generation_still_counted(self):
        with usage.capture() as rows,patch.object(provider,"request",return_value={
                "choices":[dict(finish_reason="length")],"usage":{"input_tokens":10,"output_tokens":20}}):
            with self.assertRaisesRegex(ValueError,"截断"):
                provider.chat([],"model","https://example.invalid/v1")
        self.assertEqual(usage.summary(rows)["total"],30)


class LongBook(unittest.TestCase):
    def test_recall_revision_and_no_network(self):
        with patch.object(provider,"chat") as chat,patch("novel_agent.assistant.call_local") as local:
            report=validation.long_book(45)
        self.assertTrue(report["passed"],report["checks"])
        self.assertEqual(report["usage"]["responses"],0)
        self.assertEqual(report["selected"],32)
        self.assertTrue(report["checks"]["memory_on_hold"])
        chat.assert_not_called()
        local.assert_not_called()

    def test_two_bounded_model_requests(self):
        def answer(messages,model,port):
            self.assertNotIn(stress.HIDDEN,str(messages))
            body=json.loads(messages[1]["content"])
            if "lines" not in body:
                self.assertNotIn("底片",str(body))
                return "我以为明天才开幕。"
            ref=next(e["ref"] for e in body["evidence"] if e["text"]==stress.KEY)
            return json.dumps(dict(assessment={k:"观察" for k in ("motive","knowledge","logic","pace","thread")},
                issues=[dict(kind="conflict",area="logic",title="收到钥匙",quote="从来没有",line=1,refs=[ref],
                             reason="早前收到过钥匙",fix="去掉否定")]))
        with patch("novel_agent.assistant.call_local",side_effect=answer) as local:
            result=validation.long_book(40,model="fixture")
        self.assertTrue(result["passed"],result)
        self.assertEqual(local.call_count,2)

    def test_requires_explicit_model_for_api_and_safe_volume(self):
        for count in (39,3001,1.5,True):
            with self.assertRaises(ValueError):
                stress.run(count)
        with self.assertRaises(ValueError):
            stress.run(100,endpoint="https://example.invalid/v1")
