@echo off
setlocal

echo [1/5] Installing frontend dependencies...
cd frontend
call npm ci
if errorlevel 1 (echo npm ci failed & exit /b 1)

echo [2/5] Building React frontend...
call npm run build
if errorlevel 1 (echo Frontend build failed & exit /b 1)
cd ..

echo [3/5] Installing Python build dependencies...
pip install -r requirements-exe.txt
if errorlevel 1 (echo pip install failed & exit /b 1)
pip install pyinstaller
if errorlevel 1 (echo pyinstaller install failed & exit /b 1)

echo [4/5] Downloading tiktoken encoding cache...
python scripts\download_tiktoken.py
if errorlevel 1 (echo tiktoken download failed & exit /b 1)

echo [5/6] Checking ffmpeg binaries...
if not exist bin\ffmpeg.exe (
    echo Missing bin\ffmpeg.exe
    echo Run: powershell -ExecutionPolicy Bypass -File scripts\download_ffmpeg.ps1
    exit /b 1
)
if not exist bin\ffprobe.exe (
    echo Missing bin\ffprobe.exe
    echo Run: powershell -ExecutionPolicy Bypass -File scripts\download_ffmpeg.ps1
    exit /b 1
)

echo [6/6] Building Windows app...
pyinstaller VideoAssistant.spec --clean --noconfirm
if errorlevel 1 (echo PyInstaller build failed & exit /b 1)

echo.
echo Build complete.
echo Output: dist\VideoAssistant\VideoAssistant.exe
pause
