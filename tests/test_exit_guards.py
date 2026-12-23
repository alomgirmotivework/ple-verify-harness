"""Exit-guard tests: agent must end done, never nonzero (ple-eval #2)."""

import asyncio
import os
import sys
import types
import unittest

_openai = types.ModuleType("openai")


class _Err(Exception):
    pass


_openai.OpenAIError = _Err
_openai.APIError = _Err
_openai.APIStatusError = _Err
_openai.AsyncOpenAI = lambda **kw: object()
sys.modules.setdefault("openai", _openai)
_tb = types.ModuleType("taskbridge")


class _Cancelled(Exception):
    pass


class _TaskError(Exception):
    pass


_tb.MCPClient = object
_tb.Session = object
_tb.TaskError = _TaskError
_tb.Cancelled = _Cancelled
_tb.run = lambda solve: None
_tb.positive_int = lambda v, d, cap: min(int(v or d), cap)
_tb.time_share = lambda left, n: left / n
sys.modules.setdefault("taskbridge", _tb)
if not hasattr(sys.modules["taskbridge"], "Cancelled"):
    sys.modules["taskbridge"].Cancelled = _Cancelled

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import serve  # noqa: E402


class FakeSession:
    def __init__(self, final=""):
        self.final_message = final
        self.workdir = "/work"
        self.files = {}
        self.logs = []

    async def log(self, msg):
        self.logs.append(msg)

    async def read_file(self, path):
        if path not in self.files:
            raise FileNotFoundError(path)
        return self.files[path]

    async def write_file(self, path, content, append=False):
        self.files[path] = content.encode() if isinstance(content, str) else content
        return len(self.files[path])


def make_agent(final=""):
    agent = serve.Agent.__new__(serve.Agent)
    agent.session = FakeSession(final)
    agent.deliverables = []
    return agent


class TestExitGuards(unittest.TestCase):
    def test_run_returns_fallback_on_error(self):
        agent = make_agent()

        async def boom():
            raise RuntimeError("tunnel died")

        agent._run_inner = boom
        out = asyncio.run(agent.run())
        self.assertIn("deliverable", out)

    def test_run_preserves_final_message_on_error(self):
        agent = make_agent(final="done summary")

        async def boom():
            raise ConnectionError("model gone")

        agent._run_inner = boom
        self.assertEqual(asyncio.run(agent.run()), "done summary")

    def test_run_propagates_cancellation(self):
        agent = make_agent()

        async def cancelled():
            raise serve.taskbridge.Cancelled()

        agent._run_inner = cancelled
        with self.assertRaises(serve.taskbridge.Cancelled):
            asyncio.run(agent.run())

    def test_early_skeletons_create_missing_only(self):
        agent = make_agent()
        agent.deliverables = ["report.md", "calc.xlsx"]
        agent.session.files["/work/report.md"] = b"real work"
        asyncio.run(agent.write_early_skeletons())
        self.assertEqual(agent.session.files["/work/report.md"], b"real work")
        self.assertIn("/work/calc.xlsx", agent.session.files)
        self.assertTrue(agent.session.files["/work/calc.xlsx"])


if __name__ == "__main__":
    unittest.main()


class TestDeliverableExportShape(unittest.TestCase):
    """ple-eval #3: absolute submission.zip deliverable was missed."""

    def test_extract_absolute_zip_first(self):
        from engtools.checklist import extract_deliverables
        got = extract_deliverables(
            "Inputs in data.xlsx. Write the package to "
            "/filesystem/blind/output/submission.zip and see "
            "https://example.com/files/notes.pdf"
        )
        self.assertEqual(got[0], "/filesystem/blind/output/submission.zip")
        self.assertNotIn("notes.pdf", " ".join(got))

    def test_zip_skeleton_is_real_zip_and_written(self):
        import io, zipfile
        agent = make_agent()
        agent.deliverables = ["/work/output/submission.zip"]
        asyncio.run(agent.write_early_skeletons())
        data = agent.session.files["/work/output/submission.zip"]
        self.assertEqual(zipfile.ZipFile(io.BytesIO(data)).namelist(),
                         ["README.md"])
        # usable export shape: file exists non-empty; check flags draft
        problems = serve.check_deliverable_bytes(
            "/work/output/submission.zip", data)
        self.assertTrue(any("skeleton" in p for p in problems))

    def test_done_gate_blocks_missing_deliverable(self):
        agent = make_agent()
        agent.deliverables = ["/work/output/submission.zip"]
        agent.verify_loop = None
        agent.finish_margin = 180
        agent.session.time_left = lambda: 10000
        fix = asyncio.run(agent.verify_before_done("all done"))
        self.assertIn("Not done yet", fix)
        # bounded: after 2 rounds it lets the run finish
        asyncio.run(agent.verify_before_done("all done"))
        self.assertIsNone(asyncio.run(agent.verify_before_done("all done")))
