import json
import tempfile
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import patch

from novel_agent import adjudication as judge, api_check, creator, editor, longform, revision
from novel_agent import revision_check, semantic
from novel_agent.ledger import Ledger
from novel_agent.longform_samples import CHAPTERS
from test_writing import FakeModel


def answer(payload):
    """A deterministic HTTP fixture. Exercise all twelve steps, including a local repair each time."""
    stage=payload["stage"]
    if stage=="draft":
        return CHAPTERS[len(payload.get("priorPassages",[]))].replace("邵晴","邵清",1)
    if stage=="revise":
        row=payload["targets"][0]
        return json.dumps(dict(edits=[dict(id=row["id"],line=row["line"],before="邵清",after="邵晴")]))
    rows=[]
    for r in payload["preflight"]["rules"]+payload["followUp"]:
        wrong=r["id"]=="C1" and stage=="audit"
        phrase="邵清" if wrong else "纪衡" if r["id"]=="C2" else "邵晴"
        if r["id"]=="G2":
            phrase=("碰在了桌沿上","东岔转运。过去那边有个临时码头","我碰倒了茶缸")[len(payload.get("priorPassages",[]))]
        line=next(l["line"] for l in payload["lines"] if phrase in l["text"])
        rows.append(dict(id=r["id"],state="issue" if wrong else "ok",line=line,quote=phrase,
                         reason="核对称呼。",fix="改为邵晴" if wrong else ""))
    return json.dumps(dict(checks=rows,issues=[],summary="已对照。",readings=dict.fromkeys(semantic.TOPICS)))


class Fixture(FakeModel):
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        payload=json.loads(data["messages"][1]["content"])
        self.server.seen.append(payload)
        self.respond({"choices":[{"message":{"content":answer(payload)}}],
                      "usage":{"prompt_tokens":100,"completion_tokens":20}})


class Adjudication(unittest.TestCase):
    def test_measurements_and_user_scope(self):
        self.assertEqual(judge.measure("　甲！\n 丙。", [4,4])["lengthState"],"ok")
        self.assertEqual(judge.measure("甲", [2,3])["lengthState"],"short")
        self.assertEqual(judge.measure("甲甲甲甲", [2,3])["lengthState"],"long")
        self.assertEqual(judge.measure("甲甲",None,{"甲":"丙"})["forbidden"][0]["count"],2)
        with Ledger() as db:
            report=editor.prepare(db,dict(title="试读",body="一二三。",goal="正文 4 至 8 字"))
            msg=json.loads(editor.messages(report)[1]["content"])
            self.assertEqual(msg["objective"]["characters"],4)
            self.assertEqual(editor.display(db,report,preview=True)["ruling"]["objective"],msg["objective"])

    def test_reviewer_uncertainty_and_false_citations_are_separate(self):
        with Ledger() as db:
            job=creator.prepare(db,dict(initial=revision_check.SAMPLE,view="author",loop=True,
                                        goal=revision_check.GOAL,castRules=revision_check.CAST))
        for stage in ("audit","revise","recheck"):
            payload=json.loads(creator.prompt(job)[1]["content"])
            reply=json.loads(revision_check.fixture(job,stage))
            if stage=="audit":
                reply["issues"]=[dict(quote="林木",reason="称呼",fix="错误授权",kind="conflict",evidence=["G1","C1"])]
                self.assertEqual(payload["allowedRefs"],[])
            if stage=="revise":
                self.assertNotIn("错误授权",str(payload))
            if stage=="recheck":
                self.assertEqual(payload["objective"]["lengthState"],"ok")
                reply["checks"][0].update(state="uncertain",reason="未统计长度。",line=None,quote="")
            job["steps"].append(dict(stage=stage,**creator.make_step(job,stage,json.dumps(reply))))
        r=creator.status(job)["loopReport"]
        self.assertTrue(r["quality"]["checked"])
        self.assertFalse(r["quality"]["formatValid"])
        self.assertTrue(r["quality"]["uncertain"])
        self.assertEqual(r["newFlags"],[])
        self.assertIn("待核",r["verdict"])
        self.assertEqual(r["initialRuling"]["items"][0]["group"],"objective")

    def test_cautious_downgrade_never_grants_edits(self):
        for body,quote in (("她说：“早就开门了。”","开门"),("他以为已经开门。","已经开门"),
                           ("听说开门了。","开门"),("开门。开门。","开门")):
            item=dict(kind="conflict",quote=quote,reason="不符")
            judge.screen_conflicts(body,[item])
            self.assertEqual(item["kind"],"question")
            self.assertEqual(item["reportedKind"],"conflict")
        item=dict(kind="conflict",quote="大门已开",reason="不符")
        judge.screen_conflicts("她说：“嘘。”大门已开。",[item])
        self.assertEqual(item["kind"],"conflict")

    def test_preference_never_counts_as_regression(self):
        first=judge.classify("新雪。",{})
        last=judge.classify("细雪。",dict(issues=[dict(kind="suggestion",title="节奏",quote="细雪")]))
        q=judge.compare(["新雪。"],["细雪。"],first,last,True,[],True)
        self.assertTrue(q["checked"])
        self.assertFalse(q["risks"])
        self.assertEqual(last["items"][0]["group"],"suggestion")

    def test_structural_damage_new_name_and_length(self):
        old="“手慢些。”\n她推门。"
        new="“林木\n"
        a,b=(judge.classify(s,{},[6,10],{"林木":"林牧"}) for s in (old,new))
        q=judge.compare(old.split("\n"),new.split("\n"),a,b,True,[],True)
        self.assertFalse(q["checked"])
        self.assertEqual(len(q["regressions"]),2)
        self.assertTrue(any("引号" in v for v in q["structural"]))
        self.assertTrue(any("整行" in v for v in q["structural"]))

    def test_changed_reason_without_new_problem(self):
        def ruling(reason):
            return judge.classify("纸条。",dict(checks=[dict(id="C1",title="人物",reason=reason,state="issue")]))
        q=judge.compare(["纸条。"],["纸条。"],ruling("不应知情"),ruling("过早知道"),True,[],True)
        self.assertFalse(q["newFlags"])
        self.assertIn("未解决",q["assessment"])


class Probes(unittest.TestCase):
    def test_offline_no_user_credentials_or_api(self):
        with tempfile.TemporaryDirectory() as tmp,patch("novel_agent.assistant.complete") as generate:
            for case in ("blind_local","chapters_local"):
                file=api_check.run_test(None,None,None,case,Path(tmp),lambda *args:None)
                result=json.loads(file.read_text(encoding="utf-8"))
                self.assertTrue(result["passed"],result["checks"])
                self.assertEqual(result["usage"]["responses"],0)
                self.assertEqual(result["callsAttempted"],0)
            generate.assert_not_called()

    def test_blind_input_has_no_answers_or_author_hints(self):
        with Ledger() as db:
            job=longform.blind_job(db)
            msg=json.loads(creator.prompt(job)[1]["content"])
            self.assertEqual(msg["goal"],longform.BLIND_GOAL)
            self.assertEqual(msg["preflight"]["avoid"],{})
            self.assertEqual([r["id"] for r in msg["preflight"]["rules"]],["G1"])
            self.assertEqual(msg["followUp"],[])
            self.assertNotIn("targets",msg)
            self.assertNotIn("answerKey",msg)
            self.assertEqual({e["text"] for e in msg["evidence"]},set(longform.BLIND_FACTS))
            self.assertEqual("\n".join(l["text"] for l in msg["lines"]),longform.BLIND_BODY)

    def test_false_positive_decoy_is_not_revised(self):
        with Ledger() as db:
            job=longform.blind_job(db)
            audit=json.loads(longform.offline_reply(job,"audit",None))
            row=dict(audit["issues"][0],quote="我猜是海鸥",fix="把猜测改成事实")
            audit["issues"].append(row)
            job["steps"].append(dict(stage="audit",**creator.make_step(job,"audit",json.dumps(audit))))
            self.assertEqual(len(revision.targets(job)),2)
            self.assertNotIn("把猜测改成事实",str(creator.prompt(job)))
            for stage in ("revise","recheck"):
                raw=longform.offline_reply(job,stage,None)
                job["steps"].append(dict(stage=stage,**creator.make_step(job,stage,raw)))
            row=dict(candidate=job["steps"][2]["output"],comparison=creator.status(job)["loopReport"])
            scores=longform.blind_score(job,row)
            self.assertFalse(scores["no_false_conflict"])
            self.assertTrue(scores["decoy_preserved"])

    def test_wrong_reference_does_not_count_for_blind_score(self):
        with Ledger() as db:
            job=longform.blind_job(db)
            row={}
            longform.process(job,row,None,1234,None,None,None)
            revision.targets(job)[0]["evidence"]=revision.targets(job)[1]["evidence"]
            self.assertFalse(longform.blind_score(job,row)["found_name"])
            row["candidate"]=longform.BLIND_BODY.replace("高至诚","高志诚")
            self.assertFalse(longform.blind_score(job,row)["knowledge_fixed"])

    def test_omitting_findings_stops_early_but_fails(self):
        with Ledger() as db:
            job=longform.blind_job(db)
            payload=json.loads(longform.offline_reply(job,"audit",None))
        payload["issues"]=[]
        with patch("novel_agent.assistant.complete",return_value=json.dumps(payload)) as gen:
            r=longform.run("fixture",case="blind")
            self.assertEqual(gen.call_count,1)
            self.assertFalse(r["passed"])
            self.assertFalse(r["checks"]["found_name"])

    def test_connected_blind_uses_three_calls(self):
        with Ledger() as db:
            job=longform.blind_job(db)
            replies=[]
            for stage in ("audit","revise","recheck"):
                raw=longform.offline_reply(job,stage,None)
                job["steps"].append(dict(stage=stage,**creator.make_step(job,stage,raw)))
                replies.append(raw)
        with patch("novel_agent.assistant.complete",side_effect=replies) as gen:
            report=longform.run("fixture",endpoint="https://example.invalid/v1",case="blind")
            self.assertTrue(report["passed"])
            self.assertEqual(gen.call_count,3)
            self.assertNotIn("answerKey",str(gen.call_args_list))
            self.assertEqual(report["callsAttempted"],report["callLimit"])

    def test_three_chapters_checkpoint_and_earlier_motifs(self):
        result=longform.run()
        self.assertTrue(result["passed"],result["checks"])
        chapters=result["chapters"]
        self.assertEqual([c["after"] for c in chapters],["邵晴持有","纪衡持有","存放于铁柜"])
        for i,row in enumerate(chapters):
            self.assertEqual(len(row["priorPassages"]),i)
            self.assertIn(row["threadReview"]["quote"],row["candidate"])
            for old in row["priorPassages"]:
                self.assertEqual(old["quote"],CHAPTERS[old["chapter"]-1].splitlines()[old["line"]-1])
            if i:
                self.assertTrue(any(e["layer"]=="excerpt" and e["text"]==CHAPTERS[i-1] for e in row["evidence"]))

    def test_no_promotion_on_missing_transfer_or_foreshadowing(self):
        for bad in (CHAPTERS[0].replace("邵晴从抽屉里取出铜钥匙。",""),
                    CHAPTERS[0].replace("试音带","胶带"),CHAPTERS[0].replace("取出铜钥匙","取出铜钥匙。邵晴把铜钥匙交给纪衡")):
            with patch("novel_agent.longform_samples.CHAPTERS",(bad,*CHAPTERS[1:])):
                result=longform.run()
                self.assertFalse(result["passed"])
                self.assertEqual(len(result["chapters"]),1)
                self.assertNotIn("after",result["chapters"][0])

    def test_failed_transport_retains_only_completed_steps(self):
        with patch("novel_agent.assistant.complete",side_effect=[CHAPTERS[0],ValueError("中断")]) as gen:
            result=longform.run("fixture")
        self.assertFalse(result["passed"])
        self.assertEqual(result["error"],"中断")
        self.assertEqual(result["chapters"][0]["original"],CHAPTERS[0])
        self.assertEqual(result["chapters"][0]["failedStage"],"audit")
        self.assertEqual(gen.call_count,2)
        with self.assertRaises(ValueError):
            longform.run(endpoint="https://example.invalid/v1")

    def test_thread_without_grounded_review_blocks_handoff(self):
        def respond(chat,*args,**kw):
            payload=json.loads(chat[-1]["content"])
            if payload["stage"]=="draft":
                return CHAPTERS[0]
            payload["stage"]="recheck"
            report=json.loads(answer(payload))
            next(c for c in report["checks"] if c["id"]=="G2")["quote"]="编造的伏笔引文"
            return json.dumps(report)
        with patch("novel_agent.assistant.complete",side_effect=respond):
            r=longform.run("fixture")
        self.assertFalse(r["passed"])
        self.assertFalse(r["checks"]["chapter_1_thread_reading"])
        self.assertEqual(r["callsAttempted"],2)
        self.assertEqual(r["chapters"][0]["threadReview"]["state"],"unverified")

    def test_twelve_real_http_exchanges_with_local_fixture(self):
        with HTTPServer(("127.0.0.1",0),Fixture) as server:
            server.seen=[]
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                result=longform.run("fixture",server.server_port)
                self.assertTrue(result["passed"],result.get("error",result["checks"]))
                self.assertEqual(result["usage"]["responses"],12)
                self.assertEqual(len(server.seen),result["callLimit"])
                self.assertEqual(result["callsAttempted"],12)
                self.assertNotIn("走纸钟",str(server.seen[0]))
                for i in range(3):
                    sent=server.seen[i*4]
                    self.assertEqual(len(sent.get("priorPassages",[])),i)
                    self.assertNotIn("邵清",str(sent))
                    self.assertNotIn("answerKey",str(sent))
                    if i:
                        self.assertTrue(any(x["text"]==CHAPTERS[i-1] for x in sent["evidence"]))
            finally:
                server.shutdown()
                worker.join(3)
