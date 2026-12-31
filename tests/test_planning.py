import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from novel_agent import planning
from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, Conflict, seed
from novel_agent.creator import select_records


def beat(ch, move="build", proof=None):
    step = dict(chapter=ch, move=move, text=f"章 {ch} 的行动")
    if proof:
        step["proof"] = proof
    return step


def plan(**kw):
    return {**dict(kind="thread", title="河岸的脚印", body="找到来路。",beats=[beat(5),beat(10,"payoff")]), **kw}


def fields(row):
    return {k:row[k] for k in ("kind","title","body","source","anchor","entity","beats")}


class PlanningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"library.db"
        seed(self.path)
        self.app = Studio(self.path)
        self.refresh()

    def refresh(self):
        self.state = self.app.request({"route":"state"})
        self.v = self.state["version"]

    def call(self, route, **kw):
        return self.app.request(dict(route=route,version=self.v,**kw))

    def board(self):
        return self.call("story-board")

    def find(self, kind):
        return next(r for r in self.board()["rows"] if r["kind"]==kind)

    def commit(self, action):
        preview = self.call("preview",action=action)
        self.assertEqual(self.app.request({"route":"state"})["version"],self.v)
        output = self.call("apply",action=action,ticket=preview["ticket"])
        self.refresh()
        return output

    def add(self, spec):
        return self.commit(dict(op="story-save",fields=spec))["row"]

    def edit(self, row, **changes):
        data = {**fields(row),**changes}
        return self.commit(dict(op="story-save",fields=data,id=row["id"],rev=row["rev"]))["row"]

    def preview(self, **kw):
        return self.call("agent-preview",**{**dict(at="drawer",view="author",goal="写下一场",memory=True),**kw})

    def mem(self, **kw):
        return self.preview(**kw)["job"]["memory"]["items"]

    def test_only_opted_in_memory_and_timeline(self):
        board = self.board()
        self.assertEqual(board["chapters"],4)
        self.assertEqual(self.find("rhythm")["state"],"late")
        self.assertEqual(self.find("thread")["done"],1)
        self.assertEqual(self.find("growth")["state"],"next")
        p = self.preview()
        message = json.loads(p["messages"][1]["content"])
        self.assertEqual(message["memory"],p["job"]["memory"])
        self.assertEqual(message["memory"]["target"],5)
        self.assertIn("登记簿",str(message))
        self.assertNotIn("反光",str(message))
        self.assertIn("规划依据",p["job"]["reasons"])
        self.assertNotIn("登记簿",str(self.preview(memory=False)))
        self.assertIn("反光",str(self.mem(target=8)))
        self.assertNotIn("反光",str(self.mem(target=7)))

    def test_preference_history_archive_restore_persists_after_reopen(self):
        before = self.state
        original = self.find("style")
        updated = self.edit(original,body="短句，少修辞。")
        with self.assertRaisesRegex(ValueError,"新版本"):
            self.edit(original,body="不能覆盖")
        self.assertIn("少修辞",str(self.mem()))
        retired = self.commit(dict(op="story-archive",id=updated["id"],rev=updated["rev"]))["row"]
        self.assertNotIn("少修辞",str(self.mem()))
        self.app = Studio(self.path)
        history = self.call("story-history",id=updated["id"])["rows"]
        self.assertEqual(len(history),3)
        self.assertTrue(history[0]["archived"])
        self.edit(retired,**fields(original))
        self.assertIn(original["body"],str(self.mem()))
        self.assertEqual(self.state["notes"],before["notes"])
        self.assertEqual(self.state["chapters"],before["chapters"])

    def test_forecast_and_crowding(self):
        self.add(plan(beats=[beat(5,"peak"),beat(6,"peak")]))
        self.add(plan(beats=[beat(5,"peak")]))
        warnings = str(self.board()["warnings"])
        for expected in ("多个高潮","连续","4 个节点"):
            self.assertIn(expected,warnings)

    def test_require_approved_final_proof_and_sequential_resolution(self):
        r = self.find("thread")
        valid = r["source"]
        character = next(k for k,n in self.state["notes"].items() if n["layer"]=="character")
        pending = next(k for k,n in self.state["notes"].items() if n["state"]=="pending")
        for proof in ("missing","demo-reader",character,pending):
            with self.subTest(proof=proof), self.assertRaises(ValueError):
                self.add(plan(beats=[beat(5,proof=proof)]))
        with self.assertRaisesRegex(ValueError,"依次"):
            self.add(plan(beats=[beat(4),beat(5,proof=valid)]))
        done = self.add(plan(beats=[beat(9,proof=valid)]))
        self.assertEqual(done["state"],"done")
        self.assertEqual(done["pins"]["facts"][valid]["chapter"],1)
        self.assertNotIn(done["title"],str(self.mem(target=10)))

    def test_time_identity_and_view_boundaries(self):
        hidden = self.add(plan(anchor="byline",title="后期才能引用",beats=[beat(5)]))
        self.assertNotIn(hidden["title"],str(self.mem(at="arrival",target=5)))
        self.assertIn(hidden["title"],str(self.mem(at="byline",target=5)))
        growth = self.find("growth")
        self.assertIn(growth["title"],str(self.mem(focus=growth["entity"])))
        self.assertNotIn(growth["title"],str(self.mem(focus="pd3ff6993a041565c")))
        self.assertNotIn(growth["title"],str(self.mem(at="arrival",target=5)))
        for change in (dict(view="reader"),dict(view="person:pd3ff6993a041565c:阿翎"),
                       dict(at=None),dict(target=4),dict(target=True),dict(memory=1)):
            with self.assertRaises(ValueError):
                self.preview(**change)
        with self.assertRaises(ValueError):
            self.call("write-preview",request="?",mode="reader",view="reader",at="drawer",memory=True)
        p = self.call("write-preview",mode="reader",view="reader",at="drawer",request="?",items=["伪造"])
        self.assertNotIn("登记簿",str(p))
        self.assertNotIn("伪造",str(p))

    def test_body_change_freezes_but_preserves_plan_and_canon(self):
        doc = self.find("thread")
        with Ledger(self.path) as db:
            body = db.docs()["arrival"]["body"]
        action = dict(op="import",chapters=[dict(id="arrival",body=body+"\n补一句。")])
        preview = self.call("preview",action=action)
        self.assertIn(doc["title"],str(preview["tracking"]))
        self.assertEqual(self.find("thread")["state"],"next")
        self.commit(action)
        old = self.find("thread")
        self.assertEqual(old["state"],"check")
        self.assertNotIn(old["title"],str(self.mem()))
        self.assertIn("第一次独立判断",str(self.mem()))
        self.assertEqual(self.edit(old)["state"],"next")
        self.assertEqual(self.find("thread")["source"],doc["source"])

    def test_retired_evidence_cannot_be_reconfirmed(self):
        r = self.find("thread")
        self.commit(dict(op="retire",ids=[r["source"]],reason="来源待查"))
        self.assertEqual(self.find("thread")["state"],"check")
        with self.assertRaises(ValueError):
            self.edit(r)
        self.assertNotIn(r["title"],str(self.mem()))
        restored = self.edit(r,source=None,beats=[beat(5)])
        self.assertEqual(restored["state"],"next")

    def test_reassignment_of_same_name_suspends_linked_card(self):
        r = self.find("growth")
        self.commit(dict(op="bind",changes={r["pins"]["mention"]:"new-professional"},reason="拆分同名"))
        self.assertEqual(self.find("growth")["state"],"check")
        self.assertNotIn(r["title"],str(self.mem()))

    def test_novel_advances_drafts_do_not_consume_slots(self):
        self.commit(dict(op="import",chapters=[dict(title="预备",body="一句",kind="draft")]))
        self.assertEqual(self.board()["chapters"],4)
        self.assertEqual(self.find("thread")["state"],"next")
        change = self.commit(dict(op="import",chapters=[dict(title="新章",body="又一句",kind="final")]))
        self.assertEqual(self.board()["chapters"],5)
        self.assertEqual(self.find("thread")["state"],"late")
        self.assertIn("已到期",str(change["tracking"]))
        self.assertEqual(self.find("thread")["done"],1)

    def test_bad_data_and_non_authorized_model_fields(self):
        raw = json.dumps(plan())
        f = self.call("story-parse",text="\x60\x60\x60json\n"+raw+"\n\x60\x60\x60")["fields"]
        self.assertIsNone(f["entity"])
        self.assertEqual(len(self.board()["rows"]),5)
        for bad in [plan(archived=True),plan(source="a1"),plan(entity="owner"),
                    plan(beats=[beat(5,"give")]),plan(beats=[beat(2,proof="a1")]),
                    plan(beats=[beat(5),beat(5)]),plan(beats=[beat(True)]),
                    plan(kind="style",beats=[]),plan(beats=[]),plan(beats=[beat(i+1) for i in range(25)]),
                    dict(title=""),[],1]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.call("story-parse",text=json.dumps(bad))
        with self.assertRaises(ValueError):
            self.add(plan(kind="growth",entity="ie63ead963d727843"))
        self.assertEqual(len(self.board()["rows"]),5)

    def test_old_memory_is_read_only_after_change_but_plain_task_is_current(self):
        def start(memory):
            p = self.preview(memory=memory)
            return self.call("agent-start",ticket=p["ticket"],mode="manual",answer="方案")["job"]["id"]
        old = start(True)
        plain = start(False)
        self.edit(self.find("style"),body="只写动作。")
        self.assertTrue(self.call("agent-get",id=old)["stale"])
        self.assertFalse(self.call("agent-get",id=plain)["stale"])
        with self.assertRaisesRegex(ValueError,"旧任务"):
            self.call("agent-preview",id=old,count=1)

    @patch("novel_agent.assistant.call_local",return_value="返回")
    def test_writer_scoped_chat_and_retrieval_across_steps(self, model):
        self.call("write-config",model="fixture",port=9999)
        opts = dict(at="drawer",view="author",mode="roadmap",request="安排人物成长",memory=True,target=8)
        p = self.call("write-preview",**opts)
        self.assertIn("闭馆铃提早响了",str(p["messages"]))
        thread = self.call("write-send",ticket=p["ticket"])["thread"]
        self.assertFalse(self.call("write-thread",thread=thread)["stale"])
        with self.assertRaisesRegex(ValueError,"断点"):
            self.call("write-preview",**dict(opts,target=6,thread=thread,last=1))
        a = self.call("agent-start",ticket=self.preview(stop="outline")["ticket"],mode="auto")
        model.side_effect = [json.dumps(dict(stage=stage,text="返回",refs=[],proposals=[]))
                             for stage in ("plan","outline")]
        while a["ticket"]:
            a = self.call("agent-step",ticket=a["ticket"])
        self.assertEqual(len(a["job"]["steps"]),2)
        for call in model.call_args_list[1:]:
            context = json.loads(call.args[0][1]["content"])
            self.assertEqual(a["job"]["memory"],context["memory"])
        self.edit(self.find("style"),body="改变口吻。")
        self.assertTrue(self.call("write-thread",thread=thread)["stale"])

    def test_simultaneous_preview_and_manual_override_are_blocked(self):
        action = dict(op="story-save",fields=plan())
        p = self.call("preview",action=action)
        with self.assertRaises(Conflict):
            self.call("apply",action=dict(action,fields=plan(title="被篡改")),ticket=p["ticket"])
        model = self.preview()
        earlier = self.v
        self.add(plan())
        with self.assertRaises(Conflict):
            self.app.request(dict(route="agent-start",mode="save",ticket=model["ticket"],version=earlier))

    @patch("novel_agent.assistant.call_local")
    def test_settings_changed_during_inference_drop_reply(self,model):
        self.call("write-config",model="dummy",port=9999)
        a = self.call("agent-start",ticket=self.preview()["ticket"],mode="auto")
        def changed(*args):
            self.edit(self.find("style"),body="保留比喻。")
            return "旧写作要求下的结果"
        model.side_effect = changed
        with self.assertRaises(Conflict):
            self.call("agent-step",ticket=a["ticket"])
        self.assertFalse(self.call("agent-get",id=a["job"]["id"])["steps"])

    def test_new_books_can_plan_before_first_chapter(self):
        empty = self.path.parent/"new.db"
        with Ledger(empty,create=True):
            pass
        self.app = Studio(empty)
        self.refresh()
        self.assertEqual(self.board()["rows"],[])
        self.add(plan(kind="style",title="海潮",beats=[]))
        self.assertNotIn("海潮",str(self.preview(memory=False,at=None)))
        self.assertIn("海潮",str(self.mem(at=None)))
        self.assertEqual(self.preview(at=None)["job"]["memory"]["target"],1)
        self.app = Studio(self.path)
        self.refresh()
        self.assertNotIn("海潮",str(self.mem()))

    def test_pinned_evidence_priority_and_budget(self):
        rows = [dict(id=str(i),pos=i,text="目标") for i in range(80)]
        rows[0]["text"]="过去"
        selected = select_records(rows,"目标",{},limit=2,pinned={"0"})
        self.assertEqual([(x["id"],r) for x,r in selected],[("0","规划依据"),("79","目标相关")])
        with Ledger(self.path) as db,db.transaction():
            board = planning.Board(db)
            for i in range(25):
                board.change(dict(op="story-save",fields=plan(title=str(i),body="甲"*1100,kind="style",beats=[])))
            result = board.recall("drawer","")
            self.assertGreater(result["omitted"],0)
            self.assertTrue(all(len(i["intent"])==1100 for i in result["items"] if i["title"].isdigit()))
