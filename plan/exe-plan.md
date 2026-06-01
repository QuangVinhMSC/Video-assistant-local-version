# EXE Conversion Plan — Video Assistant Local Version

## Goal

Convert the current Video Assistant web-app stack into a Windows local desktop-style application that ordinary users can install and launch without Python, Docker, Node.js, or command-line knowledge.

The recommended output is:

```text
VideoAssistantSetup.exe
```

After installation, the user launches:

```text
VideoAssistant.exe
```

The app will:

* Start the local FastAPI server automatically.
* Serve the React frontend from FastAPI.
* Open the user’s default browser automatically.
* Store all user data locally.
* Ask the user to provide their own OpenAI API key.
* Run without Docker, Redis, npm, or Python installation.

---

## Recommended Packaging Strategy

Use:

```text
React static build
+ FastAPI backend
+ PyInstaller one-folder build
+ Inno Setup installer
```

Do **not** prioritize PyInstaller `--onefile` at the first stage.

Reason:

A true single-file `.exe` can cause slow startup because PyInstaller must extract files every time. This project includes heavy components such as FAISS, ffmpeg, static frontend assets, and Python dependencies. Therefore, the more stable approach is:

```text
dist/VideoAssistant/
├── VideoAssistant.exe
├── internal Python libraries
├── frontend_dist/
├── bin/ffmpeg.exe
├── bin/ffprobe.exe
└── other runtime files
```

Then wrap this folder using Inno Setup into:

```text
VideoAssistantSetup.exe
```

For end users, this still feels like a normal Windows application.

---

## Target Local Architecture

```text
VideoAssistant.exe
│
├── Starts FastAPI server on 127.0.0.1
├── Serves React static frontend
├── Runs background video-processing jobs using threads
├── Uses SQLite for local job/database storage
├── Uses FAISS/vector index stored locally
├── Uses bundled ffmpeg/ffprobe
├── Stores persistent data in %APPDATA%\VideoAssistant
└── Opens browser to http://127.0.0.1:<available_port>
```

---

## Major Architecture Changes

### 1. Remove Redis/RQ Dependency for Local Build

Current Docker/server architecture may use Redis and RQ for background jobs.

For local `.exe`, Redis should not be required.

Use:

```python
concurrent.futures.ThreadPoolExecutor
```

Recommended local setting:

```text
USE_REDIS=0
```

For local build:

* Default executor: thread-based.
* Pool size: 1.
* Reason: avoid FAISS/vector-store concurrency issues.

Keep Redis/RQ only for future server/cloud deployment.

Recommended files:

```text
tasks/executor.py
tasks/pipeline.py
routers/video.py
```

Create a helper:

```python
submit_job(fn, *args, **kwargs)
```

The router should call `submit_job()` instead of directly calling RQ.

---

### 2. Add Job Persistence in SQLite

Do not keep job status only in memory.

Each job should have status saved in SQLite:

```text
queued
processing
completed
failed
interrupted
```

If the user closes the app while a video is being processed, then on next startup:

* unfinished jobs should be marked as `interrupted` or `failed`
* the app should not show them as still processing forever

This is important for local users because they may close the app unexpectedly.

---

### 3. Serve React Static Frontend from FastAPI

Remove the need for:

```text
Nginx
frontend container
Vite dev server
```

Build React into static files:

```text
frontend_dist/
```

Then serve it from FastAPI.

In `main.py`, register API routers first, then mount static files last:

```python
from fastapi.staticfiles import StaticFiles
import os
import sys

def resource_path(relative_path: str) -> str:
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(__file__)
    return os.path.join(base, relative_path)

static_dir = resource_path("frontend_dist")

if os.path.isdir(static_dir):
    app.mount("/", StaticFiles(directory=static_dir, html=True), name="static")
```

Important:

```text
Static mount must be added after all API routers.
```

Otherwise, frontend static routing may interfere with API routes.

---

### 4. Add Local Launcher

Create:

```text
launcher.py
```

The launcher should:

1. Find an available local port.
2. Start FastAPI on `127.0.0.1`.
3. Open browser to the correct URL.
4. Prevent multiple app instances from conflicting on port 8000.

Example logic:

```python
import socket
import threading
import time
import webbrowser
import uvicorn

def find_free_port(start=8000, end=8010):
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No available port found between 8000 and 8010")

def open_browser(port):
    time.sleep(1.5)
    webbrowser.open(f"http://127.0.0.1:{port}")

if __name__ == "__main__":
    port = find_free_port()

    threading.Thread(
        target=open_browser,
        args=(port,),
        daemon=True
    ).start()

    uvicorn.run(
        "main:app",
        host="127.0.0.1",
        port=port,
        log_level="warning"
    )
```

---

### 5. Use a Proper Local Data Directory

Do not write user data inside the installation folder or PyInstaller extraction folder.

Use:

```text
%APPDATA%\VideoAssistant
```

Example:

```text
C:\Users\<User>\AppData\Roaming\VideoAssistant\
├── app.db
├── uploads/
├── transcripts/
├── summaries/
├── vector_store/
├── logs/
└── config.json
```

Create helper:

```text
utils/paths.py
```

Example:

```python
import os
import sys

APP_NAME = "VideoAssistant"

def get_data_dir() -> str:
    if getattr(sys, "frozen", False):
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
        data_dir = os.path.join(base, APP_NAME)
    else:
        data_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "data")
        )

    os.makedirs(data_dir, exist_ok=True)
    return data_dir

def get_upload_dir() -> str:
    path = os.path.join(get_data_dir(), "uploads")
    os.makedirs(path, exist_ok=True)
    return path

def get_log_dir() -> str:
    path = os.path.join(get_data_dir(), "logs")
    os.makedirs(path, exist_ok=True)
    return path
```

Update:

```text
db.py
services/vector_store.py
services/extractor.py
services/transcript.py
```

so they write to this data directory.

---

### 6. API Key Handling

Do not hard-code your own OpenAI API key.

The local user must provide their own key.

Recommended UI:

```text
Settings → OpenAI API Key
```

Minimum acceptable storage:

```text
%APPDATA%\VideoAssistant\config.json
```

Better storage:

```text
Windows Credential Manager
```

Initial version can use `config.json`, but avoid committing any real key.

Recommended behavior:

* First launch asks for OpenAI API key.
* User can update/delete key from Settings.
* Backend reads key per request or from local config.
* App should clearly state that OpenAI API usage is billed to the user’s own account.

Avoid relying only on browser localStorage if possible, because clearing browser data will remove the key.

---

### 7. Bundle ffmpeg and ffprobe

Add:

```text
bin/
├── ffmpeg.exe
└── ffprobe.exe
```

Runtime path helper:

```python
import os
import sys

def resource_path(relative_path: str) -> str:
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
    else:
        base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.join(base, relative_path)

def ffmpeg_path() -> str:
    return resource_path(os.path.join("bin", "ffmpeg.exe"))

def ffprobe_path() -> str:
    return resource_path(os.path.join("bin", "ffprobe.exe"))
```

Do not depend on system PATH for local users.

Recommended improvement:

Create a script:

```text
scripts/download_ffmpeg.ps1
```

so the build process can prepare ffmpeg automatically.

---

### 8. Frontend Production Build

Configure Vite output:

```javascript
// frontend/vite.config.js
export default {
  build: {
    outDir: "../frontend_dist",
    emptyOutDir: true
  }
}
```

Use same-origin API calls if possible:

```javascript
fetch("/api/...")
```

This avoids hard-coding:

```text
http://localhost:8000
```

Because the actual port may become:

```text
8000
8001
8002
...
```

If frontend must know the runtime port, serve it from the same FastAPI origin.

Recommended:

```text
Frontend and API should share the same origin.
```

Example:

```text
http://127.0.0.1:8001/
http://127.0.0.1:8001/api/videos
```

---

### 9. Requirements Separation

Do not modify the main requirements in a way that breaks Docker.

Use separate files:

```text
requirements.txt              # common dependencies
requirements-server.txt       # Redis/RQ/Docker/server deployment
requirements-exe.txt          # local exe build dependencies
requirements-dev.txt          # testing/development tools
```

For local exe:

```text
redis
rq
docker
pytest
```

should not be required.

For server deployment:

```text
redis
rq
```

can remain in `requirements-server.txt`.

---

## Implementation Phases

## Phase 1 — Local Runtime Refactor

### 1.1 Add path helper

Create:

```text
utils/paths.py
```

Move all writable paths to:

```text
%APPDATA%\VideoAssistant
```

Update:

```text
db.py
services/vector_store.py
services/extractor.py
```

---

### 1.2 Add local job executor

Create:

```text
tasks/executor.py
```

Implement:

```python
ThreadPoolExecutor(max_workers=1)
submit_job()
```

Update:

```text
routers/video.py
```

to call `submit_job()`.

---

### 1.3 Add job restart handling

On app startup:

* find jobs with status `queued` or `processing`
* mark them as `interrupted`
* allow the user to retry manually

---

### 1.4 Add ffmpeg path resolver

Update:

```text
services/extractor.py
```

to use bundled ffmpeg path when frozen.

---

## Phase 2 — Frontend Integration

### 2.1 Build React static output

```bash
cd frontend
npm ci
npm run build
```

Output:

```text
frontend_dist/
```

---

### 2.2 Serve frontend through FastAPI

Update:

```text
main.py
```

Mount static files after all API routers.

---

### 2.3 Ensure all API calls are relative

Preferred:

```javascript
fetch("/api/...")
```

Avoid:

```javascript
fetch("http://localhost:8000/api/...")
```

This allows port fallback to work.

---

## Phase 3 — Local Launcher

Create:

```text
launcher.py
```

Responsibilities:

* find free port
* start FastAPI on `127.0.0.1`
* open browser automatically
* avoid visible terminal for production build

---

## Phase 4 — PyInstaller Build

Create:

```text
VideoAssistant.spec
```

Recommended one-folder build:

```python
import os
from PyInstaller.utils.hooks import collect_all, collect_data_files

faiss_datas, faiss_binaries, faiss_hiddenimports = collect_all("faiss")
openai_datas, _, openai_hiddenimports = collect_all("openai")

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[
        ("bin/ffmpeg.exe", "bin"),
        ("bin/ffprobe.exe", "bin"),
        *faiss_binaries,
    ],
    datas=[
        ("frontend_dist", "frontend_dist"),
        *faiss_datas,
        *openai_datas,
        *collect_data_files("tiktoken"),
        *collect_data_files("tiktoken_ext"),
    ],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops.auto",
        "uvicorn.loops.asyncio",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.lifespan.on",
        "sqlmodel",
        "faiss",
        *faiss_hiddenimports,
        *openai_hiddenimports,
    ],
    excludes=[
        "redis",
        "rq",
        "docker",
        "pytest",
    ],
)
```

Build command:

```bash
pyinstaller VideoAssistant.spec --clean --noconfirm
```

Expected output:

```text
dist/VideoAssistant/VideoAssistant.exe
```

---

## Phase 5 — Build Script

Create:

```text
build.bat
```

```bat
@echo off
setlocal

echo [1/5] Installing frontend dependencies...
cd frontend
call npm ci

echo [2/5] Building React frontend...
call npm run build
cd ..

echo [3/5] Installing Python build dependencies...
pip install -r requirements-exe.txt
pip install pyinstaller

echo [4/5] Checking ffmpeg binaries...
if not exist bin\ffmpeg.exe (
    echo Missing bin\ffmpeg.exe
    echo Please run scripts\download_ffmpeg.ps1 first.
    exit /b 1
)

if not exist bin\ffprobe.exe (
    echo Missing bin\ffprobe.exe
    echo Please run scripts\download_ffmpeg.ps1 first.
    exit /b 1
)

echo [5/5] Building Windows app...
pyinstaller VideoAssistant.spec --clean --noconfirm

echo Done.
echo Output: dist\VideoAssistant\VideoAssistant.exe

pause
```

---

## Phase 6 — Installer

Use Inno Setup to create:

```text
VideoAssistantSetup.exe
```

Example:

```ini
[Setup]
AppName=Video Assistant
AppVersion=1.0
DefaultDirName={autopf}\VideoAssistant
DefaultGroupName=Video Assistant
OutputBaseFilename=VideoAssistantSetup
Compression=lzma2
SolidCompression=yes

[Files]
Source: "dist\VideoAssistant\*"; DestDir: "{app}"; Flags: recursesubdirs

[Icons]
Name: "{group}\Video Assistant"; Filename: "{app}\VideoAssistant.exe"
Name: "{commondesktop}\Video Assistant"; Filename: "{app}\VideoAssistant.exe"

[Run]
Filename: "{app}\VideoAssistant.exe"; Description: "Launch Video Assistant"; Flags: nowait postinstall skipifsilent
```

---

## Dependency Plan

| Dependency        | Local EXE Action                      |
| ----------------- | ------------------------------------- |
| fastapi           | Keep                                  |
| uvicorn           | Keep                                  |
| openai            | Keep                                  |
| faiss-cpu         | Keep, test PyInstaller hook carefully |
| sqlmodel          | Keep                                  |
| sqlite            | Keep, built into Python               |
| tiktoken          | Keep, collect data files              |
| ffmpeg-python     | Keep only if currently used           |
| redis             | Remove from local exe build           |
| rq                | Remove from local exe build           |
| numpy             | Keep                                  |
| Pillow            | Keep                                  |
| slowapi           | Optional                              |
| duckduckgo_search | Optional, remove if unused            |
| pytest            | Remove from exe build                 |
| docker            | Remove from exe build                 |

---

## Known Risks and Mitigation

| Risk                                     | Mitigation                                                                        |
| ---------------------------------------- | --------------------------------------------------------------------------------- |
| Port 8000 already used                   | Add port fallback from 8000 to 8010                                               |
| FAISS DLL missing                        | Use `collect_all("faiss")`; test on clean Windows machine                         |
| tiktoken encoding missing                | Use `collect_data_files("tiktoken")` and `collect_data_files("tiktoken_ext")`     |
| ffmpeg not found                         | Bundle ffmpeg.exe and ffprobe.exe                                                 |
| User closes app during processing        | Persist job status in SQLite and mark unfinished jobs as interrupted              |
| API key lost after clearing browser data | Store key in `%APPDATA%\VideoAssistant\config.json` or Windows Credential Manager |
| Antivirus flags PyInstaller exe          | Consider code signing for release                                                 |
| Large app size                           | Use one-folder build first; optimize later                                        |
| Multiple app instances                   | Add simple lock file or port check                                                |
| Logs unavailable for debugging           | Write logs to `%APPDATA%\VideoAssistant\logs`                                     |

---

## Testing Checklist

### Developer Machine

* [ ] `build.bat` completes successfully
* [ ] `dist/VideoAssistant/VideoAssistant.exe` launches
* [ ] Browser opens automatically
* [ ] Frontend loads correctly
* [ ] API calls work through same origin
* [ ] Upload video works
* [ ] ffmpeg extracts audio successfully
* [ ] transcript is generated
* [ ] summary is generated when required
* [ ] vector index is created
* [ ] Q&A returns answer
* [ ] Data appears in `%APPDATA%\VideoAssistant`

### Clean User Machine

Test on a machine without:

```text
Python
Node.js
Docker
Redis
ffmpeg
```

Checklist:

* [ ] Installer runs successfully
* [ ] App launches from Start Menu/Desktop
* [ ] Browser opens automatically
* [ ] First launch asks for OpenAI API key
* [ ] API key persists after app restart
* [ ] Video upload works
* [ ] App works after reboot
* [ ] Uninstall does not accidentally delete user data unless explicitly requested

---

## File Changes Summary

| File                          | Change                                                    |
| ----------------------------- | --------------------------------------------------------- |
| `launcher.py`                 | New local entry point                                     |
| `utils/paths.py`              | New local data path helper                                |
| `tasks/executor.py`           | New thread-based job executor                             |
| `main.py`                     | Serve React static frontend                               |
| `db.py`                       | Use `%APPDATA%\VideoAssistant` for SQLite                 |
| `services/vector_store.py`    | Use local app data directory                              |
| `services/extractor.py`       | Resolve bundled ffmpeg path                               |
| `routers/video.py`            | Submit jobs through local executor                        |
| `frontend/vite.config.js`     | Output build to `../frontend_dist`                        |
| `frontend/src/api.js`         | Use relative API URLs                                     |
| `VideoAssistant.spec`         | New PyInstaller spec                                      |
| `build.bat`                   | New Windows build script                                  |
| `installer.iss`               | New Inno Setup installer script                           |
| `requirements-exe.txt`        | New local build dependencies                              |
| `requirements-server.txt`     | Redis/RQ server dependencies                              |
| `bin/`                        | Contains ffmpeg.exe and ffprobe.exe, should be gitignored |
| `scripts/download_ffmpeg.ps1` | Optional helper script                                    |

---

## Final Recommendation

Build in this order:

```text
1. Make app run locally without Docker
2. Serve React through FastAPI
3. Replace Redis/RQ with thread executor for local mode
4. Move all writable data to %APPDATA%\VideoAssistant
5. Bundle ffmpeg
6. Build PyInstaller one-folder app
7. Wrap with Inno Setup installer
8. Test on clean Windows machine
```

Do not start with true single-file `.exe`.

The most stable deliverable for real users is:

```text
VideoAssistantSetup.exe
```

which installs:

```text
VideoAssistant.exe
```

and hides all technical complexity from the user.
