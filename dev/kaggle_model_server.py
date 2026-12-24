#!/usr/bin/env python3
"""Serve a free local model from a Kaggle GPU notebook for PLE dev runs.

Route (all $0): Ollama on the Kaggle T4(s) -> this script's stdlib
auth proxy (Bearer key required; Ollama itself has no auth) ->
Cloudflare quick tunnel -> GitHub Actions kit check / eval/run.py
with --model-base-url https://<tunnel>/v1.

Models:
  primary (vision):  qwen3-vl:8b-instruct   --context 32768
  second  (text):    gpt-oss:20b            --context 16384

The key comes from the MODEL_API_KEY environment variable (set it
from Kaggle Secrets in the notebook; the same value goes into the
GitHub Actions secret MODEL_API_KEY). It is never printed or written
to a file by this script. Stop the notebook session as soon as the
Actions run finishes -- GPU quota burns while it idles.

Usage in a Kaggle notebook (GPU accelerator, internet on):
  from kaggle_secrets import UserSecretsClient
  import os
  os.environ["MODEL_API_KEY"] = UserSecretsClient().get_secret("MODEL_API_KEY")
  !python kaggle_model_server.py --model qwen3-vl:8b-instruct --context 32768
"""
import argparse
import hmac
import http.client
import http.server
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

MAX_BODY = 64 * 1024 * 1024
TUNNEL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def authorized(header_value, expected):
    """True iff the Authorization header carries exactly our key."""
    if not expected or not header_value:
        return False
    prefix = "Bearer "
    if not header_value.startswith(prefix):
        return False
    return hmac.compare_digest(header_value[len(prefix):].strip(), expected)


def make_proxy_handler(upstream_port, expected_key):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep notebook output clean
            pass

        def _handle(self):
            if not authorized(self.headers.get("Authorization"), expected_key):
                body = b'{"error":"unauthorized"}'
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                self.send_error(413)
                return
            payload = self.rfile.read(length) if length else None
            headers = {k: v for k, v in self.headers.items()
                       if k.lower() not in ("host", "authorization",
                                            "content-length", "connection")}
            headers["Host"] = f"localhost:{upstream_port}"
            conn = http.client.HTTPConnection("127.0.0.1", upstream_port,
                                              timeout=1800)
            try:
                conn.request(self.command, self.path, body=payload,
                             headers=headers)
                resp = conn.getresponse()
                self.send_response(resp.status)
                for k, v in resp.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection",
                                         "content-length"):
                        self.send_header(k, v)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while True:
                    chunk = resp.read1(65536) if hasattr(resp, "read1") \
                        else resp.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(b"%X\r\n" % len(chunk) + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                conn.close()

        do_GET = _handle
        do_POST = _handle

    return Handler


def wait_http(url, timeout_s=180):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(2)
    return False


def smoke(proxy_port, model, key):
    """Unauth must 401; authed streamed + non-streamed tool calls must parse."""
    base = f"http://127.0.0.1:{proxy_port}/v1"
    try:
        urllib.request.urlopen(base + "/models", timeout=10)
        print("SMOKE FAIL: unauthenticated /v1/models was not rejected")
        return False
    except urllib.error.HTTPError as e:
        if e.code != 401:
            print(f"SMOKE FAIL: unauthenticated request gave {e.code}, want 401")
            return False
    tool = {"type": "function", "function": {
        "name": "bash",
        "parameters": {"type": "object",
                       "properties": {"command": {"type": "string"}},
                       "required": ["command"]}}}
    for stream in (True, False):
        body = json.dumps({
            "model": model, "stream": stream,
            "messages": [{"role": "user",
                          "content": "List the files in /app using the bash tool."}],
            "tools": [tool]}).encode()
        req = urllib.request.Request(
            base + "/chat/completions", data=body, method="POST",
            headers={"Authorization": f"Bearer {key}",
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            text = r.read().decode("utf-8", "replace")
        if '"bash"' not in text:
            print(f"SMOKE FAIL: stream={stream} reply has no bash tool call:")
            print(text[:1000])
            return False
        print(f"smoke ok: stream={stream} tool call parsed")
    return True


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", default="qwen3-vl:8b-instruct")
    p.add_argument("--context", type=int, default=32768)
    p.add_argument("--ollama-port", type=int, default=11434)
    p.add_argument("--proxy-port", type=int, default=8090)
    p.add_argument("--dry-run", action="store_true",
                   help="print the plan and exit (no installs, no server)")
    args = p.parse_args(argv)

    key = os.environ.get("MODEL_API_KEY", "")
    if args.dry_run:
        print(f"plan: ollama serve (context={args.context}, parallel=1) "
              f"-> pull {args.model} -> auth proxy :{args.proxy_port} "
              f"-> cloudflared quick tunnel -> smoke tool calls")
        print("MODEL_API_KEY present:", bool(key))
        return 0
    if len(key) < 16:
        print("Set MODEL_API_KEY (>=16 chars) from Kaggle Secrets first; "
              "the same value must be the GitHub Actions secret.")
        return 2
    if not shutil.which("ollama"):
        print("Ollama not found. In the notebook run:\n"
              "  !apt-get update -qq && apt-get install -y -qq zstd\n"
              "  !curl -fsSL https://ollama.com/install.sh | sh\n"
              "then re-run this script.")
        return 2

    env = dict(os.environ,
               OLLAMA_CONTEXT_LENGTH=str(args.context),
               OLLAMA_NUM_PARALLEL="1",
               OLLAMA_KEEP_ALIVE="-1",
               OLLAMA_HOST=f"127.0.0.1:{args.ollama_port}")
    ollama = subprocess.Popen(["ollama", "serve"], env=env,
                              stdout=open("ollama.log", "ab"),
                              stderr=subprocess.STDOUT)
    try:
        if not wait_http(f"http://127.0.0.1:{args.ollama_port}/api/tags"):
            print("Ollama did not come up; see ollama.log")
            return 1
        print(f"pulling {args.model} (first time takes a while)...")
        subprocess.run(["ollama", "pull", args.model], env=env, check=True)

        server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", args.proxy_port),
            make_proxy_handler(args.ollama_port, key))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"auth proxy on 127.0.0.1:{args.proxy_port}")

        if not smoke(args.proxy_port, args.model, key):
            return 1

        cf = shutil.which("cloudflared") or "./cloudflared"
        if not pathlib.Path(cf).exists():
            print("downloading cloudflared...")
            urllib.request.urlretrieve(
                "https://github.com/cloudflare/cloudflared/releases/"
                "latest/download/cloudflared-linux-amd64", "./cloudflared")
            os.chmod("./cloudflared", 0o755)
            cf = "./cloudflared"
        tunnel = subprocess.Popen(
            [cf, "tunnel", "--url", f"http://127.0.0.1:{args.proxy_port}",
             "--no-autoupdate"],
            stdout=open("cloudflared.log", "ab"), stderr=subprocess.STDOUT)
        url = None
        for _ in range(60):
            time.sleep(2)
            log = pathlib.Path("cloudflared.log").read_text(errors="replace") \
                if pathlib.Path("cloudflared.log").exists() else ""
            m = TUNNEL_RE.search(log)
            if m:
                url = m.group(0)
                break
        if not url:
            print("tunnel URL not found; see cloudflared.log")
            tunnel.terminate()
            return 1
        print("\n=== READY ===")
        print(f"model_base_url for GitHub Actions: {url}/v1")
        print(f"model for GitHub Actions:          {args.model}")
        print("Dispatch ple-kit-check first, then ple-eval. "
              "Keep this notebook running; stop it when done.")
        while True:
            time.sleep(300)
            print("still serving", args.model, time.strftime("%H:%M:%S"))
    except KeyboardInterrupt:
        print("stopping")
    finally:
        ollama.terminate()
    return 0


if __name__ == "__main__":
    sys.exit(main())
