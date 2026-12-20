"""Token/cost accounting and tool-output clipping (pure stdlib).

Cost is ranked (Day 9): tokens at list prices including cached reads,
thinking billed as output. The harness records usage on every call,
keeps a wrap-up reserve so it can always finish with a summary, and
clips tool outputs hard (spill to file) to protect the cache-stable
prefix. Prices are configurable; defaults are the Neon list prices
recorded in research Day 10, per 1M tokens — verify before relying
on them for anything except relative comparisons.
"""

from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_PRICES_PER_1M = {
    "input": 3.00,
    "cache_read": 0.15,
    "output": 15.00,  # includes thinking tokens
}


@dataclass
class Usage:
    input_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def add(self, input_tokens: int, cache_read_tokens: int, output_tokens: int) -> None:
        for name, value in (
            ("input_tokens", input_tokens),
            ("cache_read_tokens", cache_read_tokens),
            ("output_tokens", output_tokens),
        ):
            if value < 0:
                raise ValueError(f"{name} must be >= 0")
        self.input_tokens += input_tokens
        self.cache_read_tokens += cache_read_tokens
        self.output_tokens += output_tokens
        self.calls += 1

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.cache_read_tokens + self.output_tokens

    @property
    def cache_hit_ratio(self) -> float:
        denom = self.input_tokens + self.cache_read_tokens
        return self.cache_read_tokens / denom if denom else 0.0

    def cost_usd(self, prices: dict[str, float] | None = None) -> float:
        p = {**DEFAULT_PRICES_PER_1M, **(prices or {})}
        return (
            self.input_tokens * p["input"]
            + self.cache_read_tokens * p["cache_read"]
            + self.output_tokens * p["output"]
        ) / 1_000_000


@dataclass
class Budget:
    """Hard token cap with a protected wrap-up reserve."""

    token_cap: int
    wrapup_reserve: int = 20_000
    usage: Usage = field(default_factory=Usage)

    def __post_init__(self) -> None:
        if self.token_cap <= 0 or not (0 <= self.wrapup_reserve < self.token_cap):
            raise ValueError("need 0 <= wrapup_reserve < token_cap")

    @property
    def remaining(self) -> int:
        return self.token_cap - self.usage.total_tokens

    @property
    def must_wrap_up(self) -> bool:
        """True once only the reserve is left: stop work, write summary."""
        return self.remaining <= self.wrapup_reserve

    def can_afford(self, estimated_tokens: int) -> bool:
        """True if a step fits without eating the wrap-up reserve."""
        return estimated_tokens <= self.remaining - self.wrapup_reserve


def clip_tool_output(text: str, max_chars: int = 12_000, spill_path: str | None = None) -> str:
    """Clip a tool result for the context window, noting where the rest is.

    Keeps head and tail (errors and summaries usually live at the ends).
    The caller writes the full text to ``spill_path`` in the workspace.
    """
    if max_chars < 200:
        raise ValueError("max_chars too small to be useful")
    if len(text) <= max_chars:
        return text
    head = max_chars * 2 // 3
    tail = max_chars - head
    note = f"\n[... clipped {len(text) - max_chars} chars"
    note += f"; full output at {spill_path} ...]\n" if spill_path else " ...]\n"
    return text[:head] + note + text[-tail:]
