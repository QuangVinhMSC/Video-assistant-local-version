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


def resource_path(relative_path: str) -> str:
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
    else:
        base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.join(base, relative_path)


def ffmpeg_path() -> str:
    p = resource_path(os.path.join("bin", "ffmpeg.exe"))
    return p if os.path.isfile(p) else "ffmpeg"


def ffprobe_path() -> str:
    p = resource_path(os.path.join("bin", "ffprobe.exe"))
    return p if os.path.isfile(p) else "ffprobe"
