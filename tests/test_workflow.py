import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent.ledger import Ledger
from novel_agent.studio import Conflict, Studio, seed


BODY="沈禾走进大厅。\n沈禾知道窗户开着。"


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"sample.db"
        seed(self.path)
        self.reopen()

    def reopen(self):
        self.app=Studio(self.path)
        self.refresh()

    def refresh(self):
        self.state=self.app.request(dict(route="state"))

    def call(self,route,**kw):
        return self.app.request(dict(route=route,version=self.state["version"],**kw))

    def board(self):
        return self.call("desk-board")

    def preflight(self,action):
        old=self.board()
        result=self.call("preview",action=action)
        self.assertEqual(self.state,self.app.request(dict(route="state")))
        self.assertEqual(self.board(),old)
        return result

    def commit(self,action):
        before=self.preflight(action)
        result=self.call("apply",ticket=before.pop("ticket"),action=action)
        self.refresh()
        if action["op"]=="desk-final":
            self.assertEqual(result["candidates"],before["candidates"])
            self.assertEqual(result["processed"] if action["build"] else result["queue"],
                             before["processed"] if action["build"] else before["queue"])
        return result

    def draft(self,body=BODY,**kw):
        fields=dict(title="门外的声响",goal="追查钥匙",body=body,memory=False,style="")
        fields.update(kw)
        return self.commit(dict(op="desk-save",fields=fields,rev=self.board()["rev"]))["item"]

    def final(self,build=True):
        b=self.board()
        r=b["report"]
        return dict(op="desk-final",rev=b["rev"],build=build,review=[r["id"],r["rev"]] if r else None)

    def review(self,body=BODY):
        p=self.call("editor-preview",at="drawer",body=body,title="手稿",memory=True)
        return self.call("editor-save",ticket=p["ticket"],mode="local")

    def blank(self):
        self.path=self.path.with_name("empty.db")
        with Ledger(self.path,create=True):
            pass
        self.reopen()

    def test_new_book_from_blank_and_first_chapter(self):
        self.blank()
        self.assertFalse(self.state["book"])
        self.assertEqual(self.board()["number"],1)
        with self.assertRaises(ValueError):
            self.draft()
        self.commit(dict(op="desk-create",book="博物馆"))
        self.assertEqual(self.state["book"],"博物馆")
        self.assertFalse(self.state["chapters"])
        with self.assertRaises(ValueError):
            self.commit(dict(op="desk-create",book="另一本书"))
        self.draft(memory=True)
        p=self.call("editor-preview",body=BODY,title="试写",memory=True,at=None,target=1)
        self.assertEqual(p["report"]["target"],1)
        self.commit(self.final())
        self.reopen()
        self.assertEqual(self.board()["number"],2)
        self.assertEqual(len(self.state["chapters"]),1)
        self.assertFalse(self.state["queue"])

    def test_actual_next_number_reopen_and_no_auto_approval(self):
        old=self.state
        self.assertEqual(self.board()["number"],5)
        self.assertTrue(any(p["state"]=="next" for p in self.board()["plans"]))
        self.draft(memory=True)
        self.reopen()
        self.assertEqual(self.board()["current"]["body"],BODY)
        self.assertEqual(self.state["notes"],old["notes"])
        result=self.commit(self.final())
        key=result["item"]["doc"]
        self.assertEqual(result["processed"],[key])
        self.assertEqual(result["item"]["number"],5)
        self.assertEqual(set(result["due"]),{"消失的底片","第一次独立判断"})
        self.assertEqual(self.state["chapters"][:-1],old["chapters"])
        self.assertFalse(self.board()["current"])
        self.assertEqual(self.board()["recent"]["doc"],key)
        self.assertEqual(self.board()["number"],6)
        rows=[r for r in self.state["notes"].values() if r["doc"]==key]
        self.assertTrue(rows)
        self.assertTrue(all(r["state"]=="pending" for r in rows))
        self.assertFalse(self.state["queue"])
        p=self.call("agent-preview",view="author",at=key,goal="下一章")
        self.assertNotIn("沈禾",str(p["messages"]))
        self.commit(dict(op="accept",ids=[r["id"] for r in rows]))
        p=self.call("agent-preview",view="author",at=key,goal="下一章")
        self.assertIn("沈禾",str(p["messages"]))

    def test_history_and_export_exclude_notes_drafts_and_unsaved_titles(self):
        self.draft(body="这是早期版本",goal="私密目标")
        self.draft(goal="私密目标")
        self.assertNotIn("沈禾",self.call("desk-export")["text"])
        self.commit(self.final())
        self.reopen()
        history=self.call("desk-history")["rows"]
        self.assertEqual(len(history),3)
        self.assertEqual(self.call("desk-read",rev=1)["body"],"这是早期版本")
        out=self.call("desk-export")
        self.assertEqual(out["count"],5)
        self.assertTrue(out["text"].endswith(BODY))
        self.assertNotIn("早期版本",out["text"])
        self.assertNotIn("私密目标",out["text"])
        with Ledger(self.path) as db:
            self.assertNotIn(db.docs()["guess"]["body"],out["text"])

    def test_shortened_revision_shows_removals_and_preserves_previous_text(self):
        lines=[f"这是一段落笔记录 {i}" for i in range(20)]
        r=self.draft("\n".join(lines))
        fields={k:r[k] for k in ("title","goal","body","memory","style")}
        fields["body"]="\n".join(lines[1::2])
        action=dict(op="desk-save",fields=fields,rev=r["rev"])
        diff=self.preflight(action)["edits"]
        self.assertLess(diff["net"],0)
        self.assertEqual(diff["count"],10)
        self.assertEqual(len(diff["examples"]),6)
        self.assertEqual(diff["examples"][0]["before"],lines[0])
        self.commit(action)
        self.assertEqual(self.call("desk-read",rev=1)["body"],r["body"])

    def test_import_bulk_and_optional_backlog(self):
        self.blank()
        docs=[dict(title="序",body="宋枫走进车站。"),dict(title="旧稿",kind="draft",body="保留草稿。")]
        result=self.commit(dict(op="import",book="车站",chapters=docs,build=True))
        self.assertEqual(result["processed"],["part-1"])
        self.assertFalse(self.state["queue"])
        self.assertEqual(self.board()["number"],2)
        self.draft()
        result=self.commit(self.final(False))
        self.assertEqual(result["queue"],["part-3"])
        self.assertEqual(self.state["queue"],result["queue"])
        self.draft("沈禾走出大厅。",title="雨声")
        result=self.commit(self.final())
        self.assertEqual(result["processed"],["part-3","part-4"])
        self.assertFalse(self.state["queue"])

    def test_rollback_if_archive_or_snapshot_write_fails(self):
        self.draft()
        action=self.final()
        token=self.preflight(action)["ticket"]
        before=self.state
        # Fail after sync and archive have both executed, before final registration.
        with patch("novel_agent.workflow.record",side_effect=ValueError("模拟日志失败")):
            with self.assertRaisesRegex(ValueError,"模拟"):
                self.call("apply",ticket=token,action=action)
        self.reopen()
        self.assertEqual(before,self.state)
        self.assertEqual(self.board()["current"]["rev"],1)
        token=self.preflight(action)["ticket"]
        with patch("novel_agent.workflow.archive",side_effect=ValueError("模拟建档失败")):
            with self.assertRaisesRegex(ValueError,"建档失败"):
                self.call("apply",ticket=token,action=action)
        self.reopen()
        self.assertEqual(self.state,before)
        self.commit(action)

    def test_duplicate_confirm_concurrent_author_and_forged_payload(self):
        self.draft()
        old=self.state
        action=self.final()
        preview=self.preflight(action)
        with self.assertRaises(Conflict):
            self.call("apply",ticket=preview["ticket"],action=dict(action,build=False))
        token=self.preflight(action)["ticket"]
        self.draft("沈禾走到门口。")
        with self.assertRaises(Conflict):
            self.app.request(dict(route="apply",version=old["version"],ticket=token,action=action))
        with self.assertRaises(ValueError):
            self.preflight(action)
        with self.assertRaises(ValueError):
            self.preflight(dict(self.final(),body="伪造的定稿"))
        self.commit(self.final())
        with self.assertRaises(ValueError):
            self.preflight(self.final())
        self.draft("沈禾走到门口。",title="另一章")
        with self.assertRaisesRegex(ValueError,"相同内容"):
            self.preflight(self.final())

    def test_review_binding_and_recheck_after_author_decision(self):
        body="记者忽然决定放弃。"
        self.draft(body)
        self.review("另一份稿件。")
        self.assertIsNone(self.board()["report"])
        report=self.review(body)
        self.assertEqual(self.board()["report"]["id"],report["id"])
        action=self.final()
        ticket=self.preflight(action)["ticket"]
        self.call("editor-mark",id=report["id"],rev=1,index=0,decision="accept")
        with self.assertRaisesRegex(ValueError,"审稿报告"):
            self.call("apply",ticket=ticket,action=action)
        self.assertEqual(self.board()["report"]["accepted"],1)
        result=self.commit(self.final())
        self.assertEqual(result["item"]["body"],body)
        self.assertTrue(result["warnings"])

    def test_rebase_after_new_or_edited_chapters(self):
        self.draft()
        self.commit(dict(op="import",chapters=[dict(id="arrival",body="沈禾来到窗边。")]))
        self.assertTrue(self.board()["changed"])
        with self.assertRaisesRegex(ValueError,"前文"):
            self.preflight(self.final())
        self.draft()
        self.assertFalse(self.board()["changed"])
        self.commit(dict(op="import",chapters=[dict(title="插章",body="楼下传来鸟鸣。")]))
        self.assertTrue(self.board()["changed"])
        self.assertEqual(self.draft()["number"],6)

    def test_validation_and_warnings(self):
        for bad in (dict(body="a"*160001),dict(title=""),dict(memory=1),dict(style="missing"),dict(goal="a"*1501)):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                self.draft(**bad)
        self.draft(body="")
        with self.assertRaises(ValueError):
            self.preflight(self.final())
        self.draft(title="空抽屉")
        self.assertIn("同名",str(self.preflight(self.final())["warnings"]))

    def test_creator_reference_bounded_and_not_canon(self):
        r=self.draft()
        spec=dict(view="author",at="drawer",goal="续写",memory=True)
        self.assertNotIn("workingDraft",str(self.call("agent-preview",**spec)))
        for change in [dict(view="reader"),dict(view="person:pd3ff6993a041565c:阿翎",memory=False),
                       dict(at="arrival"),dict(at=None,memory=False),dict(workRev=3)]:
            with self.assertRaises(ValueError):
                self.call("agent-preview",**{**spec,"workRev":r["rev"],**change})
        p=self.call("agent-preview",workRev=r["rev"],**spec)
        self.assertNotIn("沈禾",str(p["job"]["evidence"]))
        for i,text in enumerate(("方案","细纲","成稿")):
            self.assertEqual(json.loads(p["messages"][1]["content"])["workingDraft"],BODY)
            job=self.call("agent-start",ticket=p["ticket"],mode="manual",answer=text)["job"]
            p=self.call("agent-preview",id=job["id"],count=i+1)
        self.assertNotIn("workingDraft",str(p["messages"]))
        self.draft("沈禾抬起了头。")
        self.assertTrue(self.call("agent-get",id=job["id"])["stale"])

    def test_revision_link_never_adds_commentary_to_model(self):
        r=self.review("专属于原报告的内容。")
        p=self.call("write-preview",mode="draft",at=None,view="author",request="继续",reviewParent=r["id"])
        self.assertNotIn("专属于原报告",str(p["messages"]))
        self.assertNotIn(r["id"],str(p["messages"]))
        with self.assertRaises(ValueError):
            self.call("write-preview",mode="reader",view="reader",at="drawer",request="讨论",reviewParent=r["id"])
