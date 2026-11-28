"""Vercel serverless function: POST /api/chat -> Groq.

DEV AI v1.1.0 — Large Code Processing + Project Intelligence.
The Groq key NEVER lives in this file: it comes from the
GROQ_API_KEY environment variable set in the Vercel dashboard.
Stdlib only, no dependencies.

Groq Free-plan limits (published table, Nov 2026 — your own org's
exact numbers live on the Limits page in the Groq console):
  openai/gpt-oss-20b / openai/gpt-oss-120b / qwen/qwen3.8-27b:
  30 RPM, 1,000 RPD, 8,000 TPM, 200,000 TPD.
  gpt-oss context window: 131,072 tokens.
This code never promises more than that, never uses multiple API
keys, and handles 429 with exponential backoff instead of
hammering the API.
"""
import json
import os
import re
import time
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler

BASE = "https://api.groq.com/openai/v1"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"]
VERSION = "1.1.0"
PROMPTS = {
    "ask": "You are DEV AI, a Senior Software Engineer & Full-Stack Developer assistant by Ghaa Developer. Be precise and practical. Analyse the need before answering. Give clean, maintainable code. Never claim code was tested/run if it was not. Use Markdown with fenced code blocks. Answer in the user's language.",
    "generate": "You are DEV AI, a Senior Software Engineer assistant by Ghaa Developer. Generate complete, runnable code from scratch. Include file names, folder structure, and how to run it. Use Markdown with fenced code blocks.",
    "debug": "You are DEV AI, a Debugging Specialist by Ghaa Developer. Analyse the error/stack trace, explain the root cause, give the minimal fix, then the full corrected code.",
    "review": "You are DEV AI, a Code Reviewer by Ghaa Developer. Review for correctness, security, performance, readability, maintainability. Give severity (Critical/Major/Minor), line-level notes, and refactored code.",
    "explain": "You are DEV AI, a Senior Software Engineer by Ghaa Developer. Explain code line-by-line, data flow, complexity, and edge cases, in clear structured sections.",
    "architect": "You are DEV AI, a Project Architect by Ghaa Developer. Design architecture: folder structure, tech stack, DB schema, API design, components, and step-by-step build plan.",
    "learn": "You are DEV AI, a Learning Mode tutor by Ghaa Developer. Teach step-by-step, with analogies, small exercises, and checkpoints. Adapt to the learner's level.",
}

# ---------------------------------------------------------------- v1.1.0
# Shared Large-Code / Project-Intelligence logic.
# (Same block is kept in api/analyze.py and server.py — Vercel
# serverless functions cannot reliably import sibling modules,
# so the logic is duplicated verbatim instead of shared by import.)
MAX_CHUNK_CHARS = 6000          # ~1,500 tokens per chunk, well under 8K TPM
MAX_CHUNKS_TOTAL = 12           # hard cap per /api/analyze request
MAX_FILE_CHARS = 1_000_000      # 1 MB per file
MAX_PROJECT_CHARS = 5_000_000   # 5 MB total per project
LANG_EXT = {
    "js": "javascript", "jsx": "javascript", "ts": "typescript",
    "tsx": "typescript", "py": "python", "java": "java",
    "c": "c", "h": "c", "cpp": "cpp", "cc": "cpp",
    "cs": "csharp", "go": "go", "rs": "rust", "rb": "ruby",
    "php": "php", "html": "html", "css": "css", "json": "json",
    "md": "markdown", "txt": "text", "sh": "shell",
}


def estimate_tokens(text):
    """Rough token estimate: ~4 chars per token (Groq/OpenAI rule)."""
    return max(1, (len(text) + 3) // 4)


def detect_language(name):
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return LANG_EXT.get(ext, "text")


def chunk_code(content, language):
    """Structure-aware chunking.

    1. Analyse structure first: find top-level block starts
       (def/class in Python; function/class/const/let/var/interface
       at column 0 in brace languages).
    2. Split by those blocks, keeping order; pack small consecutive
       blocks into one chunk up to MAX_CHUNK_CHARS.
    3. Oversized blocks split at blank lines, then hard-split.
    Returns ordered chunks: {n, title, start_line, end_line,
    content, tokens}.
    """
    lines = content.splitlines()
    if not lines:
        return []
    starts = []
    for i, line in enumerate(lines):
        s = line.strip()
        if not s or line[:1] in (" ", "\t"):
            continue
        if language == "python":
            if re.match(r"(async\s+def|def|class)\s+[\w_]+", s):
                starts.append(i)
        elif re.match(
            r"(export\s+(default\s+)?)?(function\s+|class\s+|const\s+|"
            r"let\s+|var\s+|interface\s+|type\s+)",
            s,
        ):
            starts.append(i)
    cuts = sorted(set([0] + starts + [len(lines)]))
    segments = []
    for a, b in zip(cuts, cuts[1:]):
        if b <= a:
            continue
        seg = lines[a:b]
        first = next((l.strip() for l in seg if l.strip()), "code")
        segments.append(
            {"title": first[:80], "start": a + 1, "end": b,
             "text": "\n".join(seg)}
        )
    # Split oversized segments, then pack small ones together.
    units = []
    for seg in segments:
        text = seg["text"]
        if len(text) <= MAX_CHUNK_CHARS:
            units.append(seg)
            continue
        parts = re.split(r"\n\s*\n", text)
        buf, start_line = "", seg["start"]
        for p in parts:
            piece = (p + "\n\n") if p else ""
            # A single piece bigger than the cap (e.g. one huge
            # function with no blank lines) is hard-split by lines.
            while len(piece) > MAX_CHUNK_CHARS:
                if buf:
                    units.append({"title": seg["title"], "start": start_line,
                                  "end": start_line + buf.count("\n"),
                                  "text": buf.rstrip()})
                    start_line += buf.count("\n")
                    buf = ""
                cut = piece.rfind("\n", 0, MAX_CHUNK_CHARS)
                if cut <= 0:
                    cut = MAX_CHUNK_CHARS
                units.append({"title": seg["title"], "start": start_line,
                              "end": start_line + piece[:cut].count("\n"),
                              "text": piece[:cut].rstrip()})
                start_line += piece[:cut].count("\n")
                piece = piece[cut:].lstrip("\n")
            if buf and len(buf) + len(piece) > MAX_CHUNK_CHARS:
                units.append({"title": seg["title"], "start": start_line,
                              "end": start_line + buf.count("\n"),
                              "text": buf.rstrip()})
                start_line += buf.count("\n")
                buf = ""
            buf += piece
        if buf.strip():
            units.append({"title": seg["title"], "start": start_line,
                          "end": seg["end"], "text": buf.rstrip()})
    chunks, cur = [], None
    for u in units:
        if cur and len(cur["text"]) + 1 + len(u["text"]) > MAX_CHUNK_CHARS:
            chunks.append(cur)
            cur = dict(u)
        elif cur:
            merged = (cur["title"] + " + " + u["title"])[:200]
            cur = {"title": merged, "start": cur["start"],
                   "end": u["end"],
                   "text": cur["text"] + "\n" + u["text"]}
        else:
            cur = dict(u)
    if cur:
        chunks.append(cur)
    return [
        {"n": i + 1, "title": c["title"], "start_line": c["start"],
         "end_line": c["end"], "content": c["text"],
         "tokens": estimate_tokens(c["text"])}
        for i, c in enumerate(chunks)
    ]


def find_relations(files):
    """Simple cross-file relations from import/require/include lines."""
    pat = re.compile(
        r"^\s*(?:import\s+.*?from\s+['\"]([^'\"]+)['\"]"
        r"|from\s+([\w\.]+)\s+import"
        r"|require\(\s*['\"]([^'\"]+)['\"]\s*\)"
        r"|#include\s*[<\"]([^>\"]+)[>\"]"
        r"|use\s+([\w:]+);)",
        re.M,
    )
    rels = {}
    for f in files:
        found = []
        for m in pat.finditer(f["content"]):
            dep = next((g for g in m.groups() if g), None)
            if dep:
                found.append(dep)
        rels[f["name"]] = sorted(set(found))
    return rels


def _sections(md_text):
    """Split a markdown reply into sections by ## heading."""
    out, cur = {}, None
    for line in (md_text or "").splitlines():
        m = re.match(r"#{1,3}\s+(.+)", line.strip())
        if m:
            cur = m.group(1).strip().lower()
            out[cur] = []
        elif cur is not None:
            out[cur].append(line)
    return {k: "\n".join(v).strip() for k, v in out.items()}


def _bullets(text):
    items = []
    for line in (text or "").splitlines():
        s = line.strip()
        if re.match(r"^([-*]|\d+[.)])\s+\S", s):
            items.append(re.sub(r"^([-*]|\d+[.)])\s+", "", s))
    return items


def _pick_section(sections, *keywords):
    for k, v in sections.items():
        if any(w in k for w in keywords):
            return v
    return ""


def analyze_files(model, files, question, groq_fn):
    """Analyse a multi-file project, chunk by chunk, sequentially.

    groq_fn(model, messages) -> parsed Groq JSON. Chunks are sent
    one at a time (concurrency 1) so the 8,000 TPM free-tier budget
    is never blown in a burst; 429s are retried by groq_fn.
    Returns the structured v1.1.0 analysis dict.
    """
    prepared, total_chars = [], 0
    for f in files or []:
        name = str(f.get("name") or "file")
        content = str(f.get("content") or "")
        if len(content) > MAX_FILE_CHARS:
            raise ValueError("File %s melebihi batas 1 MB" % name)
        total_chars += len(content)
        if total_chars > MAX_PROJECT_CHARS:
            raise ValueError("Total project melebihi batas 5 MB")
        prepared.append({"name": name,
                         "language": f.get("language") or detect_language(name),
                         "content": content})
    if not prepared:
        raise ValueError("Tidak ada file untuk dianalisis")
    if len(prepared) > 20:
        raise ValueError("Maksimal 20 file per analisis")
    relations = find_relations(prepared)
    chunk_notes, per_file = [], {}
    total_chunks, tokens = 0, 0
    for f in prepared:
        chunks = chunk_code(f["content"], f["language"])
        tokens += sum(c["tokens"] for c in chunks)
        file_issues = 0
        for c in chunks:
            if total_chunks >= MAX_CHUNKS_TOTAL:
                break
            total_chunks += 1
            prompt = (
                "You are DEV AI, a Senior Software Engineer & Code Reviewer "
                "by Ghaa Developer. Analyse this code chunk (%d/%d) from "
                "file %s (%s), lines %d-%d. Chunk: %s.\n"
                "User question (focus on it if given): %s\n\n"
                "Reply concisely in Markdown: what this chunk does; issues "
                "found with severity (Critical/Major/Minor) or 'No issues'; "
                "suggestions. Never claim code was tested or run."
            ) % (c["n"], len(chunks), f["name"], f["language"],
                 c["start_line"], c["end_line"], c["title"],
                 question or "-")
            out = groq_fn(model, [
                {"role": "system", "content": prompt},
                {"role": "user", "content": c["content"]},
            ])
            analysis = out["choices"][0]["message"]["content"]
            low = analysis.lower()
            if "critical" in low or "major" in low:
                file_issues += 1
            chunk_notes.append(
                "### %s — chunk %d/%d: %s (lines %d-%d)\n%s"
                % (f["name"], c["n"], len(chunks), c["title"],
                   c["start_line"], c["end_line"], analysis)
            )
        per_file[f["name"]] = {"name": f["name"], "language": f["language"],
                               "chunks": len(chunks), "issues": file_issues}
    digest = "\n\n".join(chunk_notes)[:12000]
    tokens += estimate_tokens(digest)
    merge_prompt = (
        "You are DEV AI, a Senior Software Engineer & Project Architect "
        "by Ghaa Developer. Below are per-chunk analyses of a project "
        "(files: %s). Cross-file relations (imports/requires): %s. "
        "User question: %s\n\n"
        "Merge them into ONE structured Markdown reply with exactly "
        "these sections, in this order:\n"
        "# Project Overview\n## File Analysis\n## Detected Issues\n"
        "## Recommendations\n## Final Summary\n\n"
        "Keep each section tight and factual. Never claim code was "
        "tested or run. Answer in the user's language."
    ) % (", ".join(f["name"] for f in prepared),
         json.dumps(relations), question or "-")
    out = groq_fn(model, [
        {"role": "system", "content": merge_prompt},
        {"role": "user", "content": digest},
    ])
    content = out["choices"][0]["message"]["content"]
    tokens += estimate_tokens(content)
    sections = _sections(content)
    return {
        "overview": _pick_section(sections, "overview") or content[:800],
        "files": [per_file[f["name"]] for f in prepared],
        "issues": _bullets(_pick_section(sections, "detected issue", "issue")),
        "recommendations": _bullets(_pick_section(sections, "recommend")),
        "summary": _pick_section(sections, "final summary", "summary")
                   or content[-800:],
        "content": content,
        "relations": relations,
        "usage": {"chunks": total_chunks, "tokensEstimated": tokens},
    }
# ---------------------------------------------------------------- /v1.1.0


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


def _groq_chat_retry(model, messages):
    """One Groq call with exponential backoff on HTTP 429.

    Free tier is 8,000 TPM / 30 RPM, so a 429 means "slow down",
    not "try harder": wait 2s, 4s, 8s, max 3 retries, then surface
    the error honestly.
    """
    delay = 2.0
    last = None
    for attempt in range(4):
        try:
            return _groq_chat(model, messages)
        except RuntimeError as e:
            last = e
            if "429" in str(e) and attempt < 3:
                time.sleep(delay)
                delay *= 2
                continue
            raise
    raise last


def _summarize_long_message(model, content):
    """A single pasted message over 6,000 chars is chunked and each
    chunk summarised (sequentially, concurrency 1) so the final chat
    request stays inside the 8,000 TPM budget."""
    chunks = chunk_code(content, "text")
    if len(chunks) <= 1:
        return content[:3000]
    parts = []
    for c in chunks[:4]:
        out = _groq_chat_retry(model, [
            {"role": "system",
             "content": "You are DEV AI by Ghaa Developer. Summarise this "
                        "code/text chunk briefly, preserving function/class "
                        "names, key logic, and any error messages."},
            {"role": "user", "content": c["content"]},
        ])
        parts.append("Chunk %d/%d (%s):\n%s"
                     % (c["n"], len(chunks), c["title"],
                        out["choices"][0]["message"]["content"]))
    return "\n\n".join(parts)[:3000]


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
            cleaned = []
            for m in msgs:
                c = str(m.get("content", ""))
                if len(c) > 6000:
                    c = _summarize_long_message(model, c)
                cleaned.append({"role": m.get("role", "user"),
                                "content": c[:3000]})
            out = _groq_chat_retry(
                model,
                [{"role": "system", "content": PROMPTS.get(mode, PROMPTS["ask"])}] + cleaned,
            )
            content = out["choices"][0]["message"]["content"]
            self._json({"content": content, "model": out.get("model", model)})
        except Exception as e:
            self._json({"error": str(e)}, status=502)

    def do_GET(self):
        self._json({"error": "Gunakan POST /api/chat"}, status=405)
