import json
import unittest
from unittest.mock import patch

from novel_agent.assistant import call_local, extract, prepare
from novel_agent.demo import FIXTURE
from novel_agent.ledger import Ledger, read_object


class AssistantTest(unittest.TestCase):
    def setUp(self):
        self.book = Ledger()
        self.addCleanup(self.book.db.close)
        self.book.sync(FIXTURE / "first.json", apply=True)
        self.good = dict(id="bulb", layer="fact", text="只有一盏灯亮着。",
                         quote="对面的西楼只亮着一盏灯", needs=[])

    @patch("novel_agent.assistant.call_local")
    def test_extraction_never_promotes(self, llm):
        llm.return_value = json.dumps({"notes": [self.good]})
        self.assertEqual(extract(self.book, "air-2", "demo"), ["bulb"])
        self.assertEqual(self.book.brief("air-4", "author")["records"], [])
        self.assertNotIn("听广播才知道", str(llm.call_args))
        self.book.decide(["bulb"], "accept")
        self.assertEqual(len(self.book.brief("air-4", "author")["records"]), 1)

    @patch("novel_agent.assistant.call_local")
    def test_malformed_and_invented_sources_are_rejected(self, llm):
        for raw in ["bad", "[]", "{}", '{"notes":[null]}'] + [
            json.dumps({"notes": [dict(self.good, **kw)]}) for kw in
            [{"doc": "air-3"}, {"quote": "编造的证据"}, {"status": "accepted"}, {"needs": ["bogus"]}]]:
            llm.return_value = raw
            with self.assertRaises(ValueError):
                extract(self.book, "air-2", "demo")
            self.assertFalse(self.book.notes())

    @patch("novel_agent.assistant.call_local")
    def test_changed_during_call(self, llm):
        def change(*args):
            self.book.sync(FIXTURE / "revised.json", apply=True)
            return json.dumps({"notes": [self.good]})
        llm.side_effect = change
        with self.assertRaisesRegex(ValueError, "变动"):
            extract(self.book, "air-2", "demo")
        self.assertFalse(self.book.notes())

    def test_hidden_ruling_not_sent(self):
        ids = self.book.propose(read_object(FIXTURE / "notes.json"))
        self.book.decide(ids, "accept")
        self.book.decide(["names"], "correct", text="未公开的设定", reason="私人安排")
        with self.assertRaises(ValueError):
            prepare(self.book, "air-1", "author", "reader", "评价")
        chat = prepare(self.book, "air-1", "reader", "reader", "评价")
        self.assertNotIn("私人安排", str(chat))
        self.assertNotIn("电话簿", str(chat))
        self.assertNotIn("西楼", str(chat))

    def test_stale_claims_only_in_author_audit(self):
        ids = self.book.propose(read_object(FIXTURE / "notes.json"))
        self.book.decide(ids, "accept")
        self.book.sync(FIXTURE / "revised.json", apply=True)
        audit = prepare(self.book, "air-4", "author", "audit", "帮我看看")
        self.assertIn("听众可以从广播", str(audit))
        self.assertNotIn("听众可以从广播", str(prepare(self.book, "air-4", "author", "draft", "接写")))
        self.assertNotIn("听众可以从广播", str(prepare(self.book, "air-4", "reader", "audit", "疑点")))
        self.assertNotIn("普通听众", str(audit))
        with self.assertRaises(ValueError):
            prepare(self.book, "idea-5", "author", "draft", "写", excerpt=True)

    @patch("novel_agent.assistant.http.client.HTTPConnection")
    def test_single_loopback_request_without_retry_or_redirect(self, transport):
        response = transport.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = b'{"choices":[{"message":{"content":"OK"}}]}'
        self.assertEqual(call_local([], "demo"), "OK")
        transport.assert_called_once_with("127.0.0.1", 1234, timeout=120)
        self.assertEqual(transport.return_value.request.call_args.args, ("POST", "/v1/chat/completions"))
        response.status = 302
        with self.assertRaisesRegex(ValueError, "HTTP 302"):
            call_local([], "demo")
        self.assertEqual(transport.return_value.request.call_count, 2)
