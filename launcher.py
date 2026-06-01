import sys
import os
import logging

if getattr(sys, "frozen", False):
    _log_dir = os.path.join(
        os.environ.get("APPDATA", os.path.expanduser("~")),
        "VideoAssistant", "logs"
    )
    os.makedirs(_log_dir, exist_ok=True)
    _log_path = os.path.join(_log_dir, "app.log")

    # Redirect raw stdio so uvicorn/print output lands in the log file
    _log_file = open(_log_path, "w", encoding="utf-8", buffering=1)
    sys.stdout = _log_file
    sys.stderr = _log_file

    # Wire Python's logging module to the same file so logger.info/warning/error
    # calls from pipeline, transcriber, etc. are all captured
    logging.basicConfig(
        level=logging.DEBUG,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(_log_path, mode="a", encoding="utf-8"),
            logging.StreamHandler(sys.stderr),
        ],
        force=True,
    )

    # Bug 5 fix: point tiktoken at the pre-downloaded encoding files bundled
    # inside the exe, so it never tries to download them from the internet.
    os.environ["TIKTOKEN_CACHE_DIR"] = os.path.join(sys._MEIPASS, "tiktoken_cache")

    # Belt-and-suspenders: manually register tiktoken encodings so that
    # importlib.metadata entry-point discovery works even if .dist-info is not
    # found by the frozen importlib.metadata implementation.
    try:
        import tiktoken_ext.openai_public
        import tiktoken
        # get_encoding() discovers constructors via importlib.metadata entry_points,
        # which fails in frozen apps. Populate ENCODING_CONSTRUCTORS directly so
        # tiktoken can build and cache Encoding instances on first use.
        if tiktoken.registry.ENCODING_CONSTRUCTORS is None:
            tiktoken.registry.ENCODING_CONSTRUCTORS = {}
        # Register all constructors so get_encoding() can find any encoding
        for name, ctor in tiktoken_ext.openai_public.ENCODING_CONSTRUCTORS.items():
            tiktoken.registry.ENCODING_CONSTRUCTORS[name] = ctor
        # Pre-build only cl100k_base (the one we use) so get_encoding() returns
        # a real Encoding instance immediately from the bundled cache file,
        # without downloading anything at startup.
        _cl100k_ctor = tiktoken_ext.openai_public.ENCODING_CONSTRUCTORS.get("cl100k_base")
        if _cl100k_ctor:
            tiktoken.registry.ENCODINGS["cl100k_base"] = tiktoken.Encoding(**_cl100k_ctor())
        logging.info("tiktoken ENCODING_CONSTRUCTORS registered: %s",
                     list(tiktoken_ext.openai_public.ENCODING_CONSTRUCTORS.keys()))
    except Exception as _tiktoken_err:
        logging.warning("tiktoken pre-registration failed: %s", _tiktoken_err)

import socket
import threading
import time
import webbrowser
import uvicorn
from main import app  # import directly so uvicorn gets the object, not a string import

log = logging.getLogger(__name__)


def find_free_port(start: int = 8000, end: int = 8010) -> int:
    for port in range(start, end + 1):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No available port found between 8000 and 8010")


def _open_browser(port: int) -> None:
    time.sleep(1.5)
    webbrowser.open(f"http://127.0.0.1:{port}")


if __name__ == "__main__":
    port = find_free_port()
    log.info("VideoAssistant starting on http://127.0.0.1:%d", port)
    threading.Thread(target=_open_browser, args=(port,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
