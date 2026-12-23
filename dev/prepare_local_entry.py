#!/usr/bin/env python3
"""Turn a COPY of this harness into a local-model entry for dev runs.

The submitted entry declares google-cloud/gemini-4-neon. For $0 dev
artifacts we run the identical harness code against a self-served
openai-compatible model (docs/local-models.md in google-research/ple):
only submission.yaml changes -- model_api, a placeholder
model_base_url (the real tunnel URL is passed with --model-base-url),
and smaller compaction/output caps that fit a 16-32K local context.
That switch is documented in the Writeup; never run this on the
checkout you intend to submit.
"""
import argparse
import pathlib
import re
import sys

MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$")


def transform(text, model, compact_at, max_output):
    if not MODEL_RE.match(model) or ".." in model:
        raise ValueError(f"unsafe model name: {model!r}")
    if not (4000 <= compact_at <= 200000):
        raise ValueError("compact_at out of range")
    if not (500 <= max_output <= 65536):
        raise ValueError("max_output out of range")
    lines = text.splitlines()
    out = []
    seen_model = False
    env_updates = {
        "COMPACT_AT_TOKENS": str(compact_at),
        "MAX_OUTPUT_TOKENS": str(max_output),
        # Slow local model: finish with a deliverable, never be killed.
        # ple-eval #2 (22 Dec) ran 2h28m on one task and exited nonzero.
        "PLE_MAX_TURNS": "40",
        "PLE_TIME_BUDGET_SEC": "2700",
    }
    in_env = False
    env_done = set()
    for line in lines:
        if line.startswith("model_api:"):
            if "google-cloud/" not in line and "openai-compatible/" not in line:
                raise ValueError(f"unexpected model_api line: {line!r}")
            out.append(f"model_api: openai-compatible/{model}")
            out.append("model_base_url: https://llm.example.org/v1")
            seen_model = True
            in_env = False
            continue
        if line.startswith("model_base_url:"):
            continue  # replaced above
        if re.match(r"^env:\s*$", line):
            in_env = True
            out.append(line)
            continue
        if in_env:
            m = re.match(r"^(\s+)([A-Z_]+):", line)
            if m and m.group(2) in env_updates:
                key = m.group(2)
                out.append(f'{m.group(1)}{key}: "{env_updates[key]}"')
                env_done.add(key)
                continue
            if line and not line[0].isspace():
                # env block ended; flush any missing keys first
                for key, value in env_updates.items():
                    if key not in env_done:
                        out.append(f'  {key}: "{value}"')
                        env_done.add(key)
                in_env = False
        out.append(line)
    if in_env:
        for key, value in env_updates.items():
            if key not in env_done:
                out.append(f'  {key}: "{value}"')
                env_done.add(key)
    if not seen_model:
        raise ValueError("no model_api line found")
    if "env:" not in text:
        out.append("env:")
        for key, value in env_updates.items():
            out.append(f'  {key}: "{value}"')
    return "\n".join(out) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("entry", help="path to the COPY of the harness to rewrite")
    p.add_argument("--model", required=True,
                   help="served model name, e.g. qwen3-vl:8b-instruct")
    p.add_argument("--compact-at", type=int, default=12000)
    p.add_argument("--max-output", type=int, default=3000)
    args = p.parse_args(argv)
    path = pathlib.Path(args.entry) / "submission.yaml"
    original = path.read_text()
    path.write_text(transform(original, args.model,
                              args.compact_at, args.max_output))
    print(f"local entry ready: model=openai-compatible/{args.model} "
          f"compact_at={args.compact_at} max_output={args.max_output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
