"""Vercel serverless function: GET /api/status -> Groq status.

Reports configured=true only when GROQ_API_KEY is actually set
as a Vercel environment variable. Stdlib only.
"""
import json
import os
from http.server import BaseHTTPRequestHandler

MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
VERSION = "1.1.0"


class handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        key = os.environ.get("GROQ_API_KEY", "")
        configured = bool(key) and key != "APIKEY_DISINI"
        obj = {
            "configured": configured,
            "provider": "Groq",
            "model": "openai/gpt-oss-20b",
            "models": MODELS,
            "version": VERSION,
            "engine": "Groq live" if configured else "Groq belum dikonfigurasi",
        }
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
