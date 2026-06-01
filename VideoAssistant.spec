import os
from PyInstaller.utils.hooks import collect_all, collect_data_files, copy_metadata

block_cipher = None

faiss_datas, faiss_binaries, faiss_hiddenimports = collect_all("faiss")
openai_datas, openai_binaries, openai_hiddenimports = collect_all("openai")
tiktoken_ext_datas, tiktoken_ext_binaries, tiktoken_ext_hiddenimports = collect_all("tiktoken_ext")

a = Analysis(
    ["launcher.py"],
    pathex=["."],
    binaries=[
        ("bin/ffmpeg.exe", "bin"),
        ("bin/ffprobe.exe", "bin"),
        *faiss_binaries,
        *openai_binaries,
    ],
    datas=[
        ("frontend_dist", "frontend_dist"),
        ("tiktoken_cache", "tiktoken_cache"),
        *faiss_datas,
        *openai_datas,
        *tiktoken_ext_datas,
        *collect_data_files("tiktoken"),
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
        "duckduckgo_search",
        # tiktoken_ext must be explicitly imported so PyInstaller includes
        # the module and its entry point registration
        "tiktoken_ext",
        "tiktoken_ext.openai_public",
        *faiss_hiddenimports,
        *openai_hiddenimports,
        *tiktoken_ext_hiddenimports,
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[
        "redis", "rq", "docker", "pytest", "tkinter",
        # Qt bindings — Anaconda installs both; PyInstaller can't bundle two at once
        "PyQt5", "PyQt6", "PySide2", "PySide6",
        # Heavy Anaconda packages not needed by this app
        "matplotlib", "IPython", "notebook", "jupyter",
        "scipy", "pandas", "sklearn", "sklearn",
        "zmq", "tornado", "black", "pylint", "astroid",
        "nbformat", "nbconvert",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VideoAssistant",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon="assets/icon.ico" if os.path.exists("assets/icon.ico") else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="VideoAssistant",
)
