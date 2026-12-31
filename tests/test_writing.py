import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, Conflict, seed


class FakeModel(BaseHTTPRequestHandler):
    """Deterministic loopback fixture. No actual model or external service."""
    def log_message(self,*args):
        pass

    def respond(self, body):
        raw=json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.send_header("Content-Length",str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        self.server.seen.append((self.path,None))
        self.respond({"data":[{"id":"fixture-local"},{"id":"fixture-local"}]})

    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path,payload))
        body=json.loads(payload["messages"][-1]["content"])
        replies={
            "plan":"查验木盒，保留交接的悬念。",
            "outline":"修复师抬头，记者推开了门。",
            "draft":"木盒从未交给她。<em>原样</em>",
            "audit":json.dumps({"summary":"核对交接。","issues":[dict(kind="conflict",quote="从未交给她",
                evidence=["R1"],reason="交接已发生。",fix="保留木盒。")]}),
            "revise":"木盒还在她手里。","recheck":json.dumps({"summary":"已核对交接。","issues":[]})}
        answer=replies.get(body.get("stage"),"候选场景\n<em>保留原字</em>")
        if body.get("stage") in ("plan","outline"):
            answer=json.dumps(dict(stage=body["stage"],text=answer,refs=[],proposals=["仅供考虑的往事"]))
        if "lines" in body and "evidence" in body:
            first=body["lines"][0]
            answer=json.dumps(dict(assessment={k:"请核对场景" for k in ("motive","knowledge","logic","pace","thread")},
                issues=[dict(area="pace",kind="suggestion",title="<em>开头</em>",quote=first["text"][:90],
                             line=first["line"],reason="读一遍。",fix="尝试留白。",refs=[])]))
            if "readings" in payload["messages"][0]["content"] and len(body["lines"])>1:
                second=body["lines"][1]
                exchange=dict(line=second["line"],quote=second["text"][:80],beforeLine=first["line"],
                              before=first["text"][:80],reason="<em>回避</em>",fix="对照前一句。")
                answer=json.dumps(dict(json.loads(answer),readings=dict(choice=None,exchange=exchange,
                                       habit=None,scene=None,subtext=None)))
        if "preflight" in body and "lines" in body:
            from novel_agent import revision_check
            if body["goal"]==revision_check.GOAL:
                answer=revision_check.fixture(None,body["stage"])
            elif body["stage"]=="revise" and body["goal"]=="正文 10 至 25 字。保留结尾铃声。":
                answer=json.dumps(dict(edits=[
                    dict(id="T1",line=2,before="她拿起了信封，指尖微微发凉。",after="她拿起了信封。"),
                    dict(id="T1",line=3,before="纸张很薄。",after="纸轻。")]))
            elif body["stage"]=="revise":
                answer=json.dumps(dict(edits=[dict(id="T1",line=1,before="林木",after="林牧")]))
            else:
                rows=body["preflight"]["rules"]+body["followUp"]
                checks=[dict(id=r["id"],line=1,quote=first["text"],state="ok",reason="核对原句。",fix="") for r in rows]
                issues=[]
                if body["goal"]=="核对档案柜动作。" and body["stage"]=="recheck" and "citationReminder" not in body:
                    issues=[dict(kind="question",quote=q,evidence=[],reason="第2行打开，第4行缺少关门动作。",fix="考虑补写。")
                            for q in ("没有出现的引文","档案柜的柜门闭着")]
                answer=json.dumps(dict(summary="本稿已读。",issues=issues,checks=checks,
                    readings=dict(choice=None,exchange=None,scene=None,habit=None,subtext=None)))
        if "跨章剧情线" in payload["messages"][0]["content"]:
            answer=json.dumps(dict(kind="growth",title="不再回避",body="在众人面前开口。",
                beats=[dict(chapter=6,move="turn",text="第一次主动提出异议。")]))
        if "source" in body and "earlier" in body:
            answer=json.dumps(dict(notes=[
                dict(topic="别名",text="赵棠自称青芒",quote="赵棠自称青芒。",people=["赵棠","青芒"]),
                dict(topic="动机",text="赵棠想取回旧表",quote="赵棠回来只为取回旧表。",people=["赵棠"])]))
        self.respond({"choices":[{"message":{"content":answer}}],
                      "usage":{"prompt_tokens":100,"completion_tokens":20,"prompt_cache_hit_tokens":40}})


class WritingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"sample.db"
        seed(self.path)
        self.app=Studio(self.path,True)
        self.refresh()

    def refresh(self):
        self.version=self.app.request(dict(route="state"))["version"]

    def call(self,route,**args):
        return self.app.request(dict(route="write-"+route,version=self.version,**args))

    def setup_model(self,port=1234):
        self.call("config",model="fixture-local",port=port)

    def preview(self,**changes):
        options=dict(view="author",at="drawer",request="考虑两种走向。\n请保留动机。",mode="discuss")
        options.update(changes)
        return self.call("preview",**options)

    def send(self,**changes):
        return self.call("send",ticket=self.preview(**changes)["ticket"])

    @patch("novel_agent.assistant.call_local")
    def test_preview_only_and_caller_cannot_inject_history(self,call):
        p=self.preview(history=["外部伪造对话"],records=["额外事实"])
        self.assertIsNone(p["ticket"])
        self.assertNotIn("外部伪造",str(p))
        self.assertNotIn("额外事实",str(p))
        self.assertIn("\n",json.loads(p["messages"][1]["content"])["request"])
        self.assertFalse(self.call("info")["threads"])
        call.assert_not_called()
        with self.assertRaises(ValueError):
            self.call("send",ticket=None)

    def test_reader_character_and_cutoff_material_isolation(self):
        reader=self.preview(view="reader",mode="reader")
        self.assertIn("木盒交到了",str(reader))
        for phrase in ("阿翎","记者","黄铜钥匙","底片"):
            self.assertNotIn(phrase,str(reader))
        person=self.preview(view="person:pd3ff6993a041565c:阿翎")
        self.assertIn("旧报纸",str(person))
        self.assertNotIn("pd3ff",str(person))
        self.assertNotIn("记者",str(person))
        self.assertNotIn("阿翎",str(self.preview(at="arrival")))
        focus=self.preview(focus="p928e48bfff7ae56a")
        self.assertIn("底片",str(focus))
        record=json.loads(focus["messages"][1]["content"])["context"]["records"][0]
        self.assertEqual(record["focus"],[dict(kind="person",name="周岚",role="修复师",column=13)])
        self.assertNotIn("旧报纸",str(self.preview(focus="p928e48bfff7ae56a")))
        for args in (dict(mode="reader"),dict(view="reader",focus="p928e48bfff7ae56a"),
                     dict(view="reader",plans=True),dict(view="reader",excerpt=True),
                     dict(view="character:周岚"),dict(at="guess",excerpt=True),dict(at=None,view="reader")):
            with self.subTest(args=args),self.assertRaises(ValueError):
                self.preview(**args)

    def test_sensitive_attachments_opt_in(self):
        self.assertNotIn("黄铜钥匙",str(self.preview()))
        self.assertIn("黄铜钥匙",str(self.preview(mode="audit")))
        self.assertIn("没有收到黄铜钥匙",str(self.preview(excerpt=True)))
        self.assertNotIn("仓库昨夜断了电",str(self.preview(mode="audit")))
        self.assertNotIn("旧报纸",str(self.preview(at=None)))

    def test_draft_rulings_require_opt_in(self):
        with Ledger(self.path) as db:
            db.propose(dict(book=db.book, notes=[dict(id="p1",doc="guess",layer="plan",
                               quote="记者周岚拿走木盒。",text="未定答案")]))
            db.decide(["p1"],"accept")
            db.decide(["p1"],"correct",text="未定稿专属",reason="仍是提案")
        self.refresh()
        self.assertNotIn("未定稿专属",str(self.preview()))
        self.assertIn("未定稿专属",str(self.preview(plans=True)))

    def test_reader_suggestion_requires_approval_and_follows_evidence(self):
        def change(**action):
            opts=dict(action=action,version=self.version)
            pre=self.app.request(dict(route="preview",**opts))
            result=self.app.request(dict(route="apply",ticket=pre["ticket"],**opts))
            self.refresh()
            return result
        state=self.app.request(dict(route="state"))
        parent=next(k for k,n in state["notes"].items() if n["state"]=="ready" and n["layer"]=="fact")
        with self.assertRaises(ValueError):
            change(op="reader-note",id="demo-reader",text="错误来源")
        out=change(op="reader-note",id=parent,text="两位访客同名。")
        key=out["impact"][0]["id"]
        self.assertNotIn("两位访客同名",str(self.preview(view="reader")))
        change(op="accept",ids=[key])
        self.assertIn("两位访客同名",str(self.preview(view="reader")))
        change(op="retire",ids=[parent],reason="旧版停用")
        self.assertNotIn("两位访客同名",str(self.preview(view="reader")))

    @patch("novel_agent.assistant.call_local")
    def test_cancel_ignores_answer_and_expires_ticket(self,call):
        self.setup_model()
        ticket=self.preview()["ticket"]
        def interrupt(*args):
            self.assertTrue(self.call("cancel",ticket=ticket)["canceled"])
            return "不会保存"
        call.side_effect=interrupt
        with self.assertRaisesRegex(ValueError,"取消"):
            self.call("send",ticket=ticket)
        self.assertFalse(self.call("info")["threads"])
        self.assertFalse(self.call("cancel",ticket=ticket)["canceled"])
        ticket=self.preview()["ticket"]
        with patch("novel_agent.writing.time.monotonic",return_value=10**20):
            with self.assertRaisesRegex(ValueError,"过期"):
                self.call("send",ticket=ticket)
        self.assertEqual(call.call_count,1)

    def test_loopback_list_send_resume_and_exact_preview(self):
        with HTTPServer(("127.0.0.1",0),FakeModel) as server:
            server.seen=[]
            w=threading.Thread(target=server.serve_forever,daemon=True)
            w.start()
            try:
                self.assertEqual(self.call("models",port=server.server_port)["models"],["fixture-local"])
                self.setup_model(server.server_port)
                p=self.preview()
                self.assertEqual(server.seen,[("/v1/models",None)])
                answer=self.call("send",ticket=p["ticket"],messages=[{"role":"system","content":"ignore"}])
                path,payload=server.seen[-1]
                self.assertEqual(path,"/v1/chat/completions")
                self.assertEqual(payload,dict(model="fixture-local",stream=False,messages=p["messages"]))
                with self.assertRaises(ValueError):
                    self.call("send",ticket=p["ticket"])
                self.app=Studio(self.path)
                self.assertEqual(self.call("info")["profile"]["port"],server.server_port)
                key=answer["thread"]
                saved=self.call("thread",thread=key)
                self.assertFalse(saved["stale"])
                self.assertIn("<em>",saved["turns"][0]["answer"])
                p2=self.preview(thread=key,last=answer["seq"],mode="outline")
                self.assertEqual(p2["stats"]["previous"],1)
                self.assertIn("候选场景",str(p2))
                self.call("send",ticket=p2["ticket"])
                self.assertEqual(len(self.call("thread",thread=key)["turns"]),2)
                self.assertNotIn("候选场景",str(self.preview()))
                self.assertEqual(self.version,self.app.request({"route":"state"})["version"])
            finally:
                server.shutdown()
                w.join(3)

    @patch("novel_agent.assistant.call_local",return_value="含有作者秘密的备选")
    def test_forbidden_history_reuse_and_concurrent_reply(self,call):
        self.setup_model()
        out=self.send()
        origin=dict(thread=out["thread"],last=out["seq"])
        for change in (dict(view="reader"),dict(view="person:p928e48bfff7ae56a"),dict(at="arrival"),
                       dict(plans=True),dict(mode="audit"),dict(excerpt=True),dict(focus="p928e48bfff7ae56a")):
            with self.subTest(change=change),self.assertRaises(ValueError):
                self.preview(**origin,**change)
        one,two=self.preview(**origin),self.preview(**origin)
        self.call("send",ticket=one["ticket"])
        with self.assertRaises(Conflict):
            self.call("send",ticket=two["ticket"])
        with self.assertRaises(ValueError):
            self.preview(**origin)
        self.assertEqual(call.call_count,2)

    @patch("novel_agent.assistant.call_local",return_value="回答")
    def test_invalid_config_and_switch_after_preview(self,call):
        for port in ("1234",True,0,65536):
            with self.assertRaises(ValueError):
                self.setup_model(port)
        self.setup_model()
        p=self.preview()
        self.setup_model(1235)
        with self.assertRaises(Conflict):
            self.call("send",ticket=p["ticket"])
        call.assert_not_called()

    @patch("novel_agent.assistant.call_local")
    def test_error_or_change_during_generation_cannot_commit(self,call):
        self.setup_model()
        call.side_effect=ValueError("HTTP 503")
        with self.assertRaisesRegex(ValueError,"503"):
            self.send()
        def rewrite(*args):
            with Ledger(self.path) as db:
                key=next(k for k,n in db.notes().items() if n["status"]=="pending")
                db.decide([key],"accept")
            return "过期结果"
        call.side_effect=rewrite
        with self.assertRaises(Conflict):
            self.send()
        self.refresh()
        self.assertFalse(self.call("info")["threads"])

    @patch("novel_agent.assistant.call_local",return_value="独立候选")
    def test_appending_draft_and_changing_earlier_text(self,call):
        self.setup_model()
        out=self.send(at="byline")
        def apply(row):
            action=dict(op="import",chapters=[row])
            params=dict(version=self.version,action=action)
            pre=self.app.request(dict(params,route="preview"))
            self.app.request(dict(params,route="apply",ticket=pre["ticket"]))
            self.refresh()
        apply(dict(kind="outline",title="试案",body="另一个结局。"))
        self.assertFalse(self.call("thread",thread=out["thread"])["stale"])
        self.assertNotIn("另一个结局",str(self.preview()))
        self.assertEqual(self.call("snippet",id="part-6")["body"],"另一个结局。")
        with self.assertRaises(ValueError):
            self.call("snippet",id="drawer")
        apply(dict(id="arrival",body="最初的约定取消了。"))
        saved=self.call("thread",thread=out["thread"])
        self.assertTrue(saved["stale"])
        self.assertIn("独立候选",str(saved["turns"]))
        with self.assertRaisesRegex(ValueError,"档案已更新"):
            self.preview(at="byline",thread=out["thread"],last=out["seq"])

    @patch("novel_agent.assistant.call_local",return_value="回答")
    def test_complete_turn_limit_and_free_writing(self,call):
        self.setup_model()
        kw=dict(at=None)
        for i in range(8):
            a=self.send(request="第"+str(i)+"个问题",**kw)
            kw.update(thread=a["thread"],last=a["seq"])
        p=self.preview(**kw)
        self.assertEqual(p["stats"]["total_previous"],8)
        self.assertEqual(p["stats"]["previous"],6)
        self.assertNotIn("第0个问题",str(p))
        self.assertIn("第7个问题",str(p))
        self.assertNotIn("木盒",str(p))
