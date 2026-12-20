"""Effort routing by role (Day 9: XHIGH only for hard steps; it costs ~+72%).

Native Gemini API thinkingLevel values. Unknown roles default to HIGH,
never XHIGH, so a new role cannot silently blow the cost budget.
"""

_ROLE_EFFORT = {
    "planner": "MEDIUM",
    "extractor": "MEDIUM",
    "worker": "HIGH",
    "worker_hard": "XHIGH",
    "verifier": "HIGH",
    "wrapup": "LOW",
}


def effort_for_role(role: str) -> str:
    return _ROLE_EFFORT.get(role.strip().lower(), "HIGH")
