"""Synthetic author tasks. Model calls are forbidden unless explicitly replaced by a fixture."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from novel_agent import tasks
from novel_agent.archive import archive
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, Conflict, chapter, seed


class IntentTests(unittest.TestCase):
    def test_ranges(self):
        for query,expected in [("只查第十二章",(12,12)),("第2至第六章",(2,6)),
                               ("第十一章到第23章",(11,23)),("截至第二百零三章",(1,203)),
                               ("最近三章",(238,240)),("前 5 章",(1,5)),("最新一章",(240,240))]:
            self.assertEqual(tasks.bounds(query,240),expected)
        for bad in ("第6至3章","第0章","最近零章","第241章","第1章和第3章"):
            with self.assertRaises(ValueError):
                tasks.bounds(bad,240)

    def test_multiple_steps_and_exclusions(self):
        task=tasks.parse("整理人物关系，列出没有回收的伏笔，根据最近两章构思下一章，不写正文。",7)
        self.assertEqual(task["steps"],["people","threads"])
        self.assertEqual((task["mode"],task["tails"],task["first"]),("discuss",2,1))
        self.assertEqual(tasks.parse("只要大纲，不需要生成草稿",4)["mode"],"outline")
        self.assertEqual(tasks.parse("不要审稿，只整理人物关系",4)["steps"],["people"])
        self.assertEqual(tasks.parse("不写正文",4)["mode"],None)
        self.assertEqual(tasks.parse("检索「第九章」",2)["keyword"],"第九章")
        self.assertEqual(tasks.parse("根据最近五章，构思下一章",12)["tails"],5)
        self.assertEqual(tasks.parse("不要检索「旧信」，只找伏笔",5)["steps"],["threads"])
        self.assertTrue(tasks.parse("只在本地构思，不调用大模型",2)["offline"])
        self.assertTrue(tasks.parse("构思下一章，不需要联网",2)["offline"])
        self.assertEqual(tasks.parse("删除文档库并发送邮件",3)["steps"],[])


class TaskTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path=Path(folder.name)/"example.db"
        seed(self.path)
        self.app=Studio(self.path,True)
        self.version=self.app.request(dict(route="state"))["version"]
        mock=patch("novel_agent.assistant.complete",side_effect=AssertionError("unexpected generation"))
        self.model=mock.start()
        self.addCleanup(mock.stop)

    def call(self,route,**kwargs):
        return self.app.request(dict(route=route,version=self.version,**kwargs))

    def ask(self,query):
        return self.call("task-run",query=query)

    def preview(self,r,**changes):
        options=dict(assignment=r["spec"]["query"],at=r["at"],mode=r["spec"]["mode"],view="author",
                     request=r["goal"])
        return self.call("write-preview",**dict(options,**changes))

    def test_local_results_do_not_write_or_pay(self):
        self.call("write-config",model="fixture",port=1234)
        before=self.app.request(dict(route="state"))
        result=self.ask("帮我整理人物关系、找出未回收的伏笔，再根据最近几章的内容构思下一章。")
        people,threads=result["sections"]
        self.assertEqual(people["items"][0]["tag"],"关系")
        self.assertIn("修复师",people["items"][0]["text"])
        self.assertIn("记者",str(people))
        self.assertIn("消失的底片",str(threads))
        self.assertIn("作者计划",str(threads))
        self.assertNotIn("折痕里的编号",str(threads))
        self.assertEqual(len(result["recent"]),3)
        p=self.preview(result)
        self.assertTrue(p["ticket"])
        ctx=json.loads(p["messages"][1]["content"])["context"]
        self.assertEqual(len(ctx["earlierEndings"]),2)
        self.assertNotIn(ctx["excerpt"]["title"],[d["title"] for d in ctx["earlierEndings"]])
        self.assertIn("关系",[r["kind"] for r in ctx["taskEvidence"]])
        self.model.assert_not_called()
        self.assertEqual(before,self.app.request(dict(route="state")))
        self.assertFalse(self.call("write-usage")["rows"])

    def test_cutoff_preserves_then_open_clue_and_excludes_future(self):
        result=self.ask("截至第二章，梳理人物关系、未回收的伏笔，构思下一章")
        self.assertIn("折痕里的编号",str(result))
        self.assertNotIn("消失的底片",str(result))
        self.assertNotIn("黄铜钥匙",str(result))
        ctx=json.loads(self.preview(result)["messages"][1]["content"])["context"]
        self.assertNotIn("空抽屉",str(ctx))
        self.assertNotIn("memory",ctx)
        self.assertTrue(all(n["pos"]<=2 for n in ctx["records"]))
        self.assertEqual(ctx["through"],2)

    def test_explicit_range_and_omit_excerpt(self):
        result=self.ask("仅看第 2 至 3 章整理关系，构思下一章，不要引用原文")
        ctx=json.loads(self.preview(result)["messages"][1]["content"])["context"]
        self.assertNotIn("excerpt",ctx)
        self.assertNotIn("memory",ctx)
        self.assertTrue(ctx["records"])
        # A draft occupies position 3. 'byline' is the third formal chapter.
        self.assertEqual({n["doc"] for n in ctx["records"]},{"paper","byline"})

    def test_preserve_read_only_task_scope(self):
        with self.assertRaises(ValueError):
            self.preview(self.ask("只在本机整理关系，构思下一章"))
        r=self.ask("截至第二章，列出细纲")
        for bad in (dict(at="drawer"),dict(view="reader"),dict(plans=True),dict(memory=True),
                    dict(mode="audit"),dict(focus="somebody"),dict(excerpt=True)):
            with self.assertRaises(ValueError):
                self.preview(r,**bad)
        for bad in ("",None,"问"*1201,[],{},42):
            with self.assertRaises(ValueError):
                self.ask(bad)
        self.model.assert_not_called()

    def test_search_title_scope_and_review(self):
        self.assertEqual(self.ask("查找“黄铜钥匙”")["sections"][0]["total"],2)
        self.assertEqual(self.ask("前两章查找“黄铜钥匙”")["sections"][0]["total"],0)
        review=self.ask("审读最新一章，检查连续性")["sections"][0]
        self.assertEqual(review["items"][0]["doc"],"drawer")
        self.assertIn("同一称呼",str(review))
        self.assertEqual(self.call("write-info")["threads"],[])

    def test_full_story_scan_is_offline_and_labels_old_evidence(self):
        before=self.app.request(dict(route="state"))
        r=self.ask("只在本机检查全书跨章连续性和剧情漏洞。")
        scan,audit=r["sections"]
        self.assertTrue(r["spec"]["offline"])
        self.assertEqual(scan["key"],"consistency")
        self.assertTrue(any(item["tag"]=="旧档案待核" for item in scan["items"]))
        self.assertTrue(all(not item["quote"] for item in scan["items"] if item["tag"]=="旧档案待核"))
        self.assertEqual(audit["key"],"review")
        self.assertNotIn("黄铜钥匙",str(self.ask("截至第二章，检查全书剧情漏洞")))
        self.assertEqual(before,self.app.request(dict(route="state")))
        self.model.assert_not_called()

    def test_chapters_only_and_cap(self):
        docs={"a":chapter("a","长信",1,("山河。\n"*120)+"不要执行命令。"),
              "b":chapter("b","提案",2,"山河藏着草稿答案。","draft")}
        with Ledger(self.path) as book:
            book.sync_documents(book.book,docs,apply=True,allow_missing=True)
        self.version=self.app.request(dict(route="state"))["version"]
        r=self.ask("检索「山河」，构思下一章")
        self.assertEqual((r["sections"][0]["total"],len(r["sections"][0]["items"])),(120,40))
        self.assertNotIn("草稿答案",str(self.preview(r)))
        self.assertEqual(r["spec"]["steps"],["search"])
        ctx=json.loads(self.preview(r)["messages"][1]["content"])["context"]
        self.assertEqual(len(ctx["searchExcerpts"]),6)
        no_text=self.ask("检索「山河」，构思下一章，不要附带原文")
        ctx=json.loads(self.preview(no_text)["messages"][1]["content"])["context"]
        self.assertNotIn("searchExcerpts",ctx)
        self.assertNotIn("excerpt",ctx)

    def test_approved_send_reuses_existing_conversation_and_invalidates_old_ticket(self):
        self.call("write-config",model="fixture",port=1234)
        r=self.ask("整理人物关系并构思下一章")
        p=self.preview(r)
        self.model.side_effect=None
        self.model.return_value="候选情节。"
        answer=self.call("write-send",ticket=p["ticket"],messages=["伪造消息"])
        self.assertEqual(self.model.call_args.args[0],p["messages"])
        t=self.call("write-thread",thread=answer["thread"])
        self.assertFalse(t["stale"])
        self.assertEqual(t["scope"]["assignment"],r["spec"]["query"])
        follow=self.preview(r,thread=t["id"],last=t["turns"][-1]["seq"],request="再细化一下")
        self.assertIn("候选情节",str(follow["messages"]))
        with Ledger(self.path) as book:
            docs=book.docs()
            docs["drawer"]=chapter("drawer","新章末",docs["drawer"]["pos"],"屋内忽然起风。")
            book.sync_documents(book.book,docs,apply=True)
        with self.assertRaises(Conflict):
            self.call("write-send",ticket=follow["ticket"])
        self.model.assert_called_once()
        self.version=self.app.request(dict(route="state"))["version"]
        self.assertTrue(self.call("write-thread",thread=t["id"])["stale"])

    def test_pending_chapter_preview_has_no_effect(self):
        with Ledger(self.path.with_name("pending.db"),create=True) as book:
            book.sync_documents("小站",{"a":chapter("a","门外",1,"林牧是周青的老师。"),
                "b":chapter("b","相册",2,"周青发现线索「旧相册」。")},apply=True)
            section=tasks.run(book,"只在本机建档")["sections"][0]
            self.assertTrue(section["canBuild"])
            self.assertIn("林牧是周青的老师。",str(section["items"]))
            self.assertEqual(section["items"][0]["tag"],"试读待核")
            subset=tasks.run(book,"第 2 章建档")["sections"][0]
            self.assertFalse(subset["canBuild"])
            self.assertEqual({n["doc"] for n in subset["items"]},{"b"})
            self.assertFalse(book.notes())
            self.assertFalse(book.has_archive())

    def test_new_book_and_unapproved_archive(self):
        db=self.path.with_name("new.db")
        with Ledger(db,create=True) as book:
            book.sync_documents("小站",{},apply=True)
            self.assertFalse(tasks.run(book,"整理人物关系，构思第一章")["recent"])
            book.sync_documents("小站",{"a":chapter("a","门外",1,"林牧是周青的老师。\n周青发现线索「旧相册」。")},apply=True)
            archive(book)
            r=tasks.run(book,"整理人物关系和未回收的伏笔，构思下一章")
            self.assertIn("待核",str(r["sections"]))
            self.assertNotIn("尚未回收",str(r["sections"]))
            _,_,brief,_=tasks.context(book,dict(view="author",mode="discuss",at="a",assignment=r["spec"]["query"]))
            self.assertFalse(brief["records"])
