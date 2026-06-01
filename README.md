# Video Assistant — Local Version

An AI-powered video Q&A desktop app. Double-click the exe, upload a video, and ask natural-language questions with timestamped answers grounded in the video content. No Docker, no Python, no Node.js required on the end-user machine.

## How it works

1. Launch `VideoAssistant.exe` — a local FastAPI server starts and your browser opens automatically
2. Enter your OpenAI API key once — it is saved to `%APPDATA%\VideoAssistant\config.json`
3. Upload any MP4/MKV/MOV/WEBM/AVI file (no size limit)
4. The pipeline processes the video in the background
5. Ask questions in natural language and get answers with video timestamps

## Processing pipeline

| Step | Description |
|---|---|
| Extract audio | ffmpeg → 16 kHz mono WAV |
| Transcribe | OpenAI Whisper — auto-splits files > 24 MB into 10-min chunks |
| Count tokens | tiktoken `cl100k_base` — decides whether summarization is needed |
| Summarize | gpt-4o-mini — only if transcript > 20 000 tokens |
| Extract frames | ffmpeg at 0.5 fps — optional, enabled by default |
| OCR | pytesseract on each frame |
| Caption frames | gpt-4o — one call per 5th frame |
| Chunk | 750-token chunks with 125-token overlap |
| Embed | OpenAI `text-embedding-3-small` + FAISS index on disk |
| Extract topics | gpt-4o-mini |

## Q&A flow

Each question makes three LLM calls:

1. **Classify** — determine question type and build a retrieval query
2. **Initial answer** — answer using retrieved chunks; decide if web search is needed
3. **Final answer** — synthesize with timestamps, video evidence, and optional DuckDuckGo results

## Stack

| Layer | Tech |
|---|---|
| Backend API | FastAPI + SQLModel (SQLite) |
| Job runner | Python `ThreadPoolExecutor` (single worker) |
| Transcription | OpenAI Whisper (`whisper-1`) |
| Embeddings | OpenAI `text-embedding-3-small` + FAISS |
| Q&A | OpenAI `gpt-4o-mini` / `gpt-4o` / `gpt-5.5` (selectable) |
| Web search | DuckDuckGo (optional fallback on low-confidence answers) |
| Media processing | ffmpeg (bundled) |
| Frontend | React + Vite + Tailwind CSS v4 |
| Packaging | PyInstaller one-folder build + Inno Setup installer |

## Build from source

### Prerequisites

- Python 3.11+
- Node.js 18+
- Git

### Steps

```bash
# 1. Clone
git clone https://github.com/QuangVinhMSC/Video-assistant-local-version.git
cd Video-assistant-local-version

# 2. Download ffmpeg binaries into bin/
powershell -ExecutionPolicy Bypass -File scripts\download_ffmpeg.ps1

# 3. Download tiktoken encoding cache
python scripts\download_tiktoken.py

# 4. Create build virtual environment
python -m venv venv_build
venv_build\Scripts\pip install -r requirements-exe.txt pyinstaller

# 5. Build (frontend + PyInstaller)
build.bat
```

Output: `dist\VideoAssistant\VideoAssistant.exe`

To produce a single installer file, compile `installer.iss` with [Inno Setup](https://jrsoftware.org/isinfo.php).

## Run in development (no exe)

```bash
# Install dependencies
pip install -r requirements.txt

# Backend
uvicorn main:app --reload --port 8000

# Frontend (separate terminal)
cd frontend
npm install
npm run dev   # http://localhost:5173
```

## Data storage

All user data is written to `%APPDATA%\VideoAssistant\`:

```
%APPDATA%\VideoAssistant\
├── video_assistant.db     # SQLite job database
├── uploads\               # uploaded videos + job artifacts
│   └── <job_id>\
│       ├── video.mp4
│       ├── audio.wav
│       ├── transcript.json
│       ├── chunks.json
│       ├── faiss.index
│       └── frames\
├── config.json            # saved OpenAI API key
└── logs\
    └── app.log            # timestamped pipeline log
```

## Project structure

```
├── launcher.py              # exe entry point — finds free port, opens browser
├── main.py                  # FastAPI app
├── db.py                    # SQLite engine
├── models/                  # SQLModel + Pydantic schemas
├── routers/                 # video.py, qa.py, config.py
├── services/                # transcriber, chunker, vector_store, qa, config_store, …
├── tasks/
│   ├── pipeline.py          # background processing pipeline
│   └── executor.py          # ThreadPoolExecutor wrapper
├── utils/
│   └── paths.py             # data dir, upload dir, ffmpeg path resolution
├── frontend/src/
│   ├── App.jsx
│   ├── api.js
│   ├── views/               # UploadView, ProcessingView, ChatView
│   └── components/
├── scripts/
│   ├── download_ffmpeg.ps1  # fetch ffmpeg/ffprobe into bin/
│   └── download_tiktoken.py # pre-cache tiktoken encoding
├── VideoAssistant.spec      # PyInstaller spec
├── build.bat                # one-command Windows build
└── installer.iss            # Inno Setup installer script
```

## Environment variables (development only)

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | Fallback key (UI prompt takes priority) |
| `API_KEY` | _(unset)_ | If set, all requests require `X-API-Key: <value>` |
| `DATABASE_URL` | auto | Defaults to `%APPDATA%\VideoAssistant\video_assistant.db` in exe |
