# Bug Report — Slow Transcription

## Summary

Six bugs cause the pipeline to stall on or before the transcribing step. Bugs 1–3 were identified from code analysis of longer videos. Bugs 4–6 explain slow transcription specifically on a **7-minute video** where the 25 MB audio limit is not reached.

---

## Bug 1 — CRITICAL: Whisper API 25 MB file size limit not handled

**File:** `services/transcriber.py`

**Root cause:**  
OpenAI's Whisper API rejects any audio file larger than 25 MB. The pipeline extracts audio as a single 16 kHz / 16-bit / mono WAV and sends it in one request with no size check and no chunking.

At that encoding, the 25 MB ceiling is hit at **13.7 minutes** of audio:

| Video length | WAV size | Result |
|---|---|---|
| < 13.7 min | < 25 MB | Works, but may still be slow on upload |
| 30 min | ~55 MB | API returns 400 / 413 error |
| 1 hour | ~110 MB | API returns 400 / 413 error |

**Current code (`services/transcriber.py:21-26`):**
```python
with open(audio_path, "rb") as audio_file:
    response = client.audio.transcriptions.create(
        model="whisper-1",
        file=audio_file,
        response_format="verbose_json",
    )
```
The file is opened and sent in full. No size check, no chunking, no retry.

**Symptoms:**
- For videos > 14 min: `fail_job` is called at the transcribing step with a 413/400 error from the API — the user sees processing stop at "Transcribing".
- For videos near the limit: upload takes a long time before the API even begins transcribing.

**Fix required:**
Split the WAV into ≤ 25 MB chunks (e.g., using `pydub` or `ffmpeg` segment splitting), transcribe each chunk separately, and stitch the resulting segments back together with correct timestamps before writing `transcript.json`.

---

## Bug 2 — MEDIUM: Frame captioning blocks transcription (serial API calls, unbounded)

**File:** `tasks/pipeline.py`, `services/frame_captioner.py`

**Root cause:**  
The pipeline runs `caption_frames` — which makes **one `gpt-4o` API call per sampled frame** — synchronously and sequentially before transcription starts.

Frame rate is 0.5 fps (one frame every 2 seconds). `caption_frames` samples every 5th frame:

| Video length | Total frames | Frames captioned | Serial API calls | Estimated time |
|---|---|---|---|---|
| 10 min | 300 | 60 | 60 | ~2 min |
| 30 min | 900 | 180 | 180 | ~6 min |
| 1 hour | 1 800 | 360 | 360 | ~12 min |

All of this happens **before** transcription. The user sees the status flip from `captioning_frames` → `transcribing` only after every frame API call has returned, so the perceived "transcription time" includes all the captioning delay.

**Pipeline order in `tasks/pipeline.py`:**
```
extract_audio     ← fast
extract_frames    ← fast
run_ocr           ← medium (local, all 1800 frames)
caption_frames    ← SLOW (360 serial gpt-4o calls, blocks here)
transcribe        ← user finally sees "Transcribing" only after captioning finishes
```

**Fix required:**  
Run `transcribe` (Whisper) immediately after `extract_audio`, in parallel with or before frame captioning. Transcription is independent of frames and should not wait for them. One option: move transcription up in the pipeline so it runs concurrently with OCR/captioning using `concurrent.futures.ThreadPoolExecutor`.

---

## Bug 3 — COSMETIC: Progress percentage goes backwards at transcribing step

**File:** `tasks/pipeline.py`

**Root cause:**  
The `progress` value assigned to the `transcribing` status (35) is lower than the value assigned to the preceding `captioning_frames` status (36):

```python
# pipeline.py:59
update_job(..., status=JobStatus.captioning_frames, ..., progress=36)

# pipeline.py:65 — runs after captioning, progress goes backwards
update_job(..., status=JobStatus.transcribing, ..., progress=35)
```

The progress bar briefly drops from 36 % back to 35 % when the transcribing step begins.

**Fix required:**  
Assign a monotonically increasing progress value to `transcribing`. Given its position in the pipeline, a value of `40` or higher is appropriate.

---

---

## Bug 4 — HIGH: `count_tokens` runs inside the "Transcribing" status window

**File:** `tasks/pipeline.py`

**Root cause:**  
After `transcribe()` returns, the pipeline calls `count_tokens(transcript_text)` before issuing the next `update_job`. This means tiktoken's tokenisation work executes while the UI still displays "Transcribing", inflating the perceived transcription time.

**Code path (`tasks/pipeline.py:67–87`):**
```python
update_job(..., status=JobStatus.transcribing, ...)   # ← UI shows "Transcribing"

json_path, txt_path = transcribe(...)                 # Whisper API — actual transcription

transcript_text = Path(txt_path).read_text(...)
token_count = count_tokens(transcript_text)           # ← tiktoken runs HERE, still "Transcribing"

update_job(..., token_count=token_count, progress=60) # ← UI only advances here
```

`count_tokens` loads the `cl100k_base` BPE encoding and tokenises the full transcript text.
On a 7-minute video the transcript might be ~2 000–4 000 tokens — fast on a warm cache,
but see Bug 5 for what happens on a cold cache in the exe.

**Fix required:**  
Move `update_job(progress=60)` to immediately after `transcribe()` returns, then call
`count_tokens` afterwards. The UI advances as soon as transcription is done.

---

## Bug 5 — HIGH: tiktoken encoding file not bundled in the exe — downloaded at runtime

**Files:** `VideoAssistant.spec`, `tasks/pipeline.py`

**Root cause:**  
`collect_data_files("tiktoken")` in the PyInstaller spec collects tiktoken's Python package
files (type stubs, `py.typed`, etc.) but **not** the BPE encoding blobs. Those are separate
binary files (~1.7 MB for `cl100k_base`) downloaded from OpenAI's CDN at first use and
cached in `~/.tiktoken/`.

When the exe runs on a machine where `~/.tiktoken/` does not yet contain the cached file,
tiktoken fetches it over the internet **synchronously inside `count_tokens`**, which runs
inside the "Transcribing" status window (Bug 4).

**Download URL:** `https://openaipublic.blob.core.windows.net/encodings/cl100k_base.tiktoken`  
**File size:** ~1.7 MB  
**Impact:** Adds 5–30+ seconds to the first run, appearing as extra "Transcribing" time.
Subsequent runs use the disk cache and are unaffected — which explains why the problem
was not seen before (the cache was already populated from running the app in development).

**Fix required:**  
Pre-download `cl100k_base.tiktoken` during the build process and bundle it inside the exe.
In `launcher.py`, set `TIKTOKEN_CACHE_DIR` to the bundled location before any imports:

```python
if getattr(sys, "frozen", False):
    os.environ["TIKTOKEN_CACHE_DIR"] = os.path.join(sys._MEIPASS, "tiktoken_cache")
```

Then add the pre-downloaded file to the spec's `datas`:
```python
("tiktoken_cache", "tiktoken_cache"),
```

---

## Bug 6 — MEDIUM: No timeout on the Whisper API call

**File:** `services/transcriber.py`

**Root cause:**  
`client.audio.transcriptions.create(...)` is called with no timeout. The OpenAI SDK's
default `httpx` timeout is very long (several minutes for audio endpoints). If the
connection stalls, the upload is slow, or the API queues the request, the pipeline
hangs indefinitely inside the "Transcribing" status with no feedback and no recovery path.

**Current code (`services/transcriber.py:21-26`):**
```python
with open(audio_path, "rb") as audio_file:
    response = client.audio.transcriptions.create(
        model="whisper-1",
        file=audio_file,
        response_format="verbose_json",
        # no timeout parameter
    )
```

**Fix required:**  
Pass an explicit `timeout` to the API call, and wrap it in a retry with backoff:
```python
response = client.audio.transcriptions.create(
    model="whisper-1",
    file=audio_file,
    response_format="verbose_json",
    timeout=120.0,  # 2 minutes — fail fast rather than hang forever
)
```

---

## Affected Files

| File | Bug |
|---|---|
| `services/transcriber.py` | Bug 1 — no chunking for large audio; Bug 6 — no timeout |
| `tasks/pipeline.py` | Bug 2 — wrong pipeline order; Bug 3 — progress regression; Bug 4 — count_tokens inside transcribing window |
| `services/frame_captioner.py` | Bug 2 — serial unbounded API calls |
| `VideoAssistant.spec` | Bug 5 — tiktoken encoding not bundled |
| `launcher.py` | Bug 5 — TIKTOKEN_CACHE_DIR not set |
