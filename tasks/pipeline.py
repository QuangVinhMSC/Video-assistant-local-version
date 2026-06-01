import concurrent.futures
import logging
import time
import traceback
from pathlib import Path

from models.job import JobStatus
from services.job_store import update_job, fail_job, get_job
from services.extractor import extract_audio, extract_frames
from services.frame_ocr import run_ocr
from services.frame_captioner import caption_frames
from services.transcriber import transcribe, count_tokens
from services.summarizer import summarize
from services.chunker import chunk_transcript, attach_frames_to_chunks
from services.frame_reconciler import reconcile_chunks
from services.vector_store import embed_and_store
from services.topic_extractor import extract_topics

log = logging.getLogger(__name__)


def _step(job_id: str, status: JobStatus, step: str, progress: int) -> None:
    log.info("[%s] → %s (%d%%)", job_id[:8], step, progress)
    update_job(job_id, status=status, step=step, progress=progress)


def _progress(job_id: str, progress: int, **kwargs) -> None:
    log.info("[%s] progress=%d%% %s", job_id[:8], progress,
             " ".join(f"{k}={v}" for k, v in kwargs.items() if v is not None))
    update_job(job_id, progress=progress, **kwargs)


def process_video(job_id: str, video_path: str, job_dir: str) -> None:
    log.info("[%s] Pipeline start: video=%s", job_id[:8], video_path)
    t_total = time.time()
    audio_path = str(Path(job_dir) / "audio.wav")

    job_config = get_job(job_id)
    extract_video = job_config.extract_video
    model_summarize = job_config.model_summarize
    model_topic = job_config.model_topic
    model_frame_caption = job_config.model_frame_caption
    model_frame_reconcile = job_config.model_frame_reconcile
    openai_key = job_config.openai_api_key or None

    # ── Step 1: Extract audio ────────────────────────────────────────────────
    _step(job_id, JobStatus.extracting_audio, "extracting_audio", 10)
    t0 = time.time()
    try:
        extract_audio(video_path, audio_path)
    except RuntimeError as e:
        log.error("[%s] Audio extraction failed:\n%s", job_id[:8], traceback.format_exc())
        error = str(e)
        if "no audio" in error.lower() or "does not contain" in error.lower():
            fail_job(job_id, "extracting_audio", "No audio stream detected in the uploaded video")
        else:
            fail_job(job_id, "extracting_audio", f"Audio extraction failed: {error}")
        return

    import os
    audio_size_mb = os.path.getsize(audio_path) / 1024 / 1024
    log.info("[%s] Audio extracted in %.1fs: path=%s size=%.2f MB",
             job_id[:8], time.time() - t0, audio_path, audio_size_mb)
    _progress(job_id, 20, audio_path=audio_path)

    # ── Step 2: Transcribe ───────────────────────────────────────────────────
    _step(job_id, JobStatus.transcribing, "transcribing", 25)
    t0 = time.time()
    try:
        json_path, txt_path = transcribe(audio_path, job_dir, api_key=openai_key)
    except RuntimeError as e:
        log.error("[%s] Transcription failed after %.1fs:\n%s",
                  job_id[:8], time.time() - t0, traceback.format_exc())
        fail_job(job_id, "transcribing", str(e))
        return

    log.info("[%s] Transcription done in %.1fs", job_id[:8], time.time() - t0)

    # Whisper returned — immediately save paths and move to a distinct status
    # so the UI stops showing "Transcribing" while token counting runs.
    update_job(job_id, transcript_path=json_path, transcript_txt_path=txt_path, progress=44)
    _step(job_id, JobStatus.counting_tokens, "counting_tokens", 46)

    transcript_text = Path(txt_path).read_text(encoding="utf-8")
    log.info("[%s] Token counting start (text length=%d chars)", job_id[:8], len(transcript_text))
    t0 = time.time()

    # Run count_tokens with a 15s timeout; fall back to len/4 estimate so the
    # pipeline never blocks here even if tiktoken hangs in the frozen exe.
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as ex:
        future = ex.submit(count_tokens, transcript_text)
        try:
            token_count = future.result(timeout=15.0)
            log.info("[%s] Token counting done: %d tokens in %.2fs",
                     job_id[:8], token_count, time.time() - t0)
        except concurrent.futures.TimeoutError:
            token_count = len(transcript_text) // 4
            log.warning("[%s] count_tokens timed out after 15s — using len/4 estimate: %d tokens",
                        job_id[:8], token_count)
        except Exception:
            token_count = len(transcript_text) // 4
            log.warning("[%s] count_tokens failed — using len/4 estimate: %d tokens\n%s",
                        job_id[:8], token_count, traceback.format_exc())

    needs_summary = token_count > 20_000
    context_mode = "summary_plus_retrieval" if needs_summary else "full_transcript"
    log.info("[%s] tokens=%d needs_summary=%s context_mode=%s",
             job_id[:8], token_count, needs_summary, context_mode)
    update_job(job_id, transcript_token_count=token_count, summary=needs_summary, context_mode=context_mode)

    # ── Step 3: Summarize (optional) ─────────────────────────────────────────
    if needs_summary:
        _step(job_id, JobStatus.summarizing, "summarizing", 48)
        t0 = time.time()
        try:
            summary_path = summarize(transcript_text, job_dir, model=model_summarize, api_key=openai_key)
        except RuntimeError as e:
            log.error("[%s] Summarize failed:\n%s", job_id[:8], traceback.format_exc())
            fail_job(job_id, "summarizing", str(e))
            return
        log.info("[%s] Summary done in %.1fs", job_id[:8], time.time() - t0)
        _progress(job_id, 58, summary_path=summary_path)

    # ── Steps 4-6: Frame extraction, OCR, captioning ─────────────────────────
    index_path = None
    if extract_video:
        _step(job_id, JobStatus.extracting_frames, "extracting_frames", 62)
        t0 = time.time()
        try:
            index_path = extract_frames(job_id, video_path, job_dir)
            log.info("[%s] Frames extracted in %.1fs", job_id[:8], time.time() - t0)
            _progress(job_id, 65, frames_index_path=index_path)
        except RuntimeError as e:
            log.warning("[%s] Frame extraction failed: %s", job_id[:8], e)
            update_job(job_id, frames_index_path=None, progress=65)
            index_path = None

        if index_path:
            _step(job_id, JobStatus.running_ocr, "running_ocr", 66)
            t0 = time.time()
            try:
                run_ocr(index_path)
                log.info("[%s] OCR done in %.1fs", job_id[:8], time.time() - t0)
            except Exception as e:
                log.warning("[%s] OCR failed: %s", job_id[:8], e)

            _step(job_id, JobStatus.captioning_frames, "captioning_frames", 68)
            t0 = time.time()
            try:
                caption_frames(index_path, model=model_frame_caption, api_key=openai_key)
                log.info("[%s] Frame captioning done in %.1fs", job_id[:8], time.time() - t0)
            except Exception as e:
                log.warning("[%s] Frame captioning failed: %s", job_id[:8], e)

    # ── Step 7: Chunk ────────────────────────────────────────────────────────
    _step(job_id, JobStatus.chunking, "chunking", 75)
    t0 = time.time()
    try:
        chunks = chunk_transcript(json_path)
    except Exception as e:
        log.error("[%s] Chunking failed:\n%s", job_id[:8], traceback.format_exc())
        fail_job(job_id, "chunking", str(e))
        return
    log.info("[%s] Chunking done in %.1fs: %d chunks", job_id[:8], time.time() - t0, len(chunks))

    if index_path:
        try:
            chunks = attach_frames_to_chunks(chunks, index_path)
        except Exception as e:
            log.warning("[%s] Frame attachment failed: %s", job_id[:8], e)
        try:
            chunks = reconcile_chunks(chunks, model=model_frame_reconcile, api_key=openai_key)
        except Exception as e:
            log.warning("[%s] Visual reconciliation failed: %s", job_id[:8], e)

    # ── Step 8: Embed ────────────────────────────────────────────────────────
    t0 = time.time()
    try:
        embed_and_store(job_id, chunks, api_key=openai_key)
    except RuntimeError as e:
        log.error("[%s] Embedding failed:\n%s", job_id[:8], traceback.format_exc())
        fail_job(job_id, "embedding", f"Embedding failed: {e}")
        return
    log.info("[%s] Embedding done in %.1fs", job_id[:8], time.time() - t0)

    update_job(job_id, chunk_count=len(chunks), progress=88)
    _step(job_id, JobStatus.embedding, "embedding", 90)

    # ── Step 9: Topics ───────────────────────────────────────────────────────
    job = get_job(job_id)
    context_text = (
        Path(job.summary_path).read_text(encoding="utf-8")
        if job.context_mode == "summary_plus_retrieval" and job.summary_path
        else Path(txt_path).read_text(encoding="utf-8")
    )

    t0 = time.time()
    try:
        topics = extract_topics(context_text, model=model_topic, api_key=openai_key)
    except RuntimeError as e:
        log.error("[%s] Topic extraction failed:\n%s", job_id[:8], traceback.format_exc())
        fail_job(job_id, "embedding", str(e))
        return
    log.info("[%s] Topics done in %.1fs: parent=%s main=%s",
             job_id[:8], time.time() - t0,
             topics.get("parent_topic"), topics.get("main_topic"))

    update_job(
        job_id,
        parent_topic=topics.get("parent_topic"),
        main_topic=topics.get("main_topic"),
        topic_confidence=topics.get("confidence"),
        progress=98,
    )
    _step(job_id, JobStatus.ready, "ready", 100)
    log.info("[%s] Pipeline complete in %.1fs total", job_id[:8], time.time() - t_total)
