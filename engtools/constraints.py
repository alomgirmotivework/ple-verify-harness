"""Hard-constraint register and gate (pure stdlib, original code).

Research basis (Days 8/10): only ~41% of graded items pass every hard
constraint, and the objective term is all-or-nothing behind that gate.
So the harness records each hard constraint as data (clause + limit +
computed value), blocks `done` on any hard fail or missing value, and
only then spends effort optimising. Generic: keyed on comparator and
values supplied by the agent, never on task identity.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

_COMPARATORS = {"<=", "<", ">=", ">", "==", "!="}


@dataclass
class Constraint:
    """One checkable requirement. ``value=None`` means not yet computed."""

    id: str
    description: str
    comparator: str  # one of _COMPARATORS, read as: value <comparator> limit
    limit: float
    value: float | None = None
    unit: str = ""
    clause: str = ""  # source clause / table reference, itself graded
    hard: bool = True
    tolerance: float = 0.0  # absolute tolerance, applied in the safe direction

    def __post_init__(self) -> None:
        if self.comparator not in _COMPARATORS:
            raise ValueError(f"unknown comparator {self.comparator!r}")
        if self.tolerance < 0:
            raise ValueError("tolerance must be >= 0")

    @property
    def status(self) -> str:
        """'pass', 'fail', or 'unknown' (value missing / non-finite)."""
        if self.value is None or not math.isfinite(self.value):
            return "unknown"
        v, lim, tol = self.value, self.limit, self.tolerance
        ok = {
            "<=": v <= lim + tol,
            "<": v < lim + tol,
            ">=": v >= lim - tol,
            ">": v > lim - tol,
            "==": abs(v - lim) <= tol,
            "!=": abs(v - lim) > tol,
        }[self.comparator]
        return "pass" if ok else "fail"

    @property
    def margin(self) -> float | None:
        """Signed headroom in the passing direction; None if unknown."""
        if self.value is None or not math.isfinite(self.value):
            return None
        if self.comparator in ("<=", "<"):
            return self.limit - self.value
        if self.comparator in (">=", ">"):
            return self.value - self.limit
        return -abs(self.value - self.limit)


@dataclass
class GateDecision:
    allowed: bool
    blocking: list[Constraint] = field(default_factory=list)  # hard fail/unknown
    soft_failures: list[Constraint] = field(default_factory=list)

    @property
    def reason(self) -> str:
        if self.allowed:
            return "all hard constraints pass; optimisation/done allowed"
        parts = [f"{c.id}={c.status}" for c in self.blocking]
        return "blocked by hard constraints: " + ", ".join(parts)


def gate(constraints: list[Constraint]) -> GateDecision:
    """Block done/optimisation while any hard constraint fails or is unknown.

    An empty register also blocks: no register means the agent never
    enumerated the requirements, which is exactly the preventable-zero
    shape the gate exists to catch. Callers that genuinely have no
    numeric constraints must record that explicitly elsewhere.
    """
    if not constraints:
        return GateDecision(False, [], [])
    blocking = [c for c in constraints if c.hard and c.status != "pass"]
    soft = [c for c in constraints if not c.hard and c.status == "fail"]
    return GateDecision(not blocking, blocking, soft)


def register_markdown(constraints: list[Constraint]) -> str:
    """Judge-first register table: verdict, then per-item rows with units."""
    decision = gate(constraints)
    verdict = "PASS" if decision.allowed else "FAIL"
    lines = [
        f"Verdict: {verdict} — {decision.reason}",
        "",
        "| ID | Requirement | Clause | Limit | Value | Unit | Margin | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in constraints:
        value = "not computed" if c.value is None else f"{c.value:g}"
        margin = "—" if c.margin is None else f"{c.margin:g}"
        lines.append(
            f"| {c.id} | {c.description} | {c.clause or '—'} "
            f"| {c.comparator} {c.limit:g} | {value} | {c.unit or '—'} "
            f"| {margin} | {c.status} |"
        )
    return "\n".join(lines) + "\n"
