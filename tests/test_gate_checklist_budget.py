import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engtools import (
    Budget,
    Constraint,
    Usage,
    clip_tool_output,
    extract_deliverables,
    gate,
    register_markdown,
    skeleton_for,
)


class TestGate(unittest.TestCase):
    def test_pass_fail_unknown_and_empty(self):
        ok = Constraint("C1", "flow within limit", "<=", 10.0, 8.0, "L/s", "cl.4.2")
        bad = Constraint("C2", "pressure head", ">=", 20.0, 15.0, "m")
        unknown = Constraint("C3", "settlement", "<=", 25.0, None, "mm")
        soft = Constraint("C4", "nice to have", "<=", 1.0, 2.0, hard=False)
        self.assertTrue(gate([ok]).allowed)
        self.assertTrue(gate([ok, soft]).allowed)
        self.assertEqual(gate([ok, soft]).soft_failures, [soft])
        self.assertFalse(gate([ok, bad]).allowed)
        self.assertFalse(gate([ok, unknown]).allowed)  # missing value blocks
        self.assertFalse(gate([]).allowed)  # no register blocks
        self.assertEqual(ok.margin, 2.0)
        self.assertIn("Verdict: FAIL", register_markdown([ok, bad]))
        self.assertIn("not computed", register_markdown([unknown]))

    def test_tolerance_and_bad_comparator(self):
        c = Constraint("C1", "x", "<=", 10.0, 10.05, tolerance=0.1)
        self.assertEqual(c.status, "pass")
        with self.assertRaises(ValueError):
            Constraint("C2", "x", "~=", 1.0, 1.0)


class TestChecklist(unittest.TestCase):
    def test_extract_order_dedupe_and_skeleton(self):
        text = (
            "Write `output/report.md` and results.csv, update output/report.md, "
            "see input drawing.pdf and https://example.com/spec.pdf, ignore model.ifc"
        )
        found = extract_deliverables(text)
        self.assertEqual(found[:2], ["output/report.md", "results.csv"])
        self.assertIn("model.ifc", found)  # binary deliverables are candidates (eval #3)
        self.assertIn("DRAFT", skeleton_for("output/report.md"))
        self.assertIn("0", skeleton_for("results.csv"))


class TestBudget(unittest.TestCase):
    def test_usage_cost_cache_and_reserve(self):
        usage = Usage()
        usage.add(100_000, 900_000, 50_000)
        self.assertAlmostEqual(usage.cache_hit_ratio, 0.9)
        # (100k*3 + 900k*0.15 + 50k*15) / 1M = 0.3 + 0.135 + 0.75
        self.assertAlmostEqual(usage.cost_usd(), 1.185)
        budget = Budget(token_cap=100_000, wrapup_reserve=20_000)
        budget.usage.add(70_000, 0, 5_000)
        self.assertFalse(budget.must_wrap_up)
        self.assertTrue(budget.can_afford(5_000))
        self.assertFalse(budget.can_afford(6_000))  # would eat the reserve
        budget.usage.add(10_000, 0, 0)
        self.assertTrue(budget.must_wrap_up)

    def test_clip(self):
        text = "a" * 500 + "MIDDLE" + "b" * 500
        clipped = clip_tool_output(text, max_chars=300, spill_path="spill/log.txt")
        self.assertLess(len(clipped), len(text))
        self.assertIn("spill/log.txt", clipped)
        self.assertEqual(clip_tool_output("short"), "short")


if __name__ == "__main__":
    unittest.main()
