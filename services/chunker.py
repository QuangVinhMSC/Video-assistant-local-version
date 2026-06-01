import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

CHUNK_SIZE = 750   # target tokens per chunk
OVERLAP = 125      # overlap tokens between consecutive chunks


def _approx_tokens(text: str) -> int:
    """Approximate token count using 1 token ≈ 4 characters.
    Chunking only needs relative sizes, not exact counts, so this is sufficient
    and avoids any tiktoken dependency inside the chunker."""
    return max(1, len(text) // 4)


def chunk_transcript(transcript_path: str) -> list[dict]:
    """
    Read transcript.json and return overlapping chunk dicts:
    {chunk_id, start, end, text, token_count}.
    Raises RuntimeError if no chunks are produced.
    """
    segments = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
    log.info("Chunking %d segments (CHUNK_SIZE=%d OVERLAP=%d)", len(segments), CHUNK_SIZE, OVERLAP)

    chunks = []
    buffer: list[dict] = []
    buffer_tokens = 0
    chunk_index = 0

    for seg in segments:
        seg_tokens = _approx_tokens(seg["text"])
        buffer.append(seg)
        buffer_tokens += seg_tokens

        if buffer_tokens >= CHUNK_SIZE:
            chunks.append({
                "chunk_id": f"chunk_{chunk_index:03d}",
                "start": buffer[0]["start"],
                "end": buffer[-1]["end"],
                "text": " ".join(s["text"] for s in buffer),
                "token_count": buffer_tokens,
            })
            chunk_index += 1

            # slide forward: drop leading segments until buffer is within overlap budget
            while buffer_tokens > OVERLAP and buffer:
                buffer_tokens -= _approx_tokens(buffer[0]["text"])
                buffer.pop(0)

    # flush remaining segments as a final chunk
    if buffer:
        chunks.append({
            "chunk_id": f"chunk_{chunk_index:03d}",
            "start": buffer[0]["start"],
            "end": buffer[-1]["end"],
            "text": " ".join(s["text"] for s in buffer),
            "token_count": buffer_tokens,
        })

    if not chunks:
        raise RuntimeError("Transcript produced no chunks")

    log.info("Chunking done: %d chunks produced", len(chunks))
    return chunks


def attach_frames_to_chunks(chunks: list[dict], index_path: str) -> list[dict]:
    """
    Annotate each chunk with frames whose timestamp falls within [start, end].
    Adds 'frames' key: list of {frame_id, timestamp, ocr_text, caption}.
    """
    frame_index = json.loads(Path(index_path).read_text(encoding="utf-8"))
    for chunk in chunks:
        chunk["frames"] = [
            {
                "frame_id": f["frame_id"],
                "timestamp": f["timestamp"],
                "ocr_text": f["ocr_text"],
                "caption": f["caption"],
            }
            for f in frame_index
            if chunk["start"] <= f["timestamp"] <= chunk["end"]
        ]
    return chunks
