"""Tests for role prompts + 400-proof request shaping."""

import unittest

from engtools.effort import effort_for_role
from engtools.gemini_shape import (normalize_level, retry_delay,
                                   shape_gemini_request,
                                   shape_openai_request)
from engtools.roles import (planner_user, system_prompt, verifier_user,
                            worker_user)
from engtools.verifier import parse_verdict

ROLES = ("planner", "extractor", "worker", "worker_hard", "verifier",
         "wrapup")


class TestRoles(unittest.TestCase):
    def test_every_effort_role_has_a_prompt(self):
        for role in ROLES:
            self.assertIn("ROLE:", system_prompt(role))
            self.assertIn(effort_for_role(role),
                          ("LOW", "MEDIUM", "HIGH", "XHIGH"))

    def test_prompts_are_static_and_distinct(self):
        prompts = [system_prompt(r) for r in ROLES]
        self.assertEqual(len(set(prompts)), len(ROLES))
        self.assertEqual(system_prompt("planner"), system_prompt(" Planner "))

    def test_unknown_role_gets_worker_prompt(self):
        self.assertEqual(system_prompt("mystery"), system_prompt("worker"))

    def test_verifier_prompt_matches_parser(self):
        prompt = system_prompt("verifier")
        self.assertIn("VERDICT: PASS", prompt)
        self.assertIn("- FAIL:", prompt)
        self.assertTrue(parse_verdict("VERDICT: PASS").passed)
        self.assertFalse(
            parse_verdict("VERDICT: FAIL\n- FAIL: missing file").passed)

    def test_user_builders_carry_task_not_prompt(self):
        self.assertIn("build a bridge",
                      planner_user("build a bridge", "a.pdf"))
        self.assertIn("out/report.md",
                      worker_user("step 1", "| c |", ["out/report.md"]))
        msg = verifier_user("task", "| c |", "deliverable text")
        self.assertIn("deliverable text", msg)
        self.assertNotIn("ROLE:", msg)


class TestShape(unittest.TestCase):
    def test_xhigh_only_for_verified_models(self):
        self.assertEqual(normalize_level("XHIGH", "google-cloud/gemini-4-neon"),
                         "xhigh")
        self.assertEqual(normalize_level("max", "gemini-4-hydrogen"), "xhigh")
        self.assertEqual(normalize_level("XHIGH", "gemini-4-argon"), "high")
        self.assertEqual(normalize_level("max", "gemini-4-carbon"), "high")
        self.assertEqual(normalize_level("bogus", "gemini-4-neon"), "high")
        self.assertEqual(normalize_level("low", "gemini-4-neon"), "low")

    def test_gemini_shape_strips_budget_and_hosted_tools(self):
        req = {
            "contents": [{"parts": [{"text": "hi"}]}],
            "generationConfig": {
                "thinkingConfig": {"thinkingBudget": 0},
                "maxOutputTokens": 999_999,
            },
            "tools": [{"googleSearch": {}}, {"urlContext": {}},
                      {"functionDeclarations": [{"name": "inspect"}]}],
        }
        shaped = shape_gemini_request(req, "gemini-4-neon", "XHIGH")
        gen = shaped["generationConfig"]
        self.assertEqual(gen["thinkingConfig"], {"thinkingLevel": "XHIGH"})
        self.assertEqual(gen["maxOutputTokens"], 65_536)
        self.assertEqual(shaped["tools"],
                         [{"functionDeclarations": [{"name": "inspect"}]}])
        # Input untouched.
        self.assertIn("thinkingBudget",
                      req["generationConfig"]["thinkingConfig"])

    def test_gemini_shape_argon_caps_at_high(self):
        shaped = shape_gemini_request({}, "gemini-4-argon", "XHIGH")
        self.assertEqual(
            shaped["generationConfig"]["thinkingConfig"]["thinkingLevel"],
            "HIGH")

    def test_openai_shape_caps_xhigh_and_strips_hosted(self):
        req = {
            "messages": [], "thinking": {"budget_tokens": 100},
            "web_search_options": {}, "max_tokens": 200_000,
            "tools": [{"type": "web_search"},
                      {"type": "function", "function": {"name": "f"}}],
        }
        shaped = shape_openai_request(req, "gemini-4-neon", "XHIGH")
        self.assertEqual(shaped["reasoning_effort"], "high")
        self.assertNotIn("thinking", shaped)
        self.assertNotIn("web_search_options", shaped)
        self.assertEqual(shaped["max_tokens"], 65_536)
        self.assertEqual(len(shaped["tools"]), 1)

    def test_retry_policy(self):
        self.assertIsNone(retry_delay(400, 0))
        self.assertIsNone(retry_delay(404, 0))
        self.assertEqual(retry_delay(429, 0), 1.0)
        self.assertEqual(retry_delay(503, 3), 8.0)
        self.assertEqual(retry_delay(None, 10), 60.0)


if __name__ == "__main__":
    unittest.main()
