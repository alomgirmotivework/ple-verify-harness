"""400-proof per-model request shaping (pure stdlib, no network).

Invalid requests count against the score, so every request is shaped
before it is sent (docs/models.md + Days 5-6 research):

- Effort is a level, never a token budget: `thinkingBudget` (even 0)
  returns 400 on Gemini 4. Strip it wherever it appears.
- Neon/Hydrogen accept thinkingLevel XHIGH, reachable only via the
  native Gemini API; the OpenAI-compatible gateway maps xhigh/max down
  to high. Argon accepts low/medium/high only and reasons LESS at MAX
  than at high, so MAX/XHIGH are capped to high for Argon and for any
  model not known to accept XHIGH.
- Provider-hosted tools (Google Search, URL context, hosted code
  execution, web_search_options, hosted file/code tools) return 400 on
  google-cloud models. Strip them; only function tools that run inside
  the task container survive.
- Output is clamped to the 65,536-token cap of the Gemini 4 family
  (1,048,576-token unified context).
- Retry policy: 429 / 5xx / timeouts retry with backoff; a 400 is
  never retried unchanged.
"""

from __future__ import annotations

import copy

MAX_OUTPUT_TOKENS = 65_536
_LEVELS = ("low", "medium", "high", "xhigh")
# Models verified (Days 5-6) to accept XHIGH via native thinkingLevel.
_XHIGH_MODELS = ("gemini-4-neon", "gemini-4-hydrogen")
# Gemini hosted-tool keys that 400 on google-cloud models.
_HOSTED_TOOL_KEYS = ("googleSearch", "google_search", "urlContext",
                     "url_context", "codeExecution", "code_execution")
# OpenAI-route hosted tool types / fields that 400 on google-cloud models.
_HOSTED_OPENAI_TYPES = ("web_search", "web_search_preview", "file_search",
                        "code_interpreter", "computer_use", "mcp")


def _model_id(model: str) -> str:
    return model.strip().lower().rsplit("/", 1)[-1]


def normalize_level(level: str, model: str) -> str:
    """Map any requested effort to a level the model actually accepts.

    Unknown levels default to high (the gateway default), never xhigh,
    so a typo cannot silently raise cost. max/xhigh cap to high unless
    the model is verified to accept XHIGH.
    """
    lvl = level.strip().lower()
    if lvl == "max":
        lvl = "xhigh"
    if lvl not in _LEVELS:
        return "high"
    if lvl == "xhigh" and _model_id(model) not in _XHIGH_MODELS:
        return "high"
    return lvl


def shape_gemini_request(request: dict, model: str, role_level: str) -> dict:
    """Return a copy of a native Gemini generateContent request, shaped.

    Sets generationConfig.thinkingConfig.thinkingLevel from the role
    level, removes any thinkingBudget, strips hosted tools, and clamps
    maxOutputTokens. The input dict is not mutated.
    """
    req = copy.deepcopy(request)
    gen = req.setdefault("generationConfig", {})
    thinking = gen.setdefault("thinkingConfig", {})
    thinking.pop("thinkingBudget", None)
    thinking["thinkingLevel"] = normalize_level(role_level, model).upper()
    if "maxOutputTokens" in gen:
        gen["maxOutputTokens"] = max(
            1, min(int(gen["maxOutputTokens"]), MAX_OUTPUT_TOKENS))
    tools = req.get("tools")
    if isinstance(tools, list):
        kept = []
        for tool in tools:
            if isinstance(tool, dict):
                tool = {k: v for k, v in tool.items()
                        if k not in _HOSTED_TOOL_KEYS}
                if not tool:
                    continue
            kept.append(tool)
        if kept:
            req["tools"] = kept
        else:
            req.pop("tools", None)
    return req


def shape_openai_request(request: dict, model: str, role_level: str) -> dict:
    """Return a copy of an OpenAI Chat Completions request, shaped.

    The gateway maps xhigh/max down to high on this route, so send high
    directly. Strips thinking-budget fields, web_search_options, and
    hosted tool types; clamps max_tokens/max_completion_tokens.
    """
    req = copy.deepcopy(request)
    level = normalize_level(role_level, model)
    if level == "xhigh":
        level = "high"  # unreachable at XHIGH on this route (Day 6)
    req["reasoning_effort"] = level
    for key in ("thinking", "thinking_budget", "thinkingBudget",
                "web_search_options"):
        req.pop(key, None)
    for key in ("max_tokens", "max_completion_tokens"):
        if key in req:
            req[key] = max(1, min(int(req[key]), MAX_OUTPUT_TOKENS))
    tools = req.get("tools")
    if isinstance(tools, list):
        kept = [t for t in tools
                if not (isinstance(t, dict)
                        and t.get("type") in _HOSTED_OPENAI_TYPES)]
        if kept:
            req["tools"] = kept
        else:
            req.pop("tools", None)
    return req


def retry_delay(status: int | None, attempt: int) -> float | None:
    """Seconds to wait before retrying, or None to not retry.

    429 and 5xx (and status None = timeout/dropped connection) retry
    with capped exponential backoff; 400 and other 4xx never retry
    unchanged — the request must change first.
    """
    if status is not None and status != 429 and not 500 <= status <= 599:
        return None
    return min(2.0 ** max(attempt, 0), 60.0)
