"""Onboarding, local monitoring and whole-library intake with independent fixtures."""
import base64
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import desktop, first_run, library_cli, longtext, manuscripts
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio

TEXT="第一章 车站\n　　安路走进车站。\n\n第二章 夜灯\n安路推开了门。\n"


class Parsing(unittest.TestCase):
    def test_volume_order_and_spacing(self):
        rows,hint=longtext.split("第一卷 开端\n"+TEXT+"第二卷 后来\n第一章 车站\n归来。","小书")
        self.assertEqual([r[1] for r in rows],["第一卷 开端 · 第一章 车站","第一卷 开端 · 第二章 夜灯","第二卷 后来 · 第一章 车站"])
        self.assertEqual(rows[0][2],"　　安路走进车站。")
        self.assertEqual(len(set(r[0] for r in rows)),3)
        self.assertIn("3 篇",hint)

    def test_fenced_text_and_unmarked(self):
        rows,_=longtext.split("# 雾\n## 甲\n~~~\n第一章 隐藏\n~~~\n## 乙\n内容","雾",True)
        self.assertEqual(len(rows),2)
        self.assertIn("第一章 隐藏",rows[0][2])
        rows,hint=longtext.split("第八章讲完了。\n短文","篇名")
        self.assertEqual(rows,[("whole","篇名","第八章讲完了。\n短文")])
        self.assertIn("一篇",hint)

    def test_front_matter_empty_chapter_and_extra(self):
        rows,_=longtext.split("前言内容\n楔子\n风。\n第 １ 章\n第 ２ 章 夜晚\n雨。\n番外一\n落雪。","书")
        self.assertEqual(len(rows),5)
        self.assertEqual(rows[0][1:3],("卷首文字","前言内容"))
        self.assertFalse(rows[2][2])
        self.assertEqual(rows[-1][1],"番外一")

    def test_encodings_and_limits(self):
        for enc in ("utf-8-sig","utf-16","gb18030"):
            self.assertEqual(longtext.decode(TEXT.encode(enc))[0],TEXT)
        with self.assertRaises(ValueError):
            longtext.split("".join(f"第{i}章\n文\n" for i in range(2001)),"长篇")

    def test_generated_filenames(self):
        self.assertEqual(first_run.book_path(".","CON").name,"_CON.db")
        self.assertEqual(first_run.book_path(".","a/b").name,"a_b.db")
        with self.assertRaises(ValueError):
            first_run.book_path("."," ")


class Session(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.path = first_run.create(self.home,"列车")
        self.file = self.home/"稿件.txt"
        self.write(TEXT)
        self.app = Studio(self.path)
        self.app.source = manuscripts.local_source(self.file)
        self.refresh()

    def write(self,text):
        self.file.write_text(text,encoding="utf8")

    def refresh(self):
        self.state=self.app.request(dict(route="state"))

    def ask(self,route,**extra):
        return self.app.request(dict(route=route,version=self.state["version"],**extra))

    def action(self,auto=False,build=True):
        scan=self.ask("source-scan")
        return dict(op="source-sync",keys=[r["key"] for r in scan["rows"] if r["status"] in ("add","edit","link")],
                    build=build,signature=scan["signature"],automatic=auto)

    def apply(self,action):
        dry=self.ask("preview",action=action)
        out=self.ask("apply",action=action,ticket=dry["ticket"])
        self.refresh()
        return out

    def test_creation_and_shelf_backwards_compatibility(self):
        second=first_run.create(self.home,"列车")
        self.assertNotEqual(self.path,second)
        with Ledger(self.path) as book:
            self.assertEqual(book.book,"列车")
        shelf=desktop.Shelf(self.home/"shelf.json")
        shelf.add(self.path,self.file)
        shelf.add(second,self.home)
        self.assertIsInstance(manuscripts.local_source(shelf.entries()[str(self.path)]),manuscripts.Single)
        self.assertIsInstance(manuscripts.local_source(shelf.entries()[str(second)]),manuscripts.Folder)
        self.assertNotIn(str(self.home),str(self.state))
        self.app.start="intake"
        self.assertEqual(self.ask("state")["start"],"intake")
        self.assertIsNone(self.ask("state")["start"])

    def test_metadata_probe_only_and_failure(self):
        with patch.object(manuscripts.Single,"read",side_effect=AssertionError):
            first=self.ask("source-status")["origin"]
            self.write(TEXT+"又一天")
            self.assertNotEqual(first["stamp"],self.ask("source-status")["origin"]["stamp"])
            self.assertTrue(first["watch"])
            self.file.unlink()
            with self.assertRaises(ValueError):
                self.ask("source-status")

    def test_round_trip_offline(self):
        with patch("novel_agent.assistant.complete",side_effect=AssertionError):
            action=self.action()
            self.assertEqual(len(action["keys"]),2)
            with self.assertRaises(ValueError):
                self.ask("preview",action=dict(action,automatic=True))
            initial=self.apply(action)
            self.assertEqual(len(initial["processed"]),2)
            self.assertTrue(self.ask("source-scan")["canAppend"])
            self.write(TEXT+"第三章 起风\n安路关上门。")
            new=self.apply(self.action(True))
            self.assertEqual(new["processed"],[self.state["chapters"][-1]["id"]])
            self.assertFalse(self.state["queue"])
            self.assertTrue(all(n["state"]!="ready" for n in self.state["notes"].values()))
            self.assertFalse(self.action()["keys"])

    def test_edit_rechecks_suffix_without_overwriting_identity(self):
        self.apply(self.action())
        old=[r["id"] for r in self.state["chapters"]]
        self.write(TEXT.replace("走进","离开"))
        self.assertFalse(self.ask("source-scan")["canAppend"])
        with self.assertRaises(ValueError):
            self.apply(self.action(True))
        out=self.apply(self.action())
        self.assertEqual(old,out["processed"])
        self.assertEqual(old,[r["id"] for r in self.state["chapters"]])

    def test_no_automatic_insertion_deletion_or_partial_add(self):
        self.apply(self.action())
        for content in (TEXT.split("第二章")[0],"序章\n车窗。\n"+TEXT,TEXT.replace("车站\n","车站口\n")):
            self.write(content)
            self.assertFalse(self.ask("source-scan")["canAppend"])
            self.assertEqual(len(self.state["chapters"]),2)
        self.write(TEXT+"第三章\n微光\n第四章\n雾")
        action=self.action(True)
        with self.assertRaises(ValueError):
            self.apply(dict(action,keys=action["keys"][:1]))
        with self.assertRaises(ValueError):
            self.apply(dict(action,build=False))

    def test_older_queue_blocks_auto(self):
        self.apply(self.action(build=False))
        self.write(TEXT+"第三章\n雨停了。")
        self.assertFalse(self.ask("source-scan")["canAppend"])
        self.assertTrue(self.state["queue"])

    def test_recheck_after_preview_and_editor_conflicts(self):
        action=self.action()
        dry=self.ask("preview",action=action)
        self.write(TEXT+"夜班。")
        with self.assertRaises(ValueError):
            self.ask("apply",action=action,ticket=dry["ticket"])
        self.assertFalse(self.ask("state")["chapters"])

    def test_no_paths_or_credentials_from_http(self):
        self.app.source=None
        with self.assertRaises(ValueError):
            self.ask("source-scan",exe="WonderPen.exe",file=str(self.file),port=8022)
        self.assertIsNone(self.ask("source-status",path=str(self.home))["origin"])

    def test_empty_or_binary_file(self):
        for raw in (b"",b"\xff\xfe\x01",b"\x01\x00\x02\x00"):
            self.file.write_bytes(raw)
            with self.assertRaises(ValueError):
                self.ask("source-scan")


class Library(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.exe=Path(tmp.name)/"WonderPen.exe"
        self.exe.touch()
        self.source=library_cli.Library(self.exe,"test-library")

    def test_probe_checks_only_list_and_pins_library_before_reading(self):
        key="local:"+base64.urlsafe_b64encode("D:\\书架\\山路.wplibrary".encode()).decode().rstrip("=")
        source=library_cli.Library(self.exe)
        rows=[dict(id="x",title="第1章")]
        with patch.object(source,"_request",side_effect=[dict(items=rows,libKey=key),
                                                         dict(items=rows,libKey="other")]) as ask:
            self.assertIs(source.probe(),source)
            self.assertEqual(source.suggested_title,"山路")
            self.assertNotIn("书架",source.label)
            self.assertNotIn(key,source.label)
            ask.assert_called_once_with()
            with self.assertRaisesRegex(ValueError,"切换文档库"):
                source.read()
            self.assertFalse(source._cache)
            self.assertEqual(ask.call_count,2)
        for k in ("local:???","cloud:private","opaque","local:Zm9v"):
            self.assertEqual(library_cli.library_title(k),"")

    def test_current_library_error_never_asks_for_a_path(self):
        failed=subprocess.CompletedProcess([],1,stdout=b"",stderr=b"not currently open: local:private")
        with patch("subprocess.run",return_value=failed) as run,self.assertRaisesRegex(ValueError,"当前库") as ctx:
            library_cli.Library(self.exe).probe()
        self.assertNotIn("--lib",run.call_args.args[0])
        self.assertNotIn("private",str(ctx.exception))

    def test_current_window_and_empty_heading_with_millisecond_cache(self):
        source=library_cli.Library(self.exe)
        heading=dict(id="a",title="序卷",level=0,updated_at_ms=15,word_count=0)
        page=dict(id="b",title="起风",level=1,updated_at_ms=32,word_count=2)
        def run(args,**kw):
            self.assertNotIn("--lib",args)
            self.assertEqual(kw["stderr"],subprocess.PIPE)
            if args[3]=="list":
                self.assertEqual(args[args.index("--limit")+1],"1000")
                payload=dict(libKey="local:fixture",items=[heading,page])
            else:
                self.assertEqual(args[3],"get")
                payload=heading if args[args.index("--id")+1]=="a" else dict(page,content="放晴")
            return subprocess.CompletedProcess(args,0,stdout=json.dumps(payload).encode())
        with patch("subprocess.run",side_effect=run) as runner:
            files=manuscripts.snapshot(source)
            self.assertEqual([r["body"] for r in files[2]],["","放晴"])
            self.assertEqual(runner.call_count,4)
            self.assertIsNone(source.progress)
            self.assertEqual(files,manuscripts.snapshot(source))
            self.assertEqual(runner.call_count,5)
            page["updated_at_ms"]+=1
            source.read()
            self.assertEqual(runner.call_count,8)

    def test_unknown_completeness_or_missing_content_is_not_imported(self):
        rows=[dict(id=str(i)) for i in range(1000)]
        with self.assertRaisesRegex(ValueError,"1000"):
            library_cli.items(dict(items=rows))
        self.assertEqual(library_cli.items(dict(items=rows,total=1000)),rows)
        for change in (dict(word_count=8),dict(is_locked=True),dict(is_conflicted=True),
                       dict(truncated=True),dict(char_all_count=9)):
            row=dict(id=7,title="页",word_count=0)
            with patch.object(self.source,"_request",side_effect=[[row],dict(row,**change)]),self.assertRaises(ValueError):
                self.source.read()
        self.assertFalse(self.source._cache)

    def test_active_library_or_document_changed_mid_scan(self):
        row=dict(id="doc",title="一",updated_at_ms=4)
        page=dict(row,content="雨")
        first=dict(libKey="one",items=[row])
        for replies in ([dict(items=[row])],
                        [first,dict(page,libKey="other")],
                        [first,dict(page,updated_at_ms=5)],
                        [first,dict(page,title="二")],
                        [first,page,dict(libKey="two",items=[row])],
                        [first,page,dict(libKey="one",items=[dict(row,updated_at_ms=6)])]):
            source=library_cli.Library(self.exe)
            with patch.object(source,"_request",side_effect=replies),self.assertRaises(ValueError):
                source.read()
            self.assertIsNone(source.progress)
            self.assertFalse(source._cache)

    def test_specific_errors_are_safe_and_never_fall_back_to_another_library(self):
        for error,expected in [(b'Field "limit" must be an integer between 1 and 1000.',"清单数量"),
                               (b"not currently open: local:private","无需填写路径"),
                               (b"CLI is disabled","启用 CLI"),
                               (b"ECONNREFUSED","HTTP"),
                               (b"Unauthorized","只读")]:
            reply=subprocess.CompletedProcess([],1,stdout=b"private",stderr=error)
            with patch("subprocess.run",return_value=reply) as run,self.assertRaisesRegex(ValueError,expected) as caught:
                self.source.read()
            self.assertNotIn("private",str(caught.exception))
            self.assertEqual(run.call_count,1)
            self.assertIn("--lib",run.call_args.args[0])

    def test_read_only_command_set_and_stable_cache(self):
        items=dict(data=dict(items=[dict(id=9,title="甲",content="出发"),dict(id=10,title="乙",updated_at=3),
                                    dict(id=11,type="board"),dict(id=12,inTrash=True)]))
        def reply(args,**kw):
            self.assertEqual(args[1:3],["--cli","item"])
            self.assertFalse(kw.get("shell"))
            self.assertEqual(args[-3:],["--lib","test-library","--json"])
            self.assertIn(args[3],("list","get"))
            payload=items if args[3]=="list" else dict(result=dict(id=10,title="乙",content="落雨"))
            return subprocess.CompletedProcess(args,0,stdout=json.dumps(payload).encode())
        with patch("subprocess.run",side_effect=reply) as run:
            a=manuscripts.snapshot(self.source)
            b=manuscripts.snapshot(self.source)
            self.assertEqual(a,b)
            self.assertEqual(len(a[2]),2)
            self.assertEqual(run.call_count,3)
            items["data"]["items"][1]["updated_at"]=4
            self.source.read()
            self.assertEqual(run.call_count,5)
            self.assertFalse(manuscripts.status(self.source)["watch"])
            self.assertNotIn("test-library",str(manuscripts.status(self.source)))

    def test_failed_partial_or_mismatched_response(self):
        for value in ([],dict(error="auth"),dict(total=2,items=[{}]),dict(hasMore=True,items=[{}]),
                      [dict(id="--bad",title="篇",content="x")], [dict(id=1,title="篇",content="x")]*2):
            with patch.object(self.source,"_request",return_value=value),self.assertRaises(ValueError):
                self.source.read()
        with patch.object(self.source,"_request",side_effect=[[dict(id=1,title="篇")],
                dict(id=2,content="x")]), self.assertRaises(ValueError):
            self.source.read()

    def test_session_switch_and_secret_free_errors(self):
        def listing(k):
            return dict(libKey=k,items=[dict(id=1,title="篇",text="文")])
        with patch.object(self.source,"_request",side_effect=[listing("first"),listing("other")]):
            self.source.read()
            with self.assertRaisesRegex(ValueError,"切换文档库"):
                self.source.read()
        with patch("subprocess.run",return_value=subprocess.CompletedProcess([],1,stdout=b"private")):
            with self.assertRaises(ValueError) as error:
                self.source.read()
            self.assertNotIn("private",str(error.exception))
