#!/usr/bin/env python3
"""DEV AI public server. Groq key NEVER in this file: it comes from the
Secure Vault via the custom.groq surrogate (authd swaps it in on egress).
Serves the chat UI and proxies /api/chat to Groq (openai/gpt-oss-20b)."""
import json, sys, urllib.request, urllib.error
# On Render the Groq key comes from the GROQ_API_KEY env var, so the
# Muse Secure Vault surrogate is only needed locally in Muse. Make the
# import optional so the server still starts on Render, where that
# module does not exist.
try:
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    from dynamic_credentials import add_surrogate_to_request
except Exception:
    def add_surrogate_to_request(req, *a, **kw):
        raise RuntimeError("GROQ_API_KEY is not set on this server")
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import os
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "public"))

BASE = "https://api.groq.com/openai/v1"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
PROMPTS = {
 "ask": "You are DEV AI, a Senior Software Engineer & Full-Stack Developer assistant by Ghaa Developer. Be precise and practical. Analyse the need before answering. Give clean, maintainable code. Never claim code was tested/run if it was not. Use Markdown with fenced code blocks. Answer in the user's language.",
 "generate": "You are DEV AI, a Senior Software Engineer assistant by Ghaa Developer. Generate complete, runnable code from scratch. Include file names, folder structure, and how to run it. Use Markdown with fenced code blocks.",
 "debug": "You are DEV AI, a Debugging Specialist by Ghaa Developer. Analyse the error/stack trace, explain the root cause, give the minimal fix, then the full corrected code.",
 "review": "You are DEV AI, a Code Reviewer by Ghaa Developer. Review for correctness, security, performance, readability, maintainability. Give severity (Critical/Major/Minor), line-level notes, and refactored code.",
 "explain": "You are DEV AI, a Senior Software Engineer by Ghaa Developer. Explain code line-by-line, data flow, complexity, and edge cases, in clear structured sections.",
 "architect": "You are DEV AI, a Project Architect by Ghaa Developer. Design architecture: folder structure, tech stack, DB schema, API design, components, and step-by-step build plan.",
 "learn": "You are DEV AI, a Learning Mode tutor by Ghaa Developer. Teach step-by-step, with analogies, small exercises, and checkpoints. Adapt to the learner's level.",
}
MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]

def groq_chat(model, messages):
    payload = json.dumps({"model": model, "messages": messages, "temperature": 0.3}).encode()
    req = urllib.request.Request(BASE + "/chat/completions", data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("User-Agent", UA)
    req.add_header("Accept", "application/json")
    import os as _os
    _key = _os.environ.get("GROQ_API_KEY", "")
    if _key and _key != "APIKEY_DISINI":
        req.add_header("Authorization", f"Bearer {_key}")
    else:
        add_surrogate_to_request(req, "custom.groq", allowed_hosts=["api.groq.com"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:500]
        raise RuntimeError(f"Groq {e.code}: {body}")

class H(SimpleHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path == "/api/status":
            self._json({"configured": True, "provider": "Groq", "model": "openai/gpt-oss-20b", "models": MODELS, "engine": "Groq live"})
        elif self.path in ("/", "/index.html"):
            self.path = "/index.html"
            super().do_GET()
        else:
            super().do_GET()
    def do_POST(self):
        if self.path != "/api/chat":
            self.send_error(404); return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(n) or b"{}")
            mode = data.get("mode", "ask")
            model = data.get("model", "openai/gpt-oss-20b")
            if model not in MODELS: model = "openai/gpt-oss-20b"
            msgs = data.get("messages") or []
            if not msgs: raise ValueError("messages kosong")
            out = groq_chat(model, [{"role": "system", "content": PROMPTS.get(mode, PROMPTS["ask"])}] + msgs)
            content = out["choices"][0]["message"]["content"]
            self._json({"content": content, "model": out.get("model", model)})
        except Exception as e:
            self._json({"error": str(e)}, status=502)
    def _json(self, obj, status=200):
        b = json.dumps(obj).encode()
        self.send_response(status); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "3000"))
    print(f"DEV AI public server on http://localhost:{port} (Groq live via Secure Vault)", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), H).serve_forever()
