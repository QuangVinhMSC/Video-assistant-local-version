import logging
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Request, UploadFile, File

log = logging.getLogger(__name__)

from auth import require_api_key
from limiter import limiter
from models.job import JobStatus
from services.job_store import create_job, get_job
from tasks.executor import submit_job
from tasks.pipeline import process_video
from utils.paths import get_upload_dir

router = APIRouter(dependencies=[Depends(require_api_key)])

ALLOWED_EXTENSIONS = {".mp4", ".mkv", ".mov", ".webm", ".avi"}
ALLOWED_MODELS = {"gpt-4o-mini", "gpt-4o", "gpt-5.5"}


@router.post("/upload")
@limiter.limit("5/minute")
async def upload_video(
    request: Request,
    file: UploadFile = File(...),
    model_summarize: str = Form("gpt-5.5"),
    model_topic: str = Form("gpt-4o-mini"),
    model_frame_caption: str = Form("gpt-4o"),
    model_frame_reconcile: str = Form("gpt-4o-mini"),
    extract_video: bool = Form(True),
    x_openai_key: str = Header(default=""),
):
    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"Unsupported file type: {ext}")

    openai_key = x_openai_key or os.environ.get("OPENAI_API_KEY") or ""
    if not openai_key:
        from services.config_store import get_openai_key
        openai_key = get_openai_key() or ""
    if not openai_key:
        raise HTTPException(status_code=400, detail="OpenAI API key is required")

    for field, value in [
        ("model_summarize", model_summarize),
        ("model_topic", model_topic),
        ("model_frame_caption", model_frame_caption),
        ("model_frame_reconcile", model_frame_reconcile),
    ]:
        if value not in ALLOWED_MODELS:
            raise HTTPException(status_code=400, detail=f"Invalid model for {field}: {value}")

    job_id = uuid.uuid4().hex
    job_dir = Path(get_upload_dir()) / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    video_path = job_dir / f"video{ext}"
    size = 0
    with video_path.open("wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            f.write(chunk)
    log.info("Upload received: filename=%s size=%.2f MB job_id=%s extract_video=%s",
             file.filename, size / 1024 / 1024, job_id, extract_video)

    create_job(
        job_id, str(video_path), str(job_dir),
        extract_video=extract_video,
        model_summarize=model_summarize,
        model_topic=model_topic,
        model_frame_caption=model_frame_caption,
        model_frame_reconcile=model_frame_reconcile,
        openai_api_key=openai_key,
    )
    submit_job(process_video, job_id, str(video_path), str(job_dir))

    return {"job_id": job_id, "status": JobStatus.uploaded}


@router.get("/status/{job_id}")
@limiter.limit("60/minute")
def get_status(request: Request, job_id: str):
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job
