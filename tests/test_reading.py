import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from novel_agent.archive import archive
from novel_agent.ledger import Ledger
from novel_agent.reading import CHUNK, context_for, pieces
from novel_agent.review import review


def item(quote, **fields):
    row = dict(id="n1", layer="fact", text=quote, quote=quote, people=["杜蕊"], needs=[])
    row.update(fields)
    return row


def reply(*rows):
    return json.dumps({"notes": list(rows)}, ensure_ascii=False)


class LocalReadingTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.path = self.directory / "mock.db"
        self.catalog = self.directory / "catalog.json"
        self.db = Ledger(self.path, create=True)
        self.addCleanup(self.db.db.close)
        self.first = "杜蕊留下了地址。"
        self.second = "杜蕊走进车站。"
        self.save()

    def save(self, first=None, second=None):
        data = {"book":"模型验证", "chapters":[
            dict(id="one", body=first or self.first, kind="final"),
            dict(id="notes", body="任何人都不能看这段试写稿。", kind="draft"),
            dict(id="two", body=second or self.second, kind="final")]}
        self.catalog.write_text(json.dumps(data), encoding="utf8")
        self.db.sync(self.catalog, apply=True)

    def test_real_loopback_transport_with_fake_service(self):
        requests = []
        first, second = self.first, self.second

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                data = json.loads(body["messages"][1]["content"])
                requests.append((self.path, body["model"], data))
                if data["source"] == first:
                    text = reply(item(first))
                else:
                    text = reply(item(second, layer="reader", needs=[data["prior"][0]["id"]]))
                raw = json.dumps({"choices":[{"message":{"content":text}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                kwargs = dict(model="fake", port=server.server_port)
                archive(self.db, preview=True, **kwargs)
                self.assertFalse(requests)
                archive(self.db, **kwargs)
                archive(self.db, **kwargs)
            finally:
                server.shutdown()
                worker.join(3)
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[0][:2], ("/v1/chat/completions", "fake"))
        self.assertNotIn(self.second, str(requests[0]))
        self.assertNotIn("试写稿", str(requests))
        self.assertEqual(requests[1][2]["prior"][0]["status"], "pending")
        self.assertEqual(len(review(self.db)["links"]), 1)
        self.assertFalse(self.db.brief("two")["records"])
        self.db.decide(list(self.db.notes()), "accept")
        self.assertEqual(self.db.brief("two")["records"], [{"pos":3, "text":self.second}])

    def test_distant_name_recall_is_bounded_and_ordered(self):
        prior = [dict(id=i, who="", people=["杜蕊" if i < 20 else "方敏"]) for i in range(130)]
        selected = context_for(prior, [], self.second)
        self.assertEqual([r["id"] for r in selected], list(range(4,20)) + list(range(106,130)))
        self.assertEqual(context_for(prior, [], "风在吹。"), prior[-40:])
        self.assertEqual(context_for(prior, prior[:2], "风在吹。"), prior[-38:] + prior[:2])

    @patch("novel_agent.reading.call_local")
    def test_manual_record_can_have_the_same_name_as_model_local_id(self, call):
        self.db.propose(dict(book=self.db.book, notes=[
            dict(id="n1", doc="one", layer="fact", text="已知地址", quote=self.first)]))
        self.db.decide(["n1"], "accept")
        call.side_effect = [reply(), reply(item(self.second, needs=["~n1"]))]
        archive(self.db, model="test")
        self.assertIn("~n1", str(call.call_args_list[1]))
        self.assertEqual(review(self.db)["links"][0]["parent"], "n1")

    @patch("novel_agent.reading.call_local")
    def test_invalid_chapter_is_atomic_and_resumes(self, call):
        call.side_effect = [reply(item(self.first)), reply(item(self.second), item("无此句。", id="n2"))]
        with self.assertRaisesRegex(ValueError, "two 未提交"):
            archive(self.db, model="test")
        self.assertEqual(len(self.db.notes()), 1)
        self.assertFalse(self.db.db.in_transaction)
        key = next(iter(self.db.notes()))
        call.side_effect = [reply(item(self.second, needs=[key]))]
        with Ledger(self.path) as reopened:
            result = archive(reopened, model="test")
            self.assertEqual(result["queue"], ["two"])
            self.assertEqual(len(review(reopened)["links"]), 1)

    @patch("novel_agent.reading.call_local")
    def test_bad_output_never_becomes_a_checkpoint(self, call):
        for bad in [
            "无效", '{"notes": [],"file":"index"}', reply(*[item(self.first)]*19),
            reply(item(self.first, status="accepted")), reply(item(self.first, doc="two")),
            reply(item(self.first, people=["杜蕊", "虚构"])), reply(item(self.first, people=[1])),
            reply(item(self.first, needs=["n2"])), reply(item(self.first, layer="plan")),
            reply(item(self.first, layer="character", who="他")), reply(item(self.first, needs=[{}])),
            reply(item(self.second)), reply(item(self.first), item(self.first)),
            reply(item(self.first, id="../test")), reply(item(self.first, quote2="xyz"))
        ]:
            with self.subTest(bad=bad[:80]):
                call.return_value = bad
                with self.assertRaises(ValueError):
                    archive(self.db, model="test")
                self.assertFalse(self.db.notes())
                self.assertFalse(self.db.has_archive())

    @patch("novel_agent.reading.call_local")
    def test_no_same_line_future_premise(self, call):
        self.save(first=self.first + self.second)
        call.return_value = reply(item(self.second), item(self.first, id="n2", needs=["n1"]))
        with self.assertRaisesRegex(ValueError, "顺序"):
            archive(self.db, model="test")
        self.assertFalse(self.db.notes())
        call.return_value = reply(item(self.first), item(self.second, id="n2", needs=["n1"]))
        archive(self.db, model="test", limit=1)
        self.assertEqual(len(review(self.db)["links"]), 1)

    @patch("novel_agent.reading.call_local")
    def test_chunk_failure_and_cross_chunk_context(self, call):
        body = self.first + "雨" * (CHUNK - len(self.first)) + self.second
        self.assertEqual("".join(s for _, s in pieces(body)), body)
        self.save(first=body)
        call.side_effect = [reply(item(self.first)), reply(item(self.first))]
        with self.assertRaisesRegex(ValueError, "片段提取失败"):
            archive(self.db, model="test")
        self.assertFalse(self.db.notes())

        def respond(chat, model, port):
            materials = json.loads(chat[1]["content"])
            if materials["source"].startswith(self.first):
                return reply(item(self.first))
            return reply(item(self.second, needs=[materials["prior"][0]["id"]]))
        call.side_effect = respond
        archive(self.db, model="test", limit=1)
        self.assertEqual(len(review(self.db)["links"]), 1)

    @patch("novel_agent.reading.call_local")
    def test_no_stale_response_after_concurrent_edit(self, call):
        def answer(*args):
            with Ledger(self.path) as writer:
                writer.propose(dict(book=writer.book, notes=[dict(
                    id="manual", doc="one", layer="fact", text="独立记录", quote=self.first)]))
            return reply(item(self.first))
        call.side_effect = answer
        with self.assertRaisesRegex(ValueError, "资料已变化"):
            archive(self.db, model="test")
        self.assertEqual(list(self.db.notes()), ["manual"])
        self.assertFalse(self.db.has_archive())

    @patch("novel_agent.reading.call_local")
    def test_empty_is_explicit_and_switch_failure_does_not_drop_results(self, call):
        archive(self.db)
        old = review(self.db)
        call.return_value = "bad"
        with self.assertRaises(ValueError):
            archive(self.db, model="test")
        self.assertEqual(review(self.db), old)
        call.return_value = reply()
        res = archive(self.db, model="test")
        self.assertTrue(all(r["warnings"] for r in res["processed"]))
        self.assertFalse(review(self.db)["notes"])
        self.assertTrue(all(r["status"] == "superseded" for r in self.db.notes().values()))

    @patch("novel_agent.reading.call_local")
    def test_changing_the_engine_back_after_one_chapter_reads_the_tail(self, call):
        archive(self.db)
        call.return_value = reply()
        archive(self.db, model="test", limit=1)
        archive(self.db, limit=1)
        self.assertEqual(archive(self.db)["queue"], ["two"])
        self.assertEqual(review(self.db)["counts"], {"pending": 2})

    @patch("novel_agent.reading.call_local")
    def test_earlier_ruling_only_and_block_denied_descendants(self, call):
        self.db.propose(dict(book=self.db.book, notes=[
            dict(id="past", doc="one", layer="fact", text="被拒", quote=self.first),
            dict(id="later", doc="two", layer="fact", text="待纠正", quote=self.second)]))
        self.db.decide(["past"], "reject")
        self.db.decide(["later"], "accept")
        self.db.decide(["later"], "correct", text="后章专属", reason="请留意")
        call.side_effect = [reply(item(self.first, text="被拒"),
                                  item(self.first,id="n2", text="依赖被拒项", needs=["n1"])), reply()]
        archive(self.db, model="test")
        self.assertFalse(review(self.db)["notes"])
        self.assertNotIn("后章专属", str(call.call_args_list[0]))
        self.assertIn("后章专属", str(call.call_args_list[1]))
