import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

from novel_agent.ledger import Ledger
from novel_agent.studio import Studio, Conflict, make_server, seed


class StudioTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"workspace.db"
        seed(self.path)
        self.app = Studio(self.path, True)
        self.data = self.state()

    def state(self, **args):
        return self.app.request(dict(route="state",**args))

    def request(self, route, **args):
        return self.app.request(dict(route=route,version=self.data["version"],**args))

    def change(self, **action):
        preview = self.request("preview",action=action)
        self.assertEqual(self.state()["version"], self.data["version"])
        result = self.request("apply",action=action,ticket=preview["ticket"])
        self.data=self.state()
        return result

    def test_sample_and_early_cutoff(self):
        self.assertEqual(len(self.data["index"]["cards"]),6)
        self.assertEqual([n["state"] for n in self.data["notes"].values()].count("check"),2)
        subset=self.state(at="arrival")
        self.assertNotIn("阿翎",str(subset["index"]))
        self.assertNotIn("暗格",str(subset["notes"]))
        self.assertNotIn("阿翎",self.request("export",at="arrival")["text"])
        self.assertNotIn("body",self.data["chapters"][0])
        self.assertNotIn("服务器","".join(self.data["index"]["cards"]))

    def test_preview_rollback_and_exact_ticket(self):
        pending=[k for k,n in self.data["notes"].items() if n["state"]=="pending"]
        action=dict(op="accept",ids=pending)
        before=self.data["version"]
        preview=self.request("preview",action=action)
        self.assertEqual(len(preview["impact"]),len(pending))
        self.assertEqual(before,self.state()["version"])
        with self.assertRaises(Conflict):
            self.request("apply",action=dict(op="reject",ids=pending),ticket=preview["ticket"])
        self.assertEqual(before,self.state()["version"])
        self.change(**action)
        with Ledger(self.path) as db:
            self.assertTrue(all(db.notes()[k]["status"]=="accepted" for k in pending))
        with self.assertRaises(Conflict):
            self.request("apply",action=action,ticket=preview["ticket"])

    def test_other_window_update(self):
        key=next(k for k,n in self.data["notes"].items() if n["state"]=="pending")
        action=dict(op="reject",ids=[key])
        preview=self.request("preview",action=action)
        with Ledger(self.path) as db:
            db.decide([key],"accept")
        with self.assertRaises(Conflict):
            self.request("apply",action=action,ticket=preview["ticket"])

    def test_same_name_split_existing_and_original_context(self):
        ref,m=next(iter(self.data["index"]["mentions"].items()))
        entry=m["notes"][0]
        result=self.request("source",id=entry)
        self.assertIn(m["quote"],result["lines"])
        self.assertEqual(self.request("preview",action=dict(op="bind",changes={ref:"reporter-two"}))["held"],[entry])
        self.change(op="bind",changes={ref:"reporter-two"})
        self.assertIn("reporter-two",self.data["index"]["cards"])
        self.assertEqual(self.data["notes"][entry]["state"],"ready")
        event=next(k for k,r in self.data["index"]["events"].items() if r["note"]==entry)
        self.assertEqual(self.data["index"]["events"][event]["state"],"check")
        self.change(op="vote",changes={event:"accept"})
        self.assertEqual(self.data["index"]["events"][event]["state"],"ready")
        self.change(op="bind",changes={ref:m["entity"]})
        self.assertNotIn("reporter-two",self.data["index"]["cards"])

    def test_missing_quote_not_highlighted(self):
        key=next(k for k,n in self.data["notes"].items() if n["state"]=="check" and not n["line"])
        src=self.request("source",id=key)
        self.assertFalse(src["current"])
        self.assertIn("没有收到",src["lines"][0])

    def test_replace_previews_dependencies_and_can_archive_again(self):
        doc="arrival"
        action=dict(op="import",chapters=[dict(id=doc,body="馆内空空荡荡。")])
        impact=self.request("preview",action=action)
        self.assertTrue(impact["impact"])
        self.assertTrue(impact["held"])
        self.assertEqual(self.data["version"],self.state()["version"])
        self.change(**action)
        self.assertIn(doc,self.data["queue"])
        self.change(op="archive")
        self.assertEqual(self.data["queue"],[])

    def test_correction_and_retirement(self):
        key=next(k for k,n in self.data["notes"].items() if n["state"]=="ready")
        with self.assertRaises(ValueError):
            self.request("preview",action=dict(op="correct",ids=[key],text="更改"))
        self.change(op="correct",ids=[key],text="交接没有完成。",reason="作者说明")
        self.assertEqual(self.data["notes"][key]["state"],"corrected")
        key=next(k for k,n in self.data["notes"].items() if n["state"]=="check")
        self.change(op="retire",ids=[key],reason="已替换")
        self.assertEqual(self.data["notes"][key]["state"],"retired")

    def test_new_book_full_ui_workflow(self):
        path=self.path.with_name("fresh.db")
        with Ledger(path,create=True):
            pass
        self.app=Studio(path)
        self.data=self.state()
        self.assertIsNone(self.data["book"])
        with self.assertRaises(ValueError):
            self.request("preview",action=dict(op="import",book="测试",chapters=[dict(file="x.txt")]))
        self.change(op="import",book="测试",chapters=[
            dict(title="开端",body="林牧把木盒交给周岚。"),
            dict(title="方案",body="林牧使用「未发生」。",kind="draft")])
        self.assertEqual(len(self.data["queue"]),1)
        self.change(op="archive")
        self.assertNotIn("未发生",str(self.data["notes"]))
        bindings=self.data["index"]["mentions"]
        self.change(op="bind",changes={k:v["proposal"] for k,v in bindings.items()})
        key=next(iter(self.data["notes"]))
        self.change(op="accept",ids=[key])
        events=self.data["index"]["events"]
        self.change(op="vote",changes={k:"accept" for k in events})
        self.assertIn("最后一次确认接收",self.request("export")["text"])

    def test_http_origin_host_session_and_assets(self):
        with make_server(self.path,demo=True) as srv:
            worker=threading.Thread(target=srv.serve_forever,daemon=True)
            worker.start()
            origin="http://"+srv.host
            def send(method="POST",url="/api",**overrides):
                headers={"Content-Type":"application/json","X-Studio":srv.studio.token,"Origin":origin}
                headers.update(overrides)
                con=http.client.HTTPConnection(srv.host,timeout=4)
                try:
                    con.request(method,url,b'{"route":"state"}' if method=="POST" else None,headers)
                    response=con.getresponse()
                    return response.status,response.read(),response.headers
                finally:
                    con.close()
            try:
                for url in ("/","/studio.js","/studio.css","/art.js","/writer.js","/writer.css","/creator.js",
                            "/creator.css","/planning.js","/planning.css","/voice.js","/voice.css",
                            "/editions.js","/editions.css",
                            "/learning.js","/learning.css",
                            "/editor.js","/editor.css","/desk.js","/desk.css",
                            "/workshop.js","/workshop.css","/paragraphs.js","/intake.js","/intake.css"):
                    status,body,h=send("GET",url)
                    self.assertEqual(status,200)
                    self.assertIn("frame-ancestors 'none'",h["Content-Security-Policy"])
                    self.assertEqual(h["Cache-Control"],"no-store")
                    self.assertNotIn(b"SESSION_KEY",body)
                self.assertEqual(send("GET","/api")[0],404)
                self.assertEqual(send("GET","/../workspace.db")[0],404)
                self.assertEqual(send(**{"X-Studio":"wrong"})[0],403)
                self.assertEqual(send(Origin="null")[0],403)
                self.assertEqual(send(Host="different")[0],403)
                self.assertEqual(send(**{"Content-Type":"text/plain"})[0],403)
                self.assertEqual(send()[0],200)
            finally:
                srv.shutdown()
                worker.join(3)
