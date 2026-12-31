"""Independent, offline paired observations for citations, physical actions and recovery."""
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from novel_agent import api_check, creator, editor, longform, part_events, protection
from novel_agent import revision, revision_check, semantic
from novel_agent.studio import Studio, seed
from test_adjudication import compare, question
from test_revision import advance, clean, task
from test_stability import interrupted, respond


class Citations(unittest.TestCase):
    body="纸上写着，灯还亮着。\n他在等车。\n柜门敞着，灯还亮着。"
    excerpt=dict(ref="R3",layer="excerpt",text="路口停着一辆卡车。")

    def review(self,rows,model=True):
        job=dict(steps=[dict(output=self.body)],spec={},evidence=[self.excerpt])
        return creator.validate(job,"audit",json.dumps(dict(summary="核对",issues=rows)),model=model)

    def test_formatting_keeps_the_real_contiguous_span_and_no_edit(self):
        bad=dict(question('“纸上 写着,灯还亮着”',"试读",["R3"]),kind="conflict")
        row,=self.review([bad])["issues"]
        self.assertEqual((row["kind"],row["quote"],row["line"]),("question","纸上写着，灯还亮着",1))
        self.assertEqual(row["reportedKind"],"conflict")
        with self.assertRaises(ValueError):
            self.review([bad],model=False)
        q=self.review([dict(bad,evidence=[])])
        self.assertFalse(q["issues"])
        self.assertTrue(q["excluded"])

    def test_duplicate_support_and_unresolvable_candidates(self):
        item=question("灯 还亮着","第3行提到灯。")
        self.assertEqual(self.review([item])["issues"][0]["line"],3)
        self.assertEqual(self.review([dict(item,reason="“纸上写着，灯还亮着”是否重复？")])["issues"][0]["line"],1)
        report=self.review([dict(item,reason="两处相同。"),question("他在等车","谁？")])
        self.assertEqual(report["excluded"][0]["candidateLines"],[1,3])
        self.assertNotIn("灯 还亮着",str(report))

    def test_no_fuzzy_negation_numbers_or_joining_sentences(self):
        self.body="他没有带走七号钥匙。\n院里只剩两盏灯。"
        for text in ("他带走七号钥匙","他没有带走八号钥匙","钥匙院里只剩","钥匙。院里只剩","他没……七号钥匙"):
            with self.subTest(text=text),self.assertRaises(ValueError):
                self.review([question(text,"请核对")])

    def test_cross_chapter_requires_explicit_dual_evidence(self):
        item=dict(question("路口停着一辆卡车","本章第2行写“他在等车”，是否衔接？",["R3"]),kind="conflict")
        result=self.review([item])
        row,=result["issues"]
        self.assertEqual((row["line"],row["quote"],row["kind"]),(2,"他在等车","question"))
        self.assertEqual(row["citation"]["priorRefs"],["R3"])
        self.assertEqual(row["citation"]["priorQuote"],item["quote"])
        for reason in ("本章在等车。","第1行写“他在等车”","第2行“他在等车”，第3行“柜门敞着”"):
            report=self.review([dict(item,reason=reason),question("柜门敞着","核对")])
            self.assertEqual(report["excluded"][0]["priorRefs"],["R3"])
            self.assertEqual(report["excluded"][0]["quote"],"")
        with self.assertRaises(ValueError):
            self.review([dict(item,evidence=[])])

    def test_editor_and_readings_cannot_switch_a_specified_line(self):
        item=dict(area="logic",kind="question",title="灯",line=1,quote="纸上写着,灯还亮着",reason="灯光",fix="核对",refs=[])
        data=dict(assessment={k:"核对" for k in editor.AREAS},issues=[item,dict(item,line=3)])
        report=dict(body=self.body,evidence=[])
        _,items=editor.validate(report,json.dumps(data),model=True)
        self.assertEqual(items[0]["quote"],"纸上写着，灯还亮着")
        self.assertEqual(report["excluded"][0]["index"],2)
        entry=dict(line=1,quote=item["quote"],beforeLine=None,before="",reason="读感",fix="")
        rows,_=semantic.validate(dict(choice=entry,habit=dict(entry,line=3)),dict(enumerate(self.body.splitlines(),1)),model=True)
        self.assertEqual((rows[0]["state"],rows[2]["state"]),("located","excluded"))
        self.assertEqual(rows[0]["quote"],items[0]["quote"])

    def test_repair_cannot_create_an_edit_target(self):
        job=task(initial=self.body,goal="检查柜门动作。",castRules="")
        job["evidence"]=[self.excerpt]
        row=dict(question("柜门敞着,灯还亮着","前章疑点",["R3"]),kind="conflict")
        advance(job,clean(issues=[row]))
        self.assertFalse(revision.targets(job))


class Parts(unittest.TestCase):
    first="他走到档案柜前，拉开最下一格的铁门。"
    end="门在身后合上，档案柜的铁门闭着，最上层抽屉也关着。"
    why="第1行他拉开铁门，第3行却已闭，缺少关门动作。他的文件和登记簿去了哪里？"
    issue=question("档案柜的铁门闭着",why)

    def result(self,a,b="他在等车。",issue=None):
        body=lambda line:"\n".join((self.first,line,self.end))
        return compare(body(a),body(b),[],[issue or self.issue])

    def test_other_part_and_shared_vocabulary_remain_reviewable(self):
        for action in ("他推上抽屉，扣好搭扣。","登记簿已经合上。","他带走了文件。","他关上车门。","他合上书柜的柜门。"):
            result=self.result(action)
            item,=result["attribution"]
            self.assertEqual((item["state"],item["impactLines"]),("原稿已有疑点",[]),action)
            self.assertFalse(result["newFlags"])
            self.assertEqual(item["eventEvidence"]["part"],"柜门")
            self.assertTrue(item["eventEvidence"]["candidate"][1]["ambiguous"])
            self.assertIn("修订稿 · 柜门","\n".join(api_check.quality_lines(result)))

    def test_deletion_matters_even_with_short_quote_or_indirect_wording(self):
        for word in ("关门","掩上柜门","关上了铁门","把柜门带上","合上柜门","阖上了柜门","随手把它关上"):
            for quote in ("铁门闭着","档案柜的铁门闭着"):
                row=self.result("他"+word+"。",issue=dict(self.issue,quote=quote))
                self.assertFalse(row["checked"],word)
                self.assertEqual(row["attribution"][0]["impactLines"],[2],word)

    def test_negation_speech_actor_or_condition_change_is_not_incidental(self):
        for change in ("他没有关上柜门。","她关上柜门。","他准备关上柜门。","“他关上柜门。”","如果他关上柜门。"):
            self.assertFalse(self.result("他关上柜门。",change)["checked"],change)
        self.assertFalse(self.result("他关上柜门。","他打开柜门。")["checked"])

    def test_destination_and_slot(self):
        self.first="她拉开最上层抽屉。"
        issue=question("最上层抽屉也关着","第1行拉开抽屉，第3行却关着，中间未见推上抽屉。")
        for action in ("她合上柜门。","她推回最下层抽屉。"):
            self.assertTrue(self.result(action,issue=issue)["checked"])
        self.assertFalse(self.result("她推回最上层抽屉。",issue=issue)["checked"])

    def test_equivalent_verb_and_incidental_container(self):
        row=self.result("他关上柜门。","他掩上柜门。")
        self.assertTrue(row["checked"])
        evidence=row["attribution"][0]["eventEvidence"]
        self.assertFalse(evidence["priorGap"])
        self.assertEqual(evidence["candidate"][1]["action"],"关闭")
        self.assertFalse(list(part_events.scan("他从抽屉里抽出信封。",("抽屉","",""))))

    def test_lock_and_close_are_separate_events(self):
        self.first="他解锁柜门。"
        self.end="柜门锁着。"
        item=question("柜门锁着","第1行解锁，第3行却锁着，未见上锁。")
        still_open=self.result("他合上柜门。","他掩上柜门。",item)
        self.assertTrue(still_open["attribution"][0]["eventEvidence"]["priorGap"])
        self.assertFalse(self.result("他锁上柜门。",issue=item)["checked"])

    def test_detect_lost_bridge_without_any_model_issue(self):
        base=["她拉开柜门。","她把柜门关上。灯仍亮着。","柜门闭着。"]
        plan=dict(keep=[])
        for b in ("灯仍亮着。","她没有把柜门关上。灯仍亮着。"):
            changes=protection.inspect(base,[base[0],b,base[2]],plan,{})["findings"]
            self.assertTrue(any(x["line"]==2 and x["level"]=="block" for x in changes))
        equivalent=[base[0],base[1].replace("关上","掩上"),base[2]]
        self.assertFalse(list(part_events.lost_bridges(base,equivalent)))
        for unrelated in ("她把抽屉关上。","“她把柜门关上。”","她准备关上柜门。"):
            self.assertFalse(list(part_events.bridges([base[0],unrelated,base[2]])))

    def test_non_transition_questions_and_stale_quotes_fall_back(self):
        self.assertNotIn("eventEvidence",self.result("他转身。",issue=dict(self.issue,reason="颜色对吗？"))["attribution"][0])
        self.assertFalse(self.result("他转身。",issue=dict(self.issue,reason="第99行缺少关门动作。"))["checked"])


class Retry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source=interrupted(12)
        output=cls.source["chapters"][-1]["steps"][-1]["output"]
        output["excluded"]=[dict(index=1,located=False,line=None,refs=["R1","R900"],quote="",
                                 error="引文缺失，外部数据不能进入提示")]
        output["issues"]=[question("邵晴","称呼待核")]

    def test_offline_partial_not_promoted_and_retry_only_recheck(self):
        source=deepcopy(self.source)
        with patch("novel_agent.assistant.complete",side_effect=AssertionError("offline")):
            result=longform.rejudge(source)
            self.assertEqual(result["verified"],2)
            self.assertEqual(result["resume"],longform.preview(source))
            self.assertEqual(result["resume"]["callLimit"],1)
            self.assertFalse(result["pending"]["reviewComplete"])
            self.assertTrue(result["pending"]["attribution"])
            self.assertNotIn("外部数据",str(result))
            self.assertNotIn("R900",str(result))
        def reply(messages,*a,**kw):
            data=json.loads(messages[-1]["content"])
            self.assertEqual(data["stage"],"recheck")
            self.assertIn("citationReminder",data)
            self.assertNotIn("外部数据",str(messages))
            self.assertNotIn("称呼待核",str(messages))
            return respond(messages)
        with patch("novel_agent.assistant.complete",side_effect=reply) as api:
            retried=longform.run("fixture",resume=source)
        self.assertTrue(retried["passed"])
        self.assertEqual(api.call_count,1)
        self.assertEqual(retried["chapters"][-1]["candidate"],source["chapters"][-1]["candidate"])
        self.assertEqual(source,self.source)

    def test_never_skip_corrupt_draft_audit_or_patch(self):
        for index in (-4,-3,-2):
            source=deepcopy(self.source)
            step=source["chapters"][-1]["steps"][index]
            if index==-3:
                step["output"]["excluded"]=source["chapters"][-1]["steps"][-1]["output"]["excluded"]
            else:
                step["output"]+="伪造正文"
            with self.assertRaises(ValueError):
                longform.preview(source)

    def test_studio_retry_creates_separate_branch_and_preserves_patch(self):
        with tempfile.TemporaryDirectory() as tmp:
            db=Path(tmp)/"book.db"
            seed(db)
            app=Studio(db)
            version=app.request(dict(route="state"))["version"]
            def call(route,**kwargs):
                return app.request(dict(route="agent-"+route,version=version,**kwargs))
            app.request(dict(route="write-config",version=version,model="fixture",port=1234))
            proposal=call("preview",view="author",loop=True,initial=revision_check.SAMPLE,
                          goal=revision_check.GOAL,castRules=revision_check.CAST)
            stage=call("start",ticket=proposal["ticket"],mode="auto")
            def fixture(messages,*args,**kwargs):
                j=stage["job"]
                name=j["remaining"][0]
                raw=revision_check.fixture(j,name)
                if name=="recheck":
                    data=json.loads(raw)
                    data["issues"]=[question("未出现的病句","请确认"),question("林牧","称呼")]
                    return json.dumps(data)
                return raw
            with patch("novel_agent.assistant.complete",side_effect=fixture) as api:
                while stage.get("ticket"):
                    stage=call("step",ticket=stage["ticket"])
                before=stage["job"]
                self.assertEqual(before["retryCitations"],1)
                retry=call("preview",id=before["id"],count=4,retryCitations=True)
                self.assertEqual(api.call_count,3)
                self.assertEqual(retry["job"]["budget"],1)
                self.assertEqual(before["steps"][:-1],retry["job"]["steps"])
                self.assertNotIn("未出现的病句",str(retry))
                result=call("start",mode="manual",ticket=retry["ticket"],
                            answer=revision_check.fixture(retry["job"],"recheck"))["job"]
                self.assertEqual((result["parent"],result["remaining"]),(before["id"],[]))
                self.assertNotEqual(result["id"],before["id"])
                self.assertEqual(call("get",id=before["id"])["steps"],before["steps"])
                self.assertNotIn("retryCitations",result)
