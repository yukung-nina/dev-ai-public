# DEV AI — Public Deploy v1.1.0 (Large Code Processing + Project Intelligence)

## Cara pakai ZIP ini
1. Download `dev-ai-public.zip` (satu file, semua kode di dalamnya).
2. Upload ZIP / folder ini ke GitHub, atau langsung deploy di Render:
   - Render.com → New → Web Service → pilih repo ini
   - Environment: `python`, Start Command: `python3 server.py`
   - Tambah Environment Variable: `GROQ_API_KEY` = key Groq Anda
   - Deploy → dapat domain gratis `https://dev-ai-xxxx.onrender.com`
3. Tidak perlu salin kode satu per satu — semua sudah di dalam ZIP.

## Yang baru di v1.1.0
- **Large Code Input**: upload file kode (tombol `+ File`, Upload Files, Upload Project) — maks 1 MB/file, 5 MB total project, maks 20 file. Ukuran file, jumlah karakter, dan estimasi token (~4 karakter/token) ditampilkan per file dan total. File di luar daftar ekstensi yang diizinkan (js, ts, jsx, tsx, py, java, c, cpp, h, cs, go, rs, rb, php, html, css, json, md, txt, sh) dan file biner ditolak. Ada indikator progres upload.
- **Smart Code Chunking**: kode dianalisis strukturnya dulu, lalu dipecah per function/class/module/blok logis (brace-aware + indentation-aware untuk Python), dengan nomor chunk dan urutan terjaga. Chunk diproses berurutan (concurrency 1), lalu digabung menjadi satu jawaban terstruktur: Project Overview, File Analysis, Detected Issues, Recommendations, Final Summary.
- **Project Intelligence**: upload banyak file, file tree project di sidebar, deteksi bahasa per file dari ekstensi, deteksi hubungan antarfile (import/require/include), ringkasan konteks project disimpan di browser (localStorage), dan saat bertanya hanya file paling relevan (maks 3, berdasarkan kecocokan kata kunci) yang disertakan sebagai konteks.
- **Groq API Optimization**: estimasi token di UI (Token Usage), HTTP 429 ditangani dengan exponential backoff (2s, 4s, 8s, maks 3 retry), concurrency dibatasi 1 panggilan Groq aktif, riwayat chat tetap dibatasi 10 pesan terakhir @ 3.000 karakter, pesan yang ditempel dan sangat panjang (>6.000 karakter) diringkas per chunk dulu.
- **UI/UX**: Progress bar pemrosesan, status chunk, tombol Batal (AbortController), dan 2 tema di Pengaturan — **Aurora** (default, gelap dengan aksen gradien aurora) dan **Glassmorphism** (panel kaca tembus pandang dengan blur). Responsif di desktop, tablet, dan mobile portrait/landscape.
- **Keamanan**: API key hanya di backend (environment variable), kode yang diupload tidak pernah dieksekusi dan hanya dikirim ke backend Groq yang sudah dikonfigurasi — tidak ke layanan lain.

## Batas Groq (paket Free, tabel resmi Nov 2026 — angka persis akun Anda ada di halaman Limits di konsol Groq)
- `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `qwen/qwen3.8-27b`: **30 RPM, 1.000 RPD, 8.000 TPM, 200.000 TPD**.
- Context window model gpt-oss: **131.072 token**.
- Aplikasi ini tidak menjanjikan limit di luar itu dan tidak mengakali rate limit dengan banyak API key. Kalau kuota harian habis (200.000 token/hari), Groq menjawab 429 sampai jendela berikutnya.

## Endpoint
- `GET /api/status` → `{configured, provider, model, models, version, engine}`
- `POST /api/chat` → `{mode, model, messages}` (kontrak lama, tidak berubah)
- `POST /api/analyze` → `{mode, model, files:[{name, language, content}], question}` → `{overview, files:[{name, language, chunks, issues}], issues, recommendations, summary, content, relations, usage:{chunks, tokensEstimated}}`

## Isi
- `server.py` — server Python (stdlib saja, tanpa install), melayani UI + proxy Groq.
  Di Render memakai `GROQ_API_KEY` dari Environment Variable. Di Muse memakai
  Secure Vault (custom.groq). Melayani `/api/chat` dan `/api/analyze`.
- `public/index.html` — UI DEV AI lengkap: 7 mode, chat, riwayat, copy, regenerate,
  upload project, analisis project, token usage, 2 tema.
- `api/chat.py`, `api/analyze.py`, `api/status.py` — fungsi serverless Vercel
  (stdlib saja). Logika chunking/analisis sama di ketiganya.
- `render.yaml` — konfigurasi Render gratis.
