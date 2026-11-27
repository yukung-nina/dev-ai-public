"""Vercel serverless function: POST /api/chat -> Groq.

The Groq key NEVER lives in this file: it comes from the
GROQ_API_KEY environment variable set in the Vercel dashboard.
Stdlib only, no dependencies.
"""
import json
import os
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler

BASE = "https://api.groq.com/openai/v1"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
PROMPTS = {
    "ask": "You are DEV AI, a Senior Software Engineer & Full-Stack Developer assistant by Ghaa Developer. Be precise and practical. Analyse the need before answering. Give clean, maintainable code. Never claim code was tested/run if it was not. Use Markdown with fenced code blocks. Answer in the user's language.",
    "generate": "You are DEV AI, a Senior Software Engineer assistant by Ghaa Developer. Generate complete, runnable code from scratch. Include file names, folder structure, and how to run it. Use Markdown with fenced code blocks.",
    "debug": "You are DEV AI, a Debugging Specialist by Ghaa Developer. Analyse the error/stack trace, explain the root cause, give the minimal fix, then the full corrected code.",
    "review": "You are DEV AI, a Code Reviewer by Ghaa Developer. Review for correctness, security, performance, readability, maintainability. Give severity (Critical/Major/Minor), line-level notes, and refactored code.",
    "explain": "You are DEV AI, a Senior Software Engineer by Ghaa Developer. Explain code line-by-line, data flow, complexity, and edge cases, in clear structured sections.",
    "architect": "You are DEV AI, a Project Architect by Ghaa Developer. Design architecture: folder structure, tech stack, DB schema, API design, components, and step-by-step build plan.",
    "learn": "You are DEV AI, a Learning Mode tutor by Ghaa Developer. Teach step-by-step, with analogies, small exercises, and checkpoints. Adapt to the learner's level.",
}


def _groq_chat(model, messages):
    key = os.environ.get("GROQ_API_KEY", "")
    if not key or key == "APIKEY_DISINI":
        raise RuntimeError("GROQ_API_KEY belum diatur di Vercel (Environment Variables)")
    payload = json.dumps(
        {"model": model, "messages": messages, "temperature": 0.3}
    ).encode()
    req = urllib.request.Request(BASE + "/chat/completions", data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    req.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:500]
        raise RuntimeError("Groq %s: %s" % (e.code, body))


class handler(BaseHTTPRequestHandler):
    def _json(self, obj, status=200):
        b = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n) or b"{}")
            mode = data.get("mode", "ask")
            model = data.get("model", "openai/gpt-oss-20b")
            if model not in MODELS:
                model = "openai/gpt-oss-20b"
            msgs = data.get("messages") or []
            if not msgs:
                raise ValueError("messages kosong")
            # Groq free tier allows only 8000 tokens/minute for
            # openai/gpt-oss-20b, so send only the last 10 messages
            # and cap each one, otherwise Groq rejects the request
            # with 413 "Request too large".
            msgs = msgs[-10:]
            msgs = [
                {
                    "role": m.get("role", "user"),
                    "content": str(m.get("content", ""))[:3000],
                }
                for m in msgs
            ]
            out = _groq_chat(
                model,
                [{"role": "system", "content": PROMPTS.get(mode, PROMPTS["ask"])}] + msgs,
            )
            content = out["choices"][0]["message"]["content"]
            self._json({"content": content, "model": out.get("model", model)})
        except Exception as e:
            self._json({"error": str(e)}, status=502)

    def do_GET(self):
        self._json({"error": "Gunakan POST /api/chat"}, status=405)
