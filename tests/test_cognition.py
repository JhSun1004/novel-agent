"""2.1 regression tests. Synthetic prose and a loopback chat fixture only."""
from copy import deepcopy
from http.server import HTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from novel_agent import checkpoint, cognition, continuity, correction, creator, event_review
from novel_agent import longform, narrative, revision, semantic, storage
from novel_agent.ledger import Ledger
from novel_agent.studio import chapter
from test_longform import answer
from test_writing import FakeModel

GOAL="信封的状态只改变一次，关键动作独立成句。上章持有人把信封锁进铁柜。"
RULE=correction.contract(GOAL)
DEPOSIT="林牧把信封从左手放进墙角的铁柜，合上柜门，锁舌咔哒落下。"
EARLY="林牧说：“这不是港口的钟。”\n沈岚判断那份账目是昨天的。\n沈岚怀疑那张车票已经失效。"


class Storage(unittest.TestCase):
    def test_continuous_sentence_and_source(self):
        event,=list(continuity.events(DEPOSIT))
        n,r=event
        self.assertEqual((n,r["actor"],r["name"],r["origin"]),(1,"林牧","信封","左手"))
        self.assertTrue(r["locked"])
        self.assertEqual(r["text"],DEPOSIT[:-1])
        self.assertEqual(r["value"],"存放于墙角的铁柜")
        self.assertTrue(correction.trace(DEPOSIT,RULE)["valid"])
        self.assertEqual(narrative.extract(DEPOSIT)[0]["lockProof"],r["lockProof"])

    def test_lock_and_deposit_are_distinct(self):
        for s in ("林牧用右手把信封锁入铁柜。","林牧将信封锁进墙角的铁柜。",
                  "林牧把信封从自己的右手放进铁柜，关上柜门，随后上了锁。",
                  "林牧把信封锁进铁柜。她说：“我没锁门。”"):
            self.assertTrue(correction.trace(s,RULE)["valid"],s)
        for s in ("林牧把信封放进铁柜。","林牧把信封放进铁柜，合上柜门。",
                  "林牧把信封锁进铁柜。锁舌没有落下。","林牧把信封锁进铁柜。林牧打开铁柜。",
                  "林牧把信封锁进铁柜，随即转身走了。","林牧把信封锁进保险柜。"):
            self.assertFalse(correction.trace(s,RULE)["valid"],s)
        regular=correction.contract("信封的状态只改变一次。只需把信封放进铁柜。")
        self.assertTrue(correction.trace("林牧把信封放进铁柜。",regular)["valid"])

    def test_no_merge_across_containers(self):
        for prefix in ("墙角的铁柜还开着，门口的铁柜上有水。","这里有两个铁柜。","另一个铁柜倒了。"):
            self.assertFalse(correction.trace(prefix+DEPOSIT,RULE)["valid"])
        self.assertFalse(storage.destination("","存放于左边的铁柜","右边的铁柜"))
        self.assertFalse(storage.destination("","存放于生锈的铁柜","铁柜"))

    def test_intent_is_not_a_transition(self):
        action="林牧把信封锁进铁柜"
        for s in ("“"+action+"。”",action+"了吗？","有人听说"+action,"如果"+action,
                  "林牧试图把信封锁进铁柜。","林牧想要把信封锁进铁柜。",
                  "林牧打算把信封锁进铁柜。","林牧没把信封锁进铁柜。"):
            self.assertEqual(correction.trace(s,RULE)["changes"],[],s)

    def test_lack_of_lock_is_actionable_but_ambiguity_is_not(self):
        job=dict(preflight=dict(objectRule=RULE))
        check=dict(checks=[])
        items=correction.corrections(job,check,"林牧把信封放进铁柜。")
        self.assertEqual(len(items),1)
        self.assertIn("上锁",items[0]["reason"])
        self.assertFalse(correction.corrections(job,check,"门口有两个铁柜。"+DEPOSIT))


class Awareness(unittest.TestCase):
    def test_named_speakers_and_unknowns(self):
        rows=cognition.extract(EARLY+'\n“我不确定。”\n“那不像鹿角。”沈岚说。')
        self.assertEqual([(r["speaker"],r["state"]) for r in rows],
                         [("林牧","否定"),("沈岚","判断"),("沈岚","推测"),("","推测"),("沈岚","否定")])
        for r in rows:
            raw=(EARLY+'\n“我不确定。”\n“那不像鹿角。”沈岚说。').splitlines()[r["line"]-1]
            self.assertTrue(raw[r["column"]-1:].startswith(r["quote"]))

    def test_action_phases_and_links(self):
        for s,value in (("要不要靠岸？","询问"),("可以靠岸","意向"),("尝试靠岸","尝试"),
                        ("没能靠岸","否定"),("已经靠岸","完成"),("原来猜错了","改判")):
            self.assertEqual(cognition.phase(s),value,s)
        body="渔船问要不要解缆，货轮说可以掉头。\n\n“他们已经解了缆，货轮也掉了头。”"
        links=cognition.action_links(body)
        self.assertEqual([(r["topic"],r["before"]["state"],r["after"]["line"]) for r in links],
                         [("解缆","询问",3),("掉头","意向",3)])
        self.assertFalse(cognition.action_links("能不能靠岸？\n次日，已经靠岸。"))
        self.assertFalse(cognition.action_links("林牧打算靠岸。\n林牧已经买了船票。"))

    def test_change_of_mind_and_time(self):
        report=cognition.review(dict(entries=cognition.extract(EARLY)),
                                "林牧说：“声音就是塔楼的电钟。”\n沈岚确认账目是去年留下的。")
        self.assertEqual([(r["before"]["line"],r["after"]["line"]) for r in report["changes"]],[(1,1),(2,2)])
        self.assertIn("时间",report["changes"][1]["reason"])
        other=cognition.review(dict(entries=cognition.extract(EARLY)),"沈岚说：“那就是港口的钟。”")
        self.assertFalse(other["changes"])

    def test_opt_in_preview_cutoff_and_revocation(self):
        dt={key:chapter(key,key,i,text,kind) for i,(key,kind,text) in enumerate((
            ("first","final",EARLY),("draft","draft","林牧怀疑这是草稿暗号。"),
            ("known","final","林牧走进港口。"),("later","final","林牧怀疑这是后文暗号。")),1)}
        with Ledger() as db:
            db.sync_documents("临时听证",dt,apply=True)
            base=dict(at="known",goal="核对港口钟声与账目。",view="author",recall=True)
            plain=creator.prepare(db,base)
            self.assertNotIn("cognitiveMemory",json.loads(creator.prompt(plain)[1]["content"]))
            opts=dict(base,cognition=True)
            for bad in (dict(view="reader"),dict(view="character:林牧"),dict(recall=False),
                        dict(focus="missing"),dict(cognition="yes"),dict(at=None)):
                with self.assertRaises(ValueError):
                    creator.prepare(db,dict(opts,**bad))
            job=creator.prepare(db,opts)
            payload=json.loads(creator.prompt(job)[1]["content"])
            self.assertIn("这不是港口的钟",str(payload["cognitiveMemory"]))
            self.assertNotIn("暗号",str(payload))
            self.assertEqual(job["evidence"],plain["evidence"])
            self.assertFalse(db.notes())
            self.assertFalse(creator.stale(db,job))
            dt["first"]=chapter("first","first",1,"林牧不再说话。")
            db.sync_documents("临时听证",dt,apply=True)
            self.assertTrue(creator.stale(db,job))
            self.assertNotIn("港口的钟",str(creator.prepare(db,opts)))
            self.assertNotIn("暗号",str(narrative.timeline(dt,"known")))

    def test_ranking_limit_and_long_distance(self):
        docs={str(i):chapter(str(i),str(i),i,"林牧或许忘了带伞。") for i in range(1,180)}
        docs["2"]=chapter("2","遥远",2,EARLY)
        goal="查清港口的钟。"
        history=cognition.recall(docs,"179",goal,narrative.recall(docs,"179",goal))
        self.assertTrue(any(row["doc"]=="2" and row["state"]=="否定" for row in history["entries"]))
        self.assertLessEqual(len(history["entries"]),8)
        self.assertLessEqual(len(json.dumps(history["entries"],ensure_ascii=False)),2800)


def claim(text=DEPOSIT,state="完成"):
    return dict(line=1,quote=text,actor="林牧",object="信封",action="放进",state=state)


class EventJudgment(unittest.TestCase):
    def test_validation_never_grants_an_edit(self):
        item=claim()
        for bad in (dict(line=True),dict(line=2),dict(quote="并无此句"),dict(action="接过"),
                    dict(actor="沈岚"),dict(state="已采纳"),dict(object="印章"),dict(targets=[])):
            self.assertEqual(event_review.validate([dict(item,**bad)],{1:DEPOSIT},True),[None])
        self.assertEqual(event_review.validate([item,item],{1:DEPOSIT},True),[item,None])
        self.assertEqual(event_review.validate([item]*13,{1:DEPOSIT},True),[None])
        with self.assertRaises(ValueError):
            event_review.validate([dict(item,quote="重复")],{1:"重复重复"},False)

    def test_two_layers_reconcile(self):
        trace=correction.trace(DEPOSIT,RULE)
        ok=event_review.reconcile(dict(events=[claim()]),trace,DEPOSIT)
        self.assertFalse(ok["disputed"])
        uncertain=event_review.reconcile(dict(events=[claim(state="尝试")]),trace,DEPOSIT)
        self.assertTrue(uncertain["disputed"])
        self.assertEqual(uncertain["notes"][0]["level"],"block")
        self.assertEqual(uncertain["notes"][0]["quote"],DEPOSIT)
        self.assertFalse(event_review.reconcile({},trace,DEPOSIT)["supplied"])

    def test_cropped_intention_is_not_a_fact(self):
        q="把信封放进铁柜"
        result=event_review.reconcile(dict(events=[dict(claim(q),actor="")]),None,"林牧打算"+q+"。")
        self.assertEqual(result["events"][0]["local"],"意向")
        self.assertTrue(result["notes"])

    def test_recheck_silence_keeps_dispute_on_unchanged_action(self):
        trace=correction.trace(DEPOSIT,RULE)
        first=event_review.reconcile(dict(events=[claim(state="意向")]),trace,DEPOSIT)
        for events,expected in (([],True),([claim()],False)):
            last=event_review.reconcile(dict(events=events),trace,DEPOSIT)
            event_review.keep_unresolved(first,last,DEPOSIT)
            self.assertEqual(last["disputed"],expected)

    def test_new_field_not_an_edit_permission(self):
        with Ledger() as db:
            job=creator.prepare(db,dict(at=None,goal=GOAL,view="author",loop=True,initial=DEPOSIT))
            reply=dict(summary="复读",checks=[dict(id="G1",state="ok",quote=DEPOSIT,line=1,
                       reason="已核对",fix="")],issues=[],readings=dict.fromkeys(semantic.TOPICS),
                       events=[claim(state="尝试"),dict(claim(),line=99)])
            checkpoint.append(job,"audit",json.dumps(reply))
            report=creator.status(job)["loopReport"]
            self.assertFalse(revision.targets(job))
            self.assertTrue(report["eventReview"]["disputed"])
            self.assertEqual(report["eventReview"]["excluded"],1)
            self.assertTrue(report["levels"]["block"])
            self.assertFalse(db.notes())


class EventService(FakeModel):
    def do_POST(self):
        request=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        content=json.loads(request["messages"][1]["content"])
        self.server.seen.append(content)
        response=answer(content)
        if content["stage"] in ("audit","recheck"):
            data=json.loads(response)
            event=content["objectTrace"]["changes"][0]
            data["events"]=[dict(line=event["line"],quote=event["text"],actor=event["actor"],
                                 object="铜钥匙",action=("取出","交给","锁进")[len(content.get("priorPassages",[]))],
                                 state="完成")]
            response=json.dumps(data,ensure_ascii=False)
        self.respond({"choices":[{"message":{"content":response}}],"usage":{"prompt_tokens":1,"completion_tokens":2}})


class Transport(unittest.TestCase):
    def test_joint_review_persist_replay_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp,HTTPServer(("127.0.0.1",0),EventService) as server:
            server.seen=[]
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                path=Path(tmp)/"run.json"
                result=longform.run("fixture",server.server_port,savepoint=checkpoint.writer(path))
            finally:
                server.shutdown()
                thread.join(3)
            self.assertTrue(result["passed"],result.get("error"))
            self.assertEqual(len(server.seen),12)
            self.assertEqual(result["usage"]["responses"],12)
            self.assertTrue(all("cognitiveMemory" in msg for msg in server.seen))
            self.assertTrue(all("cognitiveHints" in msg for msg in server.seen if msg["stage"] in ("audit","recheck")))
            for row in result["chapters"]:
                self.assertEqual(row["comparison"]["eventReview"]["events"][0]["local"],"完成")
            saved=checkpoint.load(Path(tmp)/"run-checkpoint.json")
            with patch("novel_agent.assistant.complete",side_effect=AssertionError):
                verdict=longform.rejudge(saved)
                self.assertEqual(longform.rejudge(result),verdict)
                self.assertEqual(verdict["verified"],3)
                altered=deepcopy(saved)
                altered["chapters"][2]["cognitiveMemory"]["entries"]=[]
                with self.assertRaises(ValueError):
                    longform.preview(altered)
                changed=deepcopy(saved)
                last=changed["chapters"][2]["steps"][-1]["output"]
                last["events"][0]["state"]="意向"
                self.assertEqual(longform.rejudge(changed)["verified"],2)

    def test_legacy_snapshot_does_not_gain_new_context(self):
        with patch("novel_agent.assistant.complete",side_effect=lambda messages,*a,**kw:answer(json.loads(messages[1]["content"]))):
            report=longform.run("fixture")
        for row in report["chapters"]:
            row.pop("cognitiveMemory")
            row["preflight"]["objectRule"].pop("lockIn",None)
            for stage in row["steps"]:
                stage.pop("withCognition",None)
        with patch("novel_agent.assistant.complete",side_effect=AssertionError):
            summary=longform.rejudge(report)
        self.assertEqual(summary["verified"],3)
        self.assertTrue(all(not c["cognitiveReview"]["providedStages"] for c in summary["chapters"]))
        self.assertTrue(all(not c["eventReview"]["supplied"] for c in summary["chapters"]))
