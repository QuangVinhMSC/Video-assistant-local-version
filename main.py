import os
import sys
from contextlib import asynccontextmanager
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from db import init_db, engine
from limiter import limiter
from routers.video import router as video_router
from routers.qa import router as qa_router
from routers.config import router as config_router


def _interrupt_stale_jobs() -> None:
    """Mark any jobs left in a non-terminal state as interrupted (app was closed mid-run)."""
    from sqlmodel import Session, select
    from models.job import JobState, JobStatus

    terminal = {JobStatus.ready.value, JobStatus.failed.value, JobStatus.interrupted.value}
    with Session(engine) as session:
        jobs = session.exec(select(JobState)).all()
        for job in jobs:
            if job.status not in terminal:
                job.status = JobStatus.interrupted.value
                job.step = "interrupted"
                session.add(job)
        session.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    _interrupt_stale_jobs()
    yield


app = FastAPI(title="Video Assistant", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

_frontend_origin = os.environ.get("FRONTEND_ORIGIN", "http://localhost:5173")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["X-API-Key", "X-OpenAI-Key", "Content-Type"],
)

app.include_router(config_router)
app.include_router(video_router)
app.include_router(qa_router)

# Serve the React static build — must be mounted after all API routers
def _resource_path(rel: str) -> str:
    if getattr(sys, "frozen", False):
        base = sys._MEIPASS
    else:
        base = os.path.dirname(__file__)
    return os.path.join(base, rel)

_static_dir = _resource_path("frontend_dist")
if os.path.isdir(_static_dir):
    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="static")
