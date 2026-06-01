import json
import os


def _config_path() -> str:
    from utils.paths import get_data_dir
    return os.path.join(get_data_dir(), "config.json")


def _load() -> dict:
    try:
        with open(_config_path(), "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(data: dict) -> None:
    with open(_config_path(), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def get_openai_key() -> str | None:
    return _load().get("openai_key") or None


def set_openai_key(key: str) -> None:
    data = _load()
    data["openai_key"] = key
    _save(data)


def clear_openai_key() -> None:
    data = _load()
    data.pop("openai_key", None)
    _save(data)
