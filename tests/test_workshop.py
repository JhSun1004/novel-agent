"""Only temporary, independently written fixtures. No vendor app, key or remote model needed."""
import http.client
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import desktop, manuscripts, wonderpen
from novel_agent.ledger import Ledger
from novel_agent.studio import Conflict, Studio, seed


class Book(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root/"test.db"
        seed(self.file)
        self.studio = Studio(self.file)
        self.refresh()

    def refresh(self):
        self.state = self.studio.request({"route":"state"})

    def ask(self, route, **payload):
        return self.studio.request(dict(route=route, version=self.state["version"], **payload))

    def commit(self, **action):
        res = self.ask("preview", action=action)
        out = self.ask("apply", action=action, ticket=res["ticket"])
        self.refresh()
        return out


class Selections(Book):
    def test_preview_offline_bounded_and_private(self):
        for task in ("expand","verify","polish","continue"):
            job = self.ask("write-selection", selection="🌻下雨了。", task=task, book="不能出现", body="整章未授权")
            self.assertIsNone(job["ticket"])
            payload = json.loads(job["messages"][1]["content"])
            self.assertEqual(payload, dict(instruction="", selection="🌻下雨了。", before="", after="", references=[]))
        self.assertFalse(self.ask("desk-board")["current"])

    def test_invalid_and_unconfirmed_references(self):
        row = next(k for k,n in self.state["notes"].items() if n["state"] != "ready")
        for case in (dict(task="bad"), dict(selection=" "), dict(before="字"*401),dict(after="字"*401),
                     dict(refs=[row]), dict(refs=["missing"]), dict(refs=[1]), dict(refs=["a"]*9),
                     dict(selection="甲"*12001),dict(instruction="a"*801)):
            with self.assertRaises(ValueError):
                self.ask("write-selection", **dict({"task":"polish","selection":"文字"}, **case))

    def test_explicit_quote_and_one_use(self):
        self.ask("write-config", model="fixture", port=1234)
        job = self.ask("write-selection", selection="盒子", task="verify", refs=["demo-reader"])
        payload = json.loads(job["messages"][1]["content"])
        self.assertEqual(payload["references"][0]["layer"],"读者所知")
        self.assertIn("木盒",payload["references"][0]["quote"])
        with patch("novel_agent.assistant.complete",return_value="建议复核。") as model:
            result = self.ask("write-send",ticket=job["ticket"], selection="被替换")
            self.assertEqual(result,dict(task="verify",answer="建议复核。"))
            self.assertEqual(model.call_args.args[0], job["messages"])
            with self.assertRaises(ValueError):
                self.ask("write-send",ticket=job["ticket"])
            self.assertEqual(model.call_count,1)
        self.assertFalse(self.ask("write-info")["threads"])
        self.assertEqual(self.ask("state")["version"],self.state["version"])

    def test_limits_and_profile_change(self):
        self.ask("write-config", model="fixture", port=1234)
        self.ask("write-limits",model="fixture",service="127.0.0.1:1234",calls=1,action="save")
        def prepare():
            return self.ask("write-selection", selection="文字", task="expand")["ticket"]
        with patch("novel_agent.assistant.complete",return_value="候选") as model:
            self.ask("write-send",ticket=prepare())
            with self.assertRaisesRegex(ValueError,"次数上限"):
                self.ask("write-send",ticket=prepare())
            stale = prepare()
            self.ask("write-config",model="other",port=1234)
            with self.assertRaises(Conflict):
                self.ask("write-send",ticket=stale)
            self.assertEqual(model.call_count,1)

    def test_no_use_after_change_during_inference(self):
        self.ask("write-config",model="fixture",port=1234)
        token = self.ask("write-selection", selection="文字", task="continue")["ticket"]
        def generate(*args, **kwargs):
            self.commit(op="import",chapters=[dict(title="新章",body="她来了。")])
            return "过期"
        with patch("novel_agent.assistant.complete",side_effect=generate), self.assertRaises(Conflict):
            self.ask("write-send",ticket=token)

    def test_separate_exports_skip_scratch_and_escape_links(self):
        self.commit(op="import",chapters=[dict(title="不公开",body="草稿未定",kind="draft"),
                                         dict(title="终章",body="花开\n\n![图](x)<img>")])
        book,archive,both = [self.ask("desk-markdown",mode=k)["text"] for k in ("book","archive","both")]
        self.assertIn("## 终章",book)
        self.assertIn("花开  \n  \n",book)
        self.assertNotIn("![图](",book)
        self.assertNotIn("<img>",book)
        self.assertIn("已采纳记录",archive)
        self.assertIn("作者规划",archive)
        self.assertNotIn("作者规划",book)
        self.assertNotIn("花开",archive)
        self.assertNotIn("草稿未定",both)
        self.assertTrue(both.startswith(book) and both.endswith(archive))


class Intake(Book):
    def setUp(self):
        super().setUp()
        self.folder = self.root/"本书"
        self.folder.mkdir()
        self.studio.source = manuscripts.Folder(self.folder)

    def write(self, name, text):
        path = self.folder/name
        path.write_text(text,encoding="utf-8-sig")
        return path

    def action(self):
        result = self.ask("source-scan")
        return dict(op="source-sync", signature=result["signature"],
                    keys=[r["key"] for r in result["rows"] if r["status"] in ("add","link","edit")])

    def test_read_only_preview_rechecks_and_keeps_order(self):
        self.write("10.md","十。")
        first = self.write("2.TXT","二。")
        self.write(".秘密.md","不可见")
        self.write("备忘.json","其他文件")
        (self.folder/"子目录").mkdir()
        self.write("子目录/3.md","不递归")
        originals = first.read_bytes()
        self.assertEqual([r["title"] for r in self.ask("source-scan")["rows"]],["2","10"])
        before = len(self.state["chapters"])
        action = self.action()
        dry = self.ask("preview",action=action)
        self.assertEqual(len(self.ask("state")["chapters"]),before)
        self.assertEqual(first.read_bytes(),originals)
        self.write("10.md","雾。")
        with self.assertRaisesRegex(ValueError,"来源已变化"):
            self.ask("apply",action=action,ticket=dry["ticket"])
        self.assertEqual(len(self.ask("state")["chapters"]),before)
        self.commit(**self.action())
        self.assertEqual(self.action()["keys"],[])
        self.assertEqual(len(self.state["chapters"]),before+2)
        self.assertEqual(self.state["chapters"][-2]["title"],"2")
        self.assertNotIn(str(self.folder),json.dumps(self.state,ensure_ascii=False))

    def test_no_silent_overwrite_or_delete(self):
        f = self.write("12.txt","她推开了门。")
        self.commit(**self.action())
        old = self.state["chapters"][-1]
        self.write(f.name,"她关上了门。")
        self.commit(**self.action(),build=True)
        self.assertEqual(self.state["chapters"][-1]["id"],old["id"])
        self.commit(op="import",chapters=[dict(id=old["id"],body="本地另改。")])
        self.write(f.name,"来源又改。")
        self.assertIn("本机档案",self.ask("source-scan")["rows"][0]["reason"])
        f.unlink()
        self.assertIn("缺失",self.ask("source-scan")["rows"][0]["reason"])
        self.assertEqual(self.state["chapters"][-1]["id"],old["id"])

    def test_preexisting_and_renamed(self):
        self.commit(op="import",chapters=[dict(title="雪",body="街灯。")])
        original = self.state["chapters"]
        f = self.write("雪.md","街灯。")
        self.assertEqual(self.ask("source-scan")["rows"][0]["status"],"link")
        self.commit(**self.action())
        f.rename(self.folder/"归.md")
        self.assertEqual([r["status"] for r in self.ask("source-scan")["rows"]],["hold","hold"])
        self.assertEqual(original,self.ask("state")["chapters"])

    def test_ambiguous_and_bad_files(self):
        for k,t in (("空.md"," "),("雪.md","一"),("雪.txt","二"),("三.md","同"),("四.md","同")):
            self.write(k,t)
        self.assertFalse(self.action()["keys"])
        (self.folder/"旧版.txt").write_bytes(b"\xff")
        with self.assertRaisesRegex(ValueError,"UTF-8"):
            self.ask("source-scan")

    def test_no_browser_path_or_demo_read(self):
        self.write("23.txt","夜。")
        valid = self.action()
        self.studio.source = None
        with self.assertRaises(ValueError):
            self.ask("source-scan",path=str(self.folder))
        with self.assertRaises(ValueError):
            self.ask("preview",action=valid)
        self.studio.demo = True
        self.studio.source = manuscripts.Folder(self.folder)
        with self.assertRaises(ValueError):
            self.ask("source-scan")

    def test_must_respect_selection_and_ticket(self):
        self.write("甲.md","甲")
        self.write("乙.md","乙")
        action = self.action()
        action["keys"]=action["keys"][:1]
        dry = self.ask("preview", action=action)
        with self.assertRaises(Conflict):
            self.ask("apply",ticket=dry["ticket"],action=self.action())
        self.commit(**action)
        self.assertEqual(len(self.action()["keys"]),1)


class Desktop(Book):
    def test_shelf_reopen_and_remove_without_touching_book(self):
        path = self.root/"profile"/"shelf.json"
        other = self.root/"other.db"
        with Ledger(other,create=True):
            pass
        shelf = desktop.Shelf(path)
        shelf.add(self.file,self.root)
        shelf.add(other)
        shelf.add(self.file)
        rows = desktop.Shelf(path).entries()
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[str(self.file.resolve())],str(self.root))
        shelf.remove(str(self.file.resolve()))
        self.assertTrue(self.file.exists())
        self.assertEqual(list(shelf.entries()),[str(other.resolve())])
        path.write_text("?",encoding="utf-8")
        with self.assertRaises(ValueError):
            shelf.add(self.file)
        self.assertEqual(path.read_text(encoding="utf-8"),"?")

    def test_window_launch_command(self):
        with patch("novel_agent.desktop.subprocess.Popen") as popen:
            desktop.open_window("app.exe",8754)
            args = popen.call_args.args[0]
            self.assertIn("--app=http://127.0.0.1:8754/",args)
            self.assertTrue(any(s.startswith("--user-data-dir=") for s in args))
            self.assertNotIn("shell",popen.call_args.kwargs)
            with self.assertRaises(ValueError):
                desktop.open_window("app.exe","8754/other")

    def test_only_safe_explicit_tools(self):
        for tool in ({"name":"edit_current_document"}, {"name":"run_command"},
                     {"name":"getActiveDocument","inputSchema":{"required":["path"]}},
                     {"name":"getCurrentDoc","annotations":{"readOnlyHint":False}}):
            with self.assertRaises(ValueError):
                wonderpen.choose([tool])
        with self.assertRaises(ValueError):
            wonderpen.document(dict(structuredContent=dict(id="1",title="test",content="cut",truncated=True)))

    def test_local_mcp_handshake_and_session_only(self):
        token = "not-a-real-key"
        client = wonderpen.ActiveDocument(8022,token)
        def response(seq, data, stream=False):
            from unittest.mock import Mock
            raw=json.dumps(dict(id=seq,result=data)).encode()
            reply=Mock(status=200)
            reply.getheader.side_effect=lambda name,*args: ("local" if name=="Mcp-Session-Id" else
                                                          "text/event-stream" if stream else "application/json")
            reply.read.return_value=raw
            reply.readline.side_effect=[b"event: message\n",b"data: "+raw+b"\n",b"\n"]
            return reply
        tool=dict(name="get_current_document",inputSchema={})
        def doc(i):
            return response(3, dict(structuredContent=dict(id=i,title="雨夜",content="进门。")),True)
        with patch.object(http.client,"HTTPConnection") as mock:
            host=mock.return_value
            host.getresponse.side_effect=[response(1,dict(protocolVersion="2025-03-26")),response(2,{}),
                                          response(2,dict(tools=[tool])),doc(23),doc(24)]
            self.studio.source=client
            scan=self.ask("source-scan")
            self.assertEqual(scan["rows"][0]["title"],"雨夜")
            self.assertNotIn(token,str(scan))
            with self.assertRaisesRegex(ValueError,"切换文档"):
                self.ask("source-scan")
            self.assertEqual(mock.call_args.args, ("127.0.0.1",8022))
            calls=[json.loads(c.args[2]) for c in host.request.call_args_list]
            self.assertEqual([c["method"] for c in calls],["initialize","notifications/initialized","tools/list",
                                                           "tools/call","tools/call"])
            self.assertEqual(calls[-1]["params"],dict(name=tool["name"],arguments={}))
