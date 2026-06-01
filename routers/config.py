import os
from fastapi import APIRouter
from pydantic import BaseModel

from services.config_store import get_openai_key, set_openai_key, clear_openai_key

router = APIRouter(prefix="/config")


class _KeyPayload(BaseModel):
    openai_key: str


@router.get("")
def get_config():
    return {
        "requires_api_key": bool(os.environ.get("API_KEY")),
        "openai_key_saved": bool(get_openai_key()),
    }


@router.post("/openai-key")
def save_openai_key(payload: _KeyPayload):
    set_openai_key(payload.openai_key)
    return {"ok": True}


@router.delete("/openai-key")
def delete_openai_key():
    clear_openai_key()
    return {"ok": True}
