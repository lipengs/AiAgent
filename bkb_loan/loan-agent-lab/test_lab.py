import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from domain import GOLD, Step
from evaluate import evaluate
from lab import Baseline, Model, config, pending, resume, session, start


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.root = Path(tmp.name)
        self.addCleanup(tmp.cleanup)

    def test_all_paths(self):
        rows = evaluate(Baseline())
        self.assertEqual(len(GOLD), len(rows))
        for r in rows:
            self.assertTrue(r["passed"], r["scenario"])

    def test_reopen_and_reject(self):
        with session(self.root) as (hub, g):
            start(hub, g, "r", "closed")
            self.assertEqual(pending(g, "r")["event"], "r:0")
            self.assertEqual(hub.db.execute("select count(*) from reviews").fetchone()[0], 0)
        with session(self.root) as (hub, g):
            resume(g, "r", "r:0", "accept")
            self.assertEqual(pending(g, "r")["stage"], "audit")
            with self.assertRaises(ValueError):
                resume(g, "r", "r:0", "accept")
            resume(g, "r", "r:1", "reject")
            self.assertIsNone(pending(g, "r"))
            self.assertEqual(hub.db.execute("select count(*) from reviews").fetchone()[0], 2)

    def test_replay(self):
        with session(self.root) as (hub, g):
            start(hub, g, "r", "closed")
            s = g.get_state(config("r")).values
            hub.commit(s, "accept")  # simulate interruption after local write
            resume(g, "r", "r:0", "accept")
            self.assertEqual(hub.db.execute("select count(*) from reviews").fetchone()[0], 1)
            with self.assertRaises(ValueError):
                hub.commit(s, "reject")

    def test_separate_cases_and_minimal_read(self):
        with session(self.root) as (hub, g):
            start(hub, g, "a", "optout")
            start(hub, g, "b", "closed")
            self.assertEqual(list(pending(g, "a")["evidence"]), ["promote"])
            with self.assertRaises(PermissionError):
                hub.read("a", 0, "risk")
            self.assertEqual(pending(g, "b")["evidence"]["promote"]["id"], "b:0:promote")
            self.assertEqual(pending(g, "a")["finding"], "stop_contact")

    def assert_blocked(self, planner):
        with session(self.root, planner) as (hub, g):
            start(hub, g, "x", "closed")
            item = pending(g, "x")
            self.assertEqual(item["finding"], "escalate")
            self.assertIn("blocked", item["trace"][-1])
            resume(g, "x", "x:0", "accept")
            self.assertIsNone(pending(g, "x"))

    def test_out_of_scope(self):
        self.assert_blocked(lambda s: Step(kind="read", choice="ledger", evidence=[], note=""))

    def test_missing_evidence(self):
        def fake(s):
            step = Baseline()(s)
            if step.kind == "finish":
                step.evidence = ["nonexistent"]
            return step

        self.assert_blocked(fake)

    def test_optional_tool(self):
        def extra(s):
            if "conversation" in s["facts"] and "prior_contact" not in s["facts"]:
                return Step(kind="read", choice="prior_contact", evidence=[], note="")
            return Baseline()(s)

        with session(self.root, extra) as (hub, g):
            start(hub, g, "x", "closed")
            self.assertIn("prior_contact", pending(g, "x")["evidence"])
            self.assertEqual(pending(g, "x")["finding"], "prepare_intake")

    def test_fake_decision(self):
        self.assert_blocked(
            lambda s: Step(kind="finish", choice="approve_loan", evidence=[], note="bad")
        )

    def test_timeout(self):
        def offline(_):
            raise TimeoutError

        self.assert_blocked(offline)

    def test_malformed_reply(self):
        self.assert_blocked(lambda s: {"data": "ok"})

    def test_local_model_wire_protocol(self):
        """Exercise the LangChain adapter against a loopback stub, not a real LLM."""
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(body)
                tool = body["tools"][0]["function"]["name"]
                args = (
                    {"kind": "read", "choice": "promote", "note": "", "evidence": []}
                    if len(requests) == 1
                    else {
                        "kind": "finish",
                        "choice": "stop_contact",
                        "evidence": ["stub:0:promote"],
                        "note": "客户拒绝联系",
                    }
                )
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": tool, "arguments": json.dumps(args)},
                        }
                    ],
                }
                reply = json.dumps(
                    {
                        "id": "chatcmpl-demo",
                        "object": "chat.completion",
                        "model": "demo-model",
                        "created": 1,
                        "choices": [
                            {"index": 0, "message": message, "finish_reason": "tool_calls"}
                        ],
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/v1"
                with (
                    patch.dict(
                        os.environ,
                        {
                            "LOAN_MODEL": "demo-model",
                            "OPENAI_API_KEY": "test-only",
                            "OPENAI_BASE_URL": url,
                            "OPENAI_API_BASE": url,
                            "NO_PROXY": "127.0.0.1",
                            "LANGSMITH_TRACING": "false",
                            "LANGCHAIN_TRACING_V2": "false",
                        },
                    ),
                    session(self.root, Model()) as (hub, g),
                ):
                    start(hub, g, "stub", "optout", "model")
                    self.assertEqual(pending(g, "stub")["finding"], "stop_contact")
                    self.assertEqual(len(requests), 2)
            finally:
                server.shutdown()
