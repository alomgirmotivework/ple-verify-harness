"""Integration tests for engtools wiring into serve.py (mocked deps)."""

import os
import sys
import types
import unittest
from unittest import mock

# Mock heavy/protocol deps before importing serve.
_openai = types.ModuleType("openai")


class _Err(Exception):
    pass


_openai.OpenAIError = _Err
_openai.APIError = _Err
_openai.APIStatusError = _Err
_openai.AsyncOpenAI = lambda **kw: object()
sys.modules.setdefault("openai", _openai)
_tb = types.ModuleType("taskbridge")


class _MCPClient:
    pass


class _Session:
    pass


class _TaskError(Exception):
    pass


_tb.MCPClient = _MCPClient
_tb.Session = _Session
_tb.TaskError = _TaskError
_tb.run = lambda solve: None
_tb.positive_int = lambda v, d, cap: min(int(v or d), cap)
_tb.time_share = lambda left, n: left / n
sys.modules.setdefault("taskbridge", _tb)

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import serve  # noqa: E402


class TestHelpers(unittest.TestCase):
    def test_eng_tools_registered(self):
        names = [t["function"]["name"] for t in serve.ENG_TOOLS]
        self.assertEqual(
            names,
            ["inspect_file", "deliverable_skeleton",
             "verify_deliverables", "constraint_gate"],
        )

    def test_effort_routing_gemini_only(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(
                serve.effort_level_for("planner", "gemini-4-neon"), "medium")
            self.assertEqual(
                serve.effort_level_for("worker_hard", "gemini-4-neon"),
                "xhigh")
            self.assertEqual(
                serve.effort_level_for("wrapup", "gemini-4-neon"), "low")
            self.assertIsNone(
                serve.effort_level_for("worker", "gpt-oss-20b"))
        with mock.patch.dict(os.environ, {"REASONING_EFFORT": "high"}):
            self.assertEqual(
                serve.effort_level_for("worker_hard", "gemini-4-neon"),
                "high")

    def test_shape_caps_xhigh_on_openai_route(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            kw = {"model": "gemini-4-neon", "reasoning_effort": "xhigh",
                  "thinkingBudget": 0, "max_completion_tokens": 999999,
                  "tools": [{"type": "function"},
                            {"type": "web_search"}]}
            out = serve.shape_chat_kwargs(kw, "gemini-4-neon",
                                          "worker_hard")
            self.assertEqual(out["reasoning_effort"], "high")
            self.assertNotIn("thinkingBudget", out)
            self.assertEqual(out["max_completion_tokens"], 65536)
            self.assertEqual(out["tools"], [{"type": "function"}])
            # non-Gemini untouched
            kw2 = {"model": "gpt-oss-20b", "reasoning_effort": "high"}
            self.assertEqual(
                serve.shape_chat_kwargs(kw2, "gpt-oss-20b", "worker"), kw2)

    def test_parse_constraints_and_gate(self):
        cs = serve.parse_constraints(
            '[{"id":"c1","comparator":"<=","limit":10,"value":8,'
            '"unit":"kN","clause":"ASCE 7"}]')
        self.assertEqual(cs[0].status, "pass")
        with self.assertRaises(Exception):
            serve.parse_constraints('{"not":"a list"}')

    def test_check_deliverable_bytes(self):
        self.assertEqual(
            serve.check_deliverable_bytes("r.md", b"Verdict: 42 kN"), [])
        self.assertTrue(serve.check_deliverable_bytes("r.md", None))
        self.assertTrue(serve.check_deliverable_bytes("r.md", b""))
        self.assertTrue(
            serve.check_deliverable_bytes("r.bin", b"123"))
        self.assertTrue(serve.check_deliverable_bytes(
            "r.md", b"DRAFT - not yet computed 0"))

    def test_deliverable_excerpt(self):
        import io as _io
        import zipfile as _zf
        self.assertIn("Verdict: 42", serve.deliverable_excerpt(
            "r.md", b"Verdict: 42 kN"))
        self.assertIn("missing", serve.deliverable_excerpt("r.md", None))
        buf = _io.BytesIO()
        with _zf.ZipFile(buf, "w") as z:
            z.writestr("schedule.csv", "cable,size\nC1,25\n")
            z.writestr("model.ifc", b"binary")
        ex = serve.deliverable_excerpt("submission.zip", buf.getvalue())
        self.assertIn("schedule.csv", ex)
        self.assertIn("C1,25", ex)
        self.assertIn("binary deliverable",
                      serve.deliverable_excerpt("m.ifc", b"\x00\x01"))
        long_ex = serve.deliverable_excerpt("r.md", b"x" * 9000)
        self.assertLess(len(long_ex), 4500)

    def test_checklist_note(self):
        self.assertEqual(serve.checklist_note([]), "")
        note = serve.checklist_note(["out/report.md"])
        self.assertIn("out/report.md", note)
        self.assertIn("skeleton", note)


if __name__ == "__main__":
    unittest.main()


class _FakeSession:
    workdir = "/work"
    instruction = "Write out/report.md"
    final_message = ""
    mcp_servers = []
    limits = {}

    def __init__(self):
        self.files = {"out/report.md": b"Verdict: 42 kN"}
        self.logs = []

    def time_left(self):
        return 3600

    async def log(self, msg):
        self.logs.append(msg)

    async def read_file(self, path):
        rel = path.replace("/work/", "")
        if rel not in self.files:
            raise FileNotFoundError(rel)
        return self.files[rel]


class TestAgentTools(unittest.TestCase):
    def _agent(self):
        import asyncio  # noqa: F401
        agent = serve.Agent.__new__(serve.Agent)
        agent.session = _FakeSession()
        agent.tools = list(serve.TOOLS) + list(serve.ENG_TOOLS)
        agent.mcp = {}
        agent.messages = []
        agent.register_md = ""
        agent.deliverables = ["out/report.md"]
        agent.verify_loop = serve.VerifyLoop()
        agent.finish_margin = 180
        return agent

    def test_gate_verify_skeleton_tools(self):
        import asyncio
        agent = self._agent()
        out = asyncio.run(agent.run_tool(
            "constraint_gate",
            {"constraints_json":
             '[{"id":"c1","comparator":"<=","limit":10,"value":8}]'}))
        self.assertIn("GATE PASS", out)
        self.assertIn("c1", agent.register_md)
        out = asyncio.run(agent.run_tool(
            "verify_deliverables", {"paths": ["out/report.md", "x.md"]}))
        self.assertIn("PASS out/report.md", out)
        self.assertIn("FAIL x.md", out)
        out = asyncio.run(agent.run_tool(
            "deliverable_skeleton", {"path": "out/new.md"}))
        self.assertIn("DRAFT", out)
        out = asyncio.run(agent.run_tool(
            "inspect_file", {"path": "out/report.md"}))
        self.assertIn('"bytes"', out)

    def test_verify_before_done_fix_then_pass(self):
        import asyncio
        agent = self._agent()
        replies = iter([
            types.SimpleNamespace(
                text="VERDICT: FAIL\n- FAIL: missing unit", usage=None),
            types.SimpleNamespace(text="VERDICT: PASS", usage=None),
        ])

        async def fake_complete(**kw):
            return next(replies)

        agent.complete = fake_complete
        fix = asyncio.run(agent.verify_before_done("done 42"))
        self.assertIn("missing unit", fix)
        self.assertIsNone(asyncio.run(agent.verify_before_done("done 42 kN")))
