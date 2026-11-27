# DEV AI — Public Deploy (1 file ZIP, tanpa salin kode)

## Cara pakai ZIP ini
1. Download `dev-ai-public.zip` (satu file, semua kode di dalamnya).
2. Upload ZIP / folder ini ke GitHub, atau langsung deploy di Render:
   - Render.com → New → Web Service → pilih repo ini
   - Environment: `python`, Start Command: `python3 server.py`
   - Tambah Environment Variable: `GROQ_API_KEY` = key Groq Anda
   - Deploy → dapat domain gratis `https://dev-ai-xxxx.onrender.com`
3. Tidak perlu salin kode satu per satu — semua sudah di dalam ZIP.

## Isi
- `server.py` — server Python (stdlib saja, tanpa install), melayani UI + proxy Groq.
  Di Render memakai `GROQ_API_KEY` dari Environment Variable. Di Muse memakai
  Secure Vault (custom.groq).
- `public/index.html` — UI DEV AI lengkap: 7 mode, chat, riwayat, copy, regenerate.
- `render.yaml` — konfigurasi Render gratis.
