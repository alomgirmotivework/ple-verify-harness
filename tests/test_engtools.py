import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engtools import effort_for_role, verify_deliverables


class TestEffort(unittest.TestCase):
    def test_xhigh_only_for_hard_worker(self):
        self.assertEqual(effort_for_role("worker_hard"), "XHIGH")
        for role in ("planner", "extractor", "worker", "verifier", "wrapup", "unknown"):
            self.assertNotEqual(effort_for_role(role), "XHIGH")


class TestVerify(unittest.TestCase):
    def test_good_missing_empty_and_binary(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "report.md").write_text("Verdict: PASS\nFlow = 12.5 L/s\n")
            (root / "empty.txt").write_text("")
            (root / "model.bin").write_bytes(b"\x00\x01")
            results = {r.path: r for r in verify_deliverables(
                ["report.md", "empty.txt", "model.bin", "nope.pdf"], root)}
            self.assertTrue(results["report.md"].ok)
            self.assertFalse(results["empty.txt"].ok)
            self.assertFalse(results["model.bin"].ok)
            self.assertFalse(results["nope.pdf"].ok)


if __name__ == "__main__":
    unittest.main()
