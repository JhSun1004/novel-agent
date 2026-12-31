"""Network-free deployment checks. Credentials here are test strings only."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import provider, validation as v
from novel_agent.__main__ import parser, dispatch
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio
from novel_agent.writing import models

URL = "https://example.invalid/api/v1"
KEY = "in-memory-placeholder"
ENV = dict(NOVEL_AGENT_API_URL=URL+"/", NOVEL_AGENT_KEY_ENV="TEST_API_KEY", TEST_API_KEY=KEY)


def reply(text, reason="stop"):
    return json.dumps(dict(choices=[dict(finish_reason=reason,message=dict(content=text))])).encode()


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.enter(patch.dict(os.environ, ENV))
        self.net = self.enter(patch("novel_agent.provider.http.client.HTTPSConnection"))
        self.local = self.enter(patch("novel_agent.provider.http.client.HTTPConnection"))
        self.conn = self.net.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = reply("收到")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/"only-test.db"
        v.initialize(self.path, curated=True)
        self.app = Studio(self.path)
        self.version = self.app.request({"route":"state"})["version"]

    def enter(self, ctx):
        value = ctx.start()
        self.addCleanup(ctx.stop)
        return value

    def call(self, route, **kw):
        return self.app.request(dict(route="write-"+route,version=self.version,**kw))

    def preview(self):
        return self.call("preview",view="author",at="dusk",mode="discuss",request="场景构思")

    def test_config_and_preview_never_send_credentials_to_browser_or_db(self):
        self.assertNotIn("endpoint", self.call("info")["profile"])
        self.assertIsNone(self.preview()["ticket"])
        info = self.call("provider")
        saved = self.call("config",port=1234,model="sample",endpoint=info["endpoint"])
        p = self.preview()
        self.assertEqual(p["model"]["endpoint"],URL)
        self.net.assert_not_called()
        result = self.call("send",ticket=p["ticket"],endpoint="https://other.invalid")
        self.net.assert_called_once_with("example.invalid",443,timeout=180)
        self.assertEqual(self.conn.request.call_args.args, ("POST","/api/v1/chat/completions"))
        params = self.conn.request.call_args.kwargs
        self.assertEqual(params["headers"]["Authorization"],"Bearer "+KEY)
        self.assertEqual(json.loads(params["body"]),dict(messages=p["messages"],model="sample",stream=False))
        self.assertNotIn(KEY,str([info,saved,p,result,self.call("info")]))
        self.assertNotIn(KEY.encode(),self.path.read_bytes())
        self.local.assert_not_called()

    def test_untrusted_host_or_config_change_blocks_send(self):
        for url in ("https://other.invalid",URL+"/alt",True,[],""):
            with self.assertRaises(ValueError):
                self.call("config",port=1234,model="x",endpoint=url)
            with self.assertRaises(ValueError):
                self.call("models",endpoint=url)
        self.call("config",port=1234,model="sample",endpoint=URL)
        p = self.preview()
        self.call("config",port=1234,model="sample")
        with self.assertRaises(ValueError):
            self.call("send",ticket=p["ticket"])
        self.assertNotIn("endpoint",self.preview()["model"])
        self.call("config",port=1234,model="sample",endpoint=URL)
        p = self.preview()
        os.environ["NOVEL_AGENT_API_URL"] = "https://other.invalid"
        with self.assertRaisesRegex(ValueError,"地址已改变"):
            self.call("send",ticket=p["ticket"])
        self.net.assert_not_called()
        self.local.assert_not_called()

    def test_invalid_endpoint_or_key(self):
        for bad in ["http://example.invalid", URL+"?token=x", "https://user@site", URL+"/../b",
                    URL+"/models", URL+"/chat/completions", URL+"#fragment", URL+"\nhello"]:
            with patch.dict(os.environ,NOVEL_AGENT_API_URL=bad), self.assertRaises(ValueError):
                provider.endpoint()
        for key in ("","x\ny","space here"):
            with patch.dict(os.environ,TEST_API_KEY=key), self.assertRaises(ValueError):
                provider.chat([],"sample",URL)
        self.net.assert_not_called()

    def test_launcher_session_is_bound_cleared_and_not_exported(self):
        self.addCleanup(provider.configure_session)
        url = "https://another.invalid/v1"
        temporary = "temporary-in-process"
        provider.configure_session(url+"/",temporary)
        self.assertEqual(self.call("provider"),{"endpoint":url})
        self.assertEqual(provider.credentials(url),temporary)
        self.assertNotIn(temporary,os.environ.values())
        with self.assertRaises(ValueError):
            provider.credentials(URL)
        provider.configure_session()
        self.assertEqual(self.call("provider"),{"endpoint":URL})
        with self.assertRaises(ValueError):
            provider.credentials(url)
        self.net.assert_not_called()

    def test_reasoning_markers_and_fenced_json(self):
        for prefix in ("</think>\n\n","<think>\n</think>\r\n",""):
            self.response.read.return_value = reply(prefix+'\x60\x60\x60json\n{"notes":[]}\n\x60\x60\x60')
            self.assertEqual(provider.structured(provider.chat([],"x",URL)),{"notes":[]})
        self.response.read.return_value=reply("一行文字里有 </think>。")
        self.assertIn("</think>",provider.chat([],"x",URL))
        self.response.read.return_value=reply("<think>unfinished")
        with self.assertRaises(ValueError):
            provider.chat([],"x",URL)
        with self.assertRaises(ValueError):
            provider.structured('其他文字 {"notes":[]}')

    def test_list_and_failures_do_not_echo_retry_or_fallback(self):
        self.response.read.return_value=b'{"data":[{"id":"m"},{"id":"m"}]}'
        self.assertEqual(models(None, URL),["m"])
        self.assertEqual(self.conn.request.call_args.args, ("GET","/api/v1/models"))
        self.assertIsNone(self.conn.request.call_args.kwargs["body"])
        for status, body in [(302,KEY.encode()), (401,KEY.encode()),(429,b"bad"),
                             (200, reply(KEY)), (200, reply("半章","length")),
                             (200,reply("拦截","content_filter")), (200,b"{}"), (200,b"x"*2000001)]:
            self.response.status=status
            self.response.read.return_value=body
            before=self.net.call_count
            with self.assertRaises(ValueError) as exc:
                provider.chat([], "sample", URL)
            self.assertNotIn(KEY,str(exc.exception))
            self.assertEqual(before+1,self.net.call_count)
        self.local.assert_not_called()

    def test_command_line_explicit_opt_in_and_cache(self):
        def args(cmd, *other):
            return parser().parse_args([cmd,"--db",str(self.path),"--model","m","--api",*other])
        with Ledger(self.path) as db:
            a=args("archive")
            a.preview=True
            service = dispatch(db,a)
            a.api=False
            self.assertNotEqual(service["engine"],dispatch(db,a)["engine"])
            self.net.assert_not_called()
            self.response.read.return_value=reply('{"notes":[]}')
            a = args("extract","--at","dusk")
            self.assertEqual(dispatch(db,a)["pending"],[])
            a=args("ask","--at","dusk","--mode","outline","--view","author","写细纲")
            self.assertIn("candidate",dispatch(db,a))
        self.assertEqual(self.net.call_count,2)
        self.local.assert_not_called()

    def test_end_to_end_isolated_suite(self):
        notes=[]
        for index, (quote, name) in enumerate([(v.TRANSFER,""),(v.BELIEF,"沈遥"),
                                               (v.HIDDEN,"顾桥"),(v.STORAGE,"")],1):
            notes.append(dict(id=f"n{index}", layer="character" if name else "fact",
                              text=quote,quote=quote,people=[name] if name else [],needs=[],
                              **({"who":name} if name else {})))
        assessment={k:"观察" for k in ("motive","knowledge","logic","pace","thread")}
        issue=dict(kind="conflict",area="logic",title="交接",line=1,quote="从未交给顾桥",
                   refs=["R1"],reason="与交接相反",fix="改为已交接")
        payloads=[dict(notes=notes),"我误了船。",dict(assessment=assessment,issues=[issue]),
                  dict(assessment=assessment,issues=[]),
                  dict(stage="plan",text="计划",refs=[],proposals=[]),
                  dict(stage="outline",text="细纲",refs=[],proposals=[]),"灯光"*100+"叩叩。",
                  dict(summary="复核",issues=[])]
        self.response.read.side_effect = [reply(x if isinstance(x,str) else json.dumps(x)) for x in payloads]
        report=v.evaluate("demo",endpoint=URL)
        self.assertEqual(self.net.call_count,8)
        self.assertTrue(report["passed"],str(report["cases"]))
        self.assertNotIn(KEY,str(report))
        self.local.assert_not_called()

    def test_stop_on_auth_error(self):
        self.response.status=401
        result=v.evaluate("demo",endpoint=URL)
        self.assertFalse(result["passed"])
        self.assertEqual(self.net.call_count,1)
        self.assertIn("stopped",result)

    def test_layer_warning_does_not_promote_or_rewrite_model_claim(self):
        raw=dict(id="n1",layer="fact",quote=v.BELIEF,text="末班船已离港",people=["沈遥"],needs=[])
        self.response.read.return_value=reply(json.dumps({"notes":[raw]}))
        case=v.evaluate("demo",endpoint=URL,case="archive")["cases"]["archive"]
        self.assertFalse(case["passed"])
        self.assertTrue(case["accepted"])
        self.assertIn("沈遥以为",case["output"]["warnings"][0])
        self.assertEqual(case["output"]["notes"][0]["status"],"pending")
        self.assertEqual(case["output"]["notes"][0]["layer"],"fact")

    def test_length_hint_skips_ambiguous_goals(self):
        from novel_agent.creator import draft_range
        self.assertEqual(draft_range("写一段180至300字的正文，细纲少于200字"),[180,300])
        self.assertEqual(draft_range("正文控制在 1200–1500 字"),[1200,1500])
        self.assertIsNone(draft_range("正文100到200字或正文500到800字"))
        self.assertIsNone(draft_range("细纲100-200字，正文另议"))

    def test_native_runner_only_uses_temporary_credentials_and_new_reports(self):
        from novel_agent.api_check import run_test
        name = "desktop-only-password"
        folder = self.path.parent/"reports"
        self.response.read.return_value=b'{"data":[{"id":"sample"}]}'
        self.assertEqual(run_test(URL,name,"","models",folder,None),["sample"])
        self.assertFalse(folder.exists())
        self.response.read.return_value=reply("我误了船。")
        result=run_test(URL,name,"sample","draft",folder,None)
        text=result.read_text(encoding="utf8")
        self.assertTrue(json.loads(text)["passed"])
        self.assertNotIn(name,text)
        self.assertEqual(self.conn.request.call_args.kwargs["headers"]["Authorization"],"Bearer "+name)
        self.assertEqual(provider.credentials(URL),KEY)
        with self.assertRaises(ValueError):
            run_test(URL,name,name,"draft",folder,None)
        self.assertEqual(provider.credentials(URL),KEY)
        self.assertEqual(self.net.call_count,2)
