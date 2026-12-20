"""Sequential independent verifier loop (pure logic, model-agnostic).

One verifier pass at a time, fresh context, judging only the deliverable
against the constraint register — never the worker's reasoning. At most
MAX_FIX_ROUNDS fix rounds and a hard token cap, so verification cannot
eat the budget that optimisation needs. The harness supplies the model
call; this module owns verdict parsing and stop decisions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

MAX_FIX_ROUNDS = 2
DEFAULT_TOKEN_CAP = 60_000


@dataclass
class Verdict:
    passed: bool
    failures: list[str] = field(default_factory=list)
    raw: str = ""


def parse_verdict(text: str) -> Verdict:
    """Parse 'VERDICT: PASS|FAIL' plus '- FAIL: ...' lines. Unparseable = FAIL."""
    m = re.search(r"VERDICT:\s*(PASS|FAIL)", text, re.I)
    failures = [f.strip() for f in re.findall(r"-\s*FAIL:\s*(.+)", text)]
    if m is None:
        return Verdict(False, failures or ["verdict unparseable"], text)
    passed = m.group(1).upper() == "PASS" and not failures
    return Verdict(passed, failures, text)


@dataclass
class VerifyLoop:
    token_cap: int = DEFAULT_TOKEN_CAP
    max_rounds: int = MAX_FIX_ROUNDS
    rounds_used: int = 0
    tokens_used: int = 0
    history: list[Verdict] = field(default_factory=list)

    def record(self, verdict: Verdict, tokens: int) -> str:
        """Return next action: 'done' | 'fix' | 'stop_budget' | 'stop_rounds'."""
        self.history.append(verdict)
        self.tokens_used += max(tokens, 0)
        if verdict.passed:
            return "done"
        if self.tokens_used >= self.token_cap:
            return "stop_budget"
        if self.rounds_used >= self.max_rounds:
            return "stop_rounds"
        self.rounds_used += 1
        return "fix"

    def fix_instruction(self) -> str:
        last = self.history[-1] if self.history else Verdict(False)
        lines = [f"- {f}" for f in last.failures] or ["- (no specifics given)"]
        return (
            "Independent verification FAILED. Fix ONLY these items, then "
            "re-verify; do not rewrite passing parts:\n" + "\n".join(lines)
        )
