import json
import logging
import os
import subprocess
import time
import traceback
from pathlib import Path

import tiktoken
from openai import OpenAI

log = logging.getLogger(__name__)

WHISPER_MAX_BYTES = 24 * 1024 * 1024   # 24 MB — safely under the 25 MB API limit
CHUNK_SECS = 600                         # 10-minute chunks (~18.3 MB each)
WHISPER_TIMEOUT = 120.0                  # seconds before giving up on the API call

_WINDOWS_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def _split_audio(audio_path: str, chunk_dir: str) -> list[tuple[str, float]]:
    """Split WAV into ≤10-min segments. Returns [(chunk_path, start_offset_secs), ...]."""
    from utils.paths import ffmpeg_path

    Path(chunk_dir).mkdir(exist_ok=True)
    chunk_pattern = str(Path(chunk_dir) / "chunk_%03d.wav")
    cmd = [
        ffmpeg_path(), "-y",
        "-i", audio_path,
        "-f", "segment",
        "-segment_time", str(CHUNK_SECS),
        "-c", "copy",
        chunk_pattern,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True, creationflags=_WINDOWS_NO_WINDOW)
    if result.returncode != 0:
        raise RuntimeError(f"Audio splitting failed: {result.stderr}")

    chunks = sorted(Path(chunk_dir).glob("chunk_*.wav"))
    if not chunks:
        raise RuntimeError("Audio splitting produced no output chunks")
    return [(str(p), i * CHUNK_SECS) for i, p in enumerate(chunks)]


def _transcribe_file(client: OpenAI, audio_path: str, chunk_index: int = 0) -> list[dict]:
    """Transcribe one audio file. Returns list of segment dicts with start/end/text."""
    size_mb = os.path.getsize(audio_path) / 1024 / 1024
    log.info("Whisper chunk %d: path=%s size=%.2f MB timeout=%.0fs",
             chunk_index, audio_path, size_mb, WHISPER_TIMEOUT)

    t0 = time.time()
    try:
        with open(audio_path, "rb") as f:
            response = client.audio.transcriptions.create(
                model="whisper-1",
                file=f,
                response_format="verbose_json",
                timeout=WHISPER_TIMEOUT,
            )
    except Exception:
        log.error("Whisper chunk %d failed after %.1fs:\n%s",
                  chunk_index, time.time() - t0, traceback.format_exc())
        raise

    elapsed = time.time() - t0
    log.info("Whisper chunk %d completed in %.1fs", chunk_index, elapsed)

    segments = getattr(response, "segments", None) or []
    full_text = getattr(response, "text", "") or ""

    if segments:
        return [
            {
                "start": round(float(s.start), 3),
                "end": round(float(s.end), 3),
                "text": str(s.text).strip(),
            }
            for s in segments
        ]
    if full_text.strip():
        return [{"start": 0.0, "end": 0.0, "text": full_text.strip()}]
    return []


def transcribe(audio_path: str, output_dir: str, api_key: str = None) -> tuple[str, str]:
    """
    Transcribe audio via OpenAI Whisper.
    Automatically splits files larger than 24 MB into 10-minute chunks.
    Returns (transcript_json_path, transcript_txt_path).
    """
    api_key = api_key or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("No OpenAI API key provided")

    client = OpenAI(api_key=api_key)

    file_size = os.path.getsize(audio_path)
    size_mb = file_size / 1024 / 1024
    log.info("Transcription start: path=%s size=%.2f MB limit=%.0f MB",
             audio_path, size_mb, WHISPER_MAX_BYTES / 1024 / 1024)

    if file_size > WHISPER_MAX_BYTES:
        log.info("File exceeds limit — splitting into %ds chunks", CHUNK_SECS)
        chunk_dir = str(Path(output_dir) / "audio_chunks")
        chunks = _split_audio(audio_path, chunk_dir)
        log.info("Split into %d chunks", len(chunks))

        all_segments: list[dict] = []
        for i, (chunk_path, offset) in enumerate(chunks):
            segs = _transcribe_file(client, chunk_path, chunk_index=i)
            for seg in segs:
                seg["start"] = round(seg["start"] + offset, 3)
                seg["end"] = round(seg["end"] + offset, 3)
            all_segments.extend(segs)
            log.info("Chunk %d: %d segments, offset=%.0fs", i, len(segs), offset)
    else:
        all_segments = _transcribe_file(client, audio_path, chunk_index=0)

    if not all_segments:
        raise RuntimeError("Transcription returned empty result")

    log.info("Transcription complete: %d segments total", len(all_segments))

    out = Path(output_dir)

    json_path = out / "transcript.json"
    json_path.write_text(json.dumps(all_segments, ensure_ascii=False, indent=2), encoding="utf-8")

    txt_path = out / "transcript.txt"
    txt_path.write_text("\n".join(s["text"] for s in all_segments), encoding="utf-8")

    return str(json_path), str(txt_path)


def count_tokens(text: str) -> int:
    log.info("Token counting start (text length=%d chars)", len(text))
    t0 = time.time()
    enc = tiktoken.get_encoding("cl100k_base")
    count = len(enc.encode(text))
    log.info("Token counting done: %d tokens in %.2fs", count, time.time() - t0)
    return count
