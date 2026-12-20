# ple-verify-harness

Agent harness for Google - Agent Harness on Physical-Engineering's Last Exam (PLE).

Stage 2 model: `google-cloud/gemini-4-neon` (declared in `submission.yaml`; Google supplies the
evaluation key). Dev artifacts are generated with the identical harness code against a free/local
open-weight model served behind an OpenAI-compatible endpoint; the model switch is documented in
the Kaggle Writeup. Local dev scores do not extrapolate to Neon/Stage 2.

Design: custom tool-calling loop (based on the Apache-2.0 `custom-openai` sample, headers retained)
+ plan/verify roles, serve-side engineering verification tools (`engtools/`), hard-constraint gate
before optimisation, sequential token-capped verification, cache-stable prefix, effort routing,
zero-avoidance deliverable checks. No task-ID branching, no hard-coded answers.

Licence: Apache-2.0 (see LICENSE).

## Layout

- `submission.yaml` — entry declaration (Neon), install/serve commands
- `serve.py` — agent loop + engtools integration (plan-verify protocol,
  `inspect_file` / `deliverable_skeleton` / `verify_deliverables` /
  `constraint_gate` tools, sequential verifier before done, Gemini effort
  routing + 400-proof request shaping, usage tracking, 12k tool clipping)
- `taskbridge.py` — serve protocol (Apache-2.0 sample, untouched)
- `engtools/` — original pure-stdlib verification layer, no extra deps
- `tests/` — 31 unit + integration tests
- `artifacts/` — dev artifacts exported by `eval/run.py` only, never
  hand-edited (local model documented in the Writeup)
- `requirements.txt` — pinned `openai`, `websockets`

No paid API was used to build or test this entry ($0 model spend).

## Tests

```bash
uv run --with pytest python -m pytest tests -q
python -m py_compile serve.py taskbridge.py engtools/*.py
```
