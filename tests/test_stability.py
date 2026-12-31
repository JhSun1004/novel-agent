import json
import subprocess
import sys
import tempfile
import threading
import unittest
from copy import deepcopy
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

from novel_agent import adjudication, checkpoint, correction, creator, longform, revision, semantic
from novel_agent.ledger import Ledger
from test_longform import Fixture, answer


def respond(messages,*args,**kwargs):
    return answer(json.loads(messages[-1]["content"]))


def interrupted(after=3,**options):
    stages=[]
    def send(messages,*args,**kwargs):
        if len(stages)==after:
            raise ValueError("模拟断线")
        stages.append(json.loads(messages[-1]["content"])["stage"])
        return respond(messages)
    with patch("novel_agent.assistant.complete",side_effect=send):
        result=longform.run("fixture",**options)
    return json.loads(json.dumps(result))


class Corrections(unittest.TestCase):
    def test_compound_and_later_location(self):
        body=("邵晴拉开抽屉，从一只旧铁盒下面取出铜钥匙，握在左手里，没有转头。\n"
              "“先等等。”邵晴点了点头，把铜钥匙搁在操作台灯座旁，压住一页记录。\n"
              "邵晴看着灯座旁的铜钥匙，没有去拿。\n“灯座旁的铜钥匙呢？”\n"
              "次日，邵晴望向灯座旁的铜钥匙。")
        rule=correction.contract("暂不交接。铜钥匙的状态只改变一次，关键动作独立成句。")
        scan=correction.trace(body,rule)
        self.assertFalse(scan["valid"])
        first,last=scan["changes"]
        self.assertEqual((first["actor"],first["container"],last["value"]),("邵晴","抽屉","存放于操作台灯座旁"))
        check=dict(id="G1",state="issue",line=2,quote="把铜钥匙搁在操作台灯座旁",
                   reason="铜钥匙的状态改变两次。",fix="后文保留持有。")
        items=correction.corrections(dict(preflight=dict(objectRule=rule)),dict(checks=[check]),body)
        self.assertEqual([r["line"] for r in items],[1,2,3])
        self.assertNotIn("等等",items[1]["quote"])
        self.assertTrue(correction.trace("邵晴从抽屉里取出铜钥匙。她没有转头。",rule)["valid"])
        self.assertFalse(correction.trace("邵晴从抽屉里取出铜钥匙。邵晴搁下铜钥匙。",rule)["valid"])

    def test_no_invented_moves(self):
        rule=correction.contract("铜钥匙的状态只能改变一次。")
        body=("“别动。\n邵晴把铜钥匙交给纪衡。”\n假如她回来，邵晴从抽屉里取出铜钥匙。\n"
              "她想起从前，邵晴把铜钥匙锁进铁柜。\n邵晴没有把铜钥匙交给纪衡。\n"
              "邵晴从抽屉里取出铜钥匙了吗？")
        self.assertFalse(correction.trace(body,rule)["changes"])
        self.assertIsNone(correction.contract("她把铜钥匙放下。"))

    def test_goal_parts_require_matching_confirmed_scope(self):
        text="必须保留路标。不得写出地名。"
        lines={1:"她说出了地名。门口亮着灯。",2:"“名字是南港。”"}
        item=dict(requirement="不得写出地名",line=1,quote="说出了地名",fix="去掉泄露信息的动作")
        issue=dict(id="G1",state="issue",line=1,quote="她说出了地名",reason="第2行名字是南港",fix="隐去")
        raw=[item,dict(item,quote="门口亮着灯"),dict(item,quote="名字是南港",line=2),dict(item,requirement="必须删掉灯")]
        self.assertEqual(correction.split(raw,text,dict(checks=[issue]),lines,True),([item],3))
        self.assertEqual(correction.split([item],text,dict(checks=[dict(issue,state="ok")]),lines,True),([],1))
        with self.assertRaises(ValueError):
            correction.split(raw,text,dict(checks=[issue]),lines,False)

    def test_loop_builds_target_and_requires_g1_again(self):
        with Ledger() as db:
            job=creator.prepare(db,dict(view="author",goal="不得公开真名。",loop=True,initial="她公开了真名。\n灯灭了。"))
            part=dict(requirement="不得公开真名",line=1,quote="公开了真名",fix="换成代号")
            check=dict(id="G1",line=1,state="issue",quote="她公开了真名",reason="超出要求",fix="换成代号")
            data=dict(issues=[],summary="核对",readings=dict.fromkeys(semantic.TOPICS))
            checkpoint.append(job,"audit",json.dumps(dict(data,checks=[check],parts=[part])))
            self.assertEqual(revision.targets(job)[0]["kind"],"goal")
            with self.assertRaises(ValueError):
                revision.revise(job,json.dumps(dict(edits=[dict(id="T1",line=2,before="灯",after="门")])))
            checkpoint.append(job,"revise",json.dumps(dict(edits=[dict(id="T1",line=1,before=part["quote"],after="报了代号")])))
            ok=dict(check,id="T1",state="ok",quote="报了代号",fix="")
            checkpoint.append(job,"recheck",json.dumps(dict(data,checks=[ok,dict(ok,id="G1",state="uncertain")])))
            self.assertFalse(creator.status(job)["loopReport"]["outcomes"][0]["resolved"])


class Diagnostics(unittest.TestCase):
    def test_topic_shapes_and_duplicates(self):
        raw=dict(readings=[dict(key="人物选择",value=None),dict(key="scene",value=None),
                           dict(key="choice",value=None),dict(key="other",value="私有字段")])
        cleaned,diagnostic=semantic.unpack(raw,True)
        self.assertEqual(diagnostic["duplicates"],["choice"])
        self.assertEqual(diagnostic["ignored"],1)
        self.assertNotIn("私有字段",str(diagnostic))
        rows,_=semantic.validate(cleaned,{},model=True)
        self.assertEqual([r["state"] for r in rows],["excluded","missing","missing","insufficient","missing"])
        self.assertFalse(adjudication.classify("",dict(readings=rows))["coreValid"])
        self.assertEqual(semantic.unpack({},True)[1]["shape"],"absent")
        self.assertEqual(semantic.unpack(dict(readings=None),True)[1]["shape"],"null")

    def test_separate_missing_readings_from_broken_checks(self):
        def omit(messages,*args,**kwargs):
            payload=json.loads(messages[-1]["content"])
            if payload["stage"]!="recheck":
                return answer(payload)
            data=json.loads(answer(payload))
            del data["readings"]
            return json.dumps(data)
        with patch("novel_agent.assistant.complete",side_effect=omit):
            report=longform.run("fixture")
        self.assertTrue(report["passed"])
        self.assertFalse(report["readingComplete"])
        self.assertEqual(len(report["reviewWarnings"]),15)
        self.assertFalse(report["chapters"][0]["comparison"]["quality"]["formatValid"])

    def test_knowledge_order_and_scene_warning(self):
        with Ledger() as db:
            job=longform.blind_job(db)
            checkpoint.append(job,"audit",longform.offline_reply(job,"audit",None))
            row={"comparison":creator.status(job)["loopReport"]}
            for line,expected in (("照片显影后，报务员才第一次知道暗号是白鹭。",True),
                                  ("照片尚未显影，报务员已经知道暗号是白鹭。",False),
                                  ("照片显影后，报务员才知道暗号，但他早已知道了。",False)):
                row["candidate"]=longform.BLIND_BODY.replace("高至诚","高志诚").replace(longform.BLIND_BODY.splitlines()[4],line)
                self.assertEqual(longform.blind_score(job,row)["knowledge_fixed"],expected)
                self.assertEqual(row["sceneAdvanced"],"显影后" in line)

    def test_old_discovered_and_edited(self):
        a="十一点接到电话，零点前报过水位。她按下停止键。灯亮着。\n开关完好。"
        b=a.replace("灯亮着","灯灭了")
        def inspect(body,quotes):
            return adjudication.classify(body,dict(issues=[
                dict(kind="question",quote=q,reason="十一点和零点" if "点" in q else "请查看上下文") for q in quotes]))
        initial=inspect(a,["十一点接到电话"])
        after=inspect(b,["零点前报过水位","按下停止键","灯灭了"])
        comparison=adjudication.compare(a.splitlines(),b.splitlines(),initial,after,True,[],True)
        self.assertEqual([q["state"] for q in comparison["attribution"]],["持续存在","复核新发现","可能与改动有关"])
        self.assertEqual(len(comparison["risks"]),1)
        self.assertIn("灯灭了",comparison["risks"][0])
        self.assertFalse(adjudication.original_context(dict(line=2,quote="开关完好",reason="第1行"),
                                                      a.splitlines(),b.splitlines()))


class Recovery(unittest.TestCase):
    def test_cli_preview_and_loopback_resume(self):
        with tempfile.TemporaryDirectory() as folder, HTTPServer(("127.0.0.1",0),Fixture) as service:
            server=threading.Thread(target=service.serve_forever,daemon=True)
            service.seen=[]
            server.start()
            try:
                first=Path(folder)/"first.json"
                second=Path(folder)/"second.json"
                raw=json.dumps(interrupted(7))
                first.write_text(raw,encoding="utf-8")
                cmd=[sys.executable,"-B","-X","utf8","-m","novel_agent","longform","--resume",str(first)]
                dry=subprocess.run(cmd,capture_output=True,timeout=20,check=True)
                self.assertEqual(json.loads(dry.stdout)["callLimit"],5)
                self.assertEqual(service.seen,[])
                args=cmd+["--out",str(second),"--model","fixture","--port",str(service.server_port)]
                out=subprocess.run(args,capture_output=True,timeout=20)
                self.assertEqual(out.returncode,0,out.stderr)
                self.assertEqual(len(service.seen),5)
                self.assertEqual(service.seen[0]["stage"],"recheck")
                result=checkpoint.load(second)
                self.assertTrue(result["passed"])
                self.assertEqual(result["usage"]["responses"],5)
                self.assertEqual(first.read_text(encoding="utf-8"),raw)
                self.assertEqual(len(checkpoint.load(Path(folder)/"second-checkpoint.json")["chapters"]),3)
                retry=subprocess.run(args,capture_output=True,timeout=20)
                self.assertNotEqual(retry.returncode,0)
                self.assertEqual(len(service.seen),5)
            finally:
                service.shutdown()
                server.join(3)

    def test_prefix_budget_and_resume(self):
        for count,stage in ((1,"audit"),(2,"revise"),(3,"recheck"),(4,"draft"),(7,"recheck"),(11,"recheck")):
            with self.subTest(count=count):
                source=interrupted(count)
                plan=longform.preview(source)
                self.assertEqual((plan["next"],plan["callLimit"]),(stage,12-count))
                with patch("novel_agent.assistant.complete",side_effect=respond) as model:
                    report=longform.run("fixture",resume=source)
                self.assertTrue(report["passed"],report.get("error"))
                self.assertEqual((model.call_count,report["callsAttempted"]),(12-count,12-count))
                self.assertEqual(report["chapters"][-1]["after"],"存放于铁柜")

    def test_recreate_authority_and_never_trust_flags(self):
        raw=interrupted(2)
        row=raw["chapters"][0]
        row["steps"][3]["output"]["targets"]=[dict(id="T1",line=100,quote="伪造")]
        row.update(after="虚构",checks=dict(transition=True))
        self.assertNotEqual(longform.preview(raw)["targets"][0]["line"],100)
        for key in ("goal","title","evidence","priorPassages","candidate"):
            corrupt=deepcopy(raw)
            corrupt["chapters"][0][key]="伪造"
            with patch("novel_agent.assistant.complete") as model:
                self.assertFalse(longform.run("fixture",resume=corrupt)["passed"])
                model.assert_not_called()
        with self.assertRaises(ValueError):
            longform.preview(longform.run())
        with self.assertRaises(ValueError):
            longform.preview(interrupted(12))

    def test_cannot_skip_failed_chapter(self):
        raw=interrupted(5)
        raw["chapters"][0]["steps"][-1]["output"]["checks"][0].update(state="uncertain")
        with self.assertRaises(ValueError):
            longform.preview(raw)
        raw=interrupted(3)
        raw["chapters"][0]["steps"][-1]["edits"][0]["line"]=999
        with self.assertRaises(ValueError):
            longform.preview(raw)

    def test_legacy_failed_goal_reopens_on_candidate(self):
        # Recreate a 1.7 report with a completed name fix and an unresolved object constraint.
        def older(messages,*args,**kwargs):
            p=json.loads(messages[-1]["content"])
            if p["stage"]=="draft":
                return answer(p).replace("邵晴从抽屉里取出铜钥匙。","邵晴拉开抽屉，从抽屉里取出铜钥匙，没有回头。")
            if p["stage"]=="revise":
                return answer(p)
            data=json.loads(answer(p))
            row=next(x for x in p["lines"] if "取出铜钥匙" in x["text"])
            data["checks"][0].update(state="issue",line=row["line"],quote="取出铜钥匙",reason="铜钥匙未独立成句",fix="拆句")
            return json.dumps(data)
        with patch("novel_agent.assistant.complete",side_effect=older),patch.object(correction,"contract",return_value=None):
            source=longform.run("fixture")
        source=json.loads(json.dumps(source))
        source["suite"]="chapters-1"
        row=source["chapters"][0]
        row["preflight"].pop("objectRule")
        self.assertNotEqual(row["candidate"],row["original"])
        plan=longform.preview(source)
        self.assertEqual((plan["next"],plan["callLimit"]),("revise",10))
        self.assertIn("铜钥匙",plan["targets"][0]["title"])
        self.assertEqual(plan["characters"],creator.measure(row["candidate"]))

    def test_unverified_audit_reaudits_without_rewriting_draft(self):
        source=interrupted(2)
        report=source["chapters"][0]["steps"][-1]["output"]
        report["checks"][0]["quote"]="不能定位的引文"
        plan=longform.preview(source)
        self.assertEqual(plan["next"],"audit")
        self.assertEqual(plan["callLimit"],11)
        self.assertGreater(plan["characters"],1000)

    def test_file_ownership_and_secret_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"run.json"
            side=Path(folder)/"run-checkpoint.json"
            report=interrupted(3,savepoint=checkpoint.writer(path))
            self.assertFalse(path.exists())
            self.assertEqual(longform.preview(checkpoint.load(side))["next"],"recheck")
            before=side.read_bytes()
            with self.assertRaises(ValueError):
                checkpoint.writer(path)
            self.assertEqual(before,side.read_bytes())
            with self.assertRaises(ValueError):
                checkpoint.writer(path.with_name("other.json"),"铜钥匙")(report)
            self.assertFalse(path.with_name("other-checkpoint.json").exists())
            side.write_text("{",encoding="utf-8")
            with self.assertRaises(ValueError):
                checkpoint.load(side)

    def test_interrupt_during_checkpoint(self):
        def fail(_):
            raise ValueError("磁盘不可写")
        result=interrupted(4,savepoint=fail)
        self.assertEqual(result["callsAttempted"],1)
        self.assertIn("不可写",result["error"])
        self.assertEqual(longform.preview(result)["next"],"audit")
