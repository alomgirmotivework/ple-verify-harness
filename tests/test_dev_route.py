import importlib.util
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "dev" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


prepare = load("prepare_local_entry")
summarize_mod = load("summarize_results")
server = load("kaggle_model_server")

SUBMISSION = """name: ple-verify-harness
model_api: google-cloud/gemini-4-neon
install: >-
  uv venv --python 3.12 /opt/harness/venv
serve: /opt/harness/venv/bin/python {src}/serve.py
env:
  COMPACT_AT_TOKENS: "150000"
  PLE_VERIFY: "1"
"""


def test_transform_switches_model_and_caps():
    out = prepare.transform(SUBMISSION, "qwen3-vl:8b-instruct", 18000, 6000)
    assert "model_api: openai-compatible/qwen3-vl:8b-instruct" in out
    assert "model_base_url: https://llm.example.org/v1" in out
    assert 'COMPACT_AT_TOKENS: "18000"' in out
    assert 'MAX_OUTPUT_TOKENS: "6000"' in out
    assert 'PLE_VERIFY: "1"' in out
    assert "gemini-4-neon" not in out


def test_transform_rejects_unsafe_model():
    for bad in ["a b", "../x", "x;rm", ""]:
        try:
            prepare.transform(SUBMISSION, bad, 18000, 6000)
        except ValueError:
            pass
        else:
            raise AssertionError(f"accepted unsafe model {bad!r}")


def test_summarize_is_sanitized():
    data = {"model": "m", "tasks": [
        {"task_id": "a", "normalized_score": 0.5, "status": "measured",
         "prompt": "secret task text"},
        {"task_id": "b", "score": 0.0, "status": "unmeasured"}]}
    s = summarize_mod.summarize(data)
    assert s["mean_score"] == 0.25
    assert s["tasks_scored"] == 2
    assert "secret" not in str(s)


def test_proxy_auth():
    assert server.authorized("Bearer abc123", "abc123")
    assert not server.authorized("Bearer abc124", "abc123")
    assert not server.authorized("abc123", "abc123")
    assert not server.authorized(None, "abc123")
    assert not server.authorized("Bearer abc123", "")
