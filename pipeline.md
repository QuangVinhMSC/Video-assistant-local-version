# Pipeline Documentation

Complete technical reference for how Video Assistant processes a video and answers questions.

---

## Overview

The pipeline has two phases:

1. **Ingestion** — a one-time background job that processes the uploaded video into a searchable index
2. **Q&A** — a per-question pipeline that retrieves relevant context and synthesizes a timestamped answer

---

## Phase 1 — Video Ingestion

Triggered on upload. Runs in a single background thread (`ThreadPoolExecutor(max_workers=1)`). Job status is tracked in SQLite and polled by the frontend every 3 seconds.

```
Upload
  └─ Step 1:  Extract audio
  └─ Step 2:  Transcribe
  └─ Step 3:  Count tokens
  └─ Step 4:  Summarize          (conditional)
  └─ Step 5:  Extract frames     (optional)
  └─ Step 6:  Run OCR            (optional)
  └─ Step 7:  Caption frames     (optional)
  └─ Step 8:  Chunk transcript
  └─ Step 9:  Attach frames      (optional)
  └─ Step 10: Reconcile chunks   (optional)
  └─ Step 11: Embed & store
  └─ Step 12: Extract topics
  └─ Ready
```

---

### Step 1 — Extract audio

**File:** `services/extractor.py`  
**Tool:** ffmpeg (bundled in `bin/ffmpeg.exe`)

```
Input:  video.{ext}
Output: audio.wav  (16 kHz, mono, 16-bit PCM)
```

Converts the video to a fixed-format WAV optimised for Whisper. The audio track is the only input needed for transcription; the video file is kept on disk for frame extraction.

---

### Step 2 — Transcribe

**File:** `services/transcriber.py`  
**Model:** OpenAI `whisper-1`  
**Timeout:** 120 seconds per API call

```
Input:  audio.wav
Output: transcript.json   — list of {start, end, text} segments
        transcript.txt    — plain text, one segment per line
```

**Chunking logic:** The Whisper API rejects files larger than 25 MB. At 16 kHz 16-bit mono, that limit is reached at ~13.7 minutes. If `audio.wav` exceeds 24 MB, ffmpeg splits it into 10-minute segments (`audio_chunks/chunk_000.wav`, etc.), each is transcribed separately, and the resulting segments are stitched back with correct absolute timestamps.

```
file size ≤ 24 MB → single Whisper call
file size  > 24 MB → split into 10-min chunks → N Whisper calls → stitch
```

---

### Step 3 — Count tokens

**File:** `services/transcriber.py`  
**Library:** `tiktoken`, encoding `cl100k_base`

```
Input:  transcript.txt
Output: token_count (integer)
```

Runs in a separate thread with a 15-second timeout. If tiktoken fails or times out, falls back to `len(text) // 4`. The result determines whether summarization is needed (threshold: 20 000 tokens).

---

### Step 4 — Summarize *(conditional)*

**File:** `services/summarizer.py`  
**Model:** configurable — default `gpt-5.5`  
**Condition:** only runs if `token_count > 20 000`

```
Input:  transcript.txt
Output: summary.md
```

Produces a structured markdown document with fixed sections:

- Overview
- Main Topics
- Key Concepts
- Important Details
- Step-by-step Process
- Examples Mentioned
- Possible User Questions
- Important Timestamps

When present, `summary.md` is used as the global context for Q&A instead of the full transcript. This keeps the context window manageable for long videos.

---

### Step 5 — Extract frames *(optional)*

**File:** `services/extractor.py`  
**Tool:** ffmpeg  
**Rate:** 0.5 fps (one frame every 2 seconds)  
**Toggle:** `extract_video` field on the job (set at upload time)

```
Input:  video.{ext}
Output: frames/frame_000001.jpg
        frames/frame_000002.jpg
        ...
        frames/index.json   — [{frame_id, timestamp, path, ocr_text, caption}]
```

If frame extraction fails (e.g. video has no video track), the pipeline continues with audio-only mode.

---

### Step 6 — Run OCR *(optional)*

**File:** `services/frame_ocr.py`  
**Library:** `pytesseract` + `Pillow`  
**Condition:** runs if frame extraction succeeded and pytesseract is installed

```
Input:  frames/index.json
Output: frames/index.json (mutated — adds ocr_text to each entry)
```

Runs Tesseract on every frame. Entries with fewer than 10 characters of detected text are discarded. Errors on individual frames are silently skipped.

---

### Step 7 — Caption frames *(optional)*

**File:** `services/frame_captioner.py`  
**Model:** configurable — default `gpt-4o`  
**Rate:** every 5th frame (i.e. one frame every 10 seconds of video)

```
Input:  frames/index.json
Output: frames/index.json (mutated — adds caption to sampled entries)
```

Each sampled frame is base64-encoded and sent to the vision API with the prompt:

> *"Describe what is shown in this video frame in one to two sentences. Focus on text, diagrams, demonstrations, or anything visually informative. If the frame shows nothing noteworthy (talking head, blank screen), respond with null."*

Frames where the model returns `null` are not annotated. API errors on individual frames are silently skipped.

---

### Step 8 — Chunk transcript

**File:** `services/chunker.py`  
**Parameters:** `CHUNK_SIZE = 750` tokens, `OVERLAP = 125` tokens  
**Token estimation:** `len(text) // 4` (no tiktoken dependency)

```
Input:  transcript.json
Output: list of chunk dicts
        {chunk_id, start, end, text, token_count}
```

Sliding window over transcript segments:

1. Accumulate segments into a buffer, tracking approximate token count
2. When buffer reaches 750 tokens, flush as a chunk
3. Trim the buffer from the front until it is below 125 tokens (overlap budget)
4. Continue from the next segment

The final partial buffer is always flushed as the last chunk.

---

### Step 9 — Attach frames to chunks *(optional)*

**File:** `services/chunker.py`

```
Input:  chunks, frames/index.json
Output: chunks (mutated — adds frames list to each chunk)
```

Each chunk receives a list of frames whose timestamp falls within `[chunk.start, chunk.end]`. Each frame entry contains `frame_id`, `timestamp`, `ocr_text`, and `caption`.

---

### Step 10 — Reconcile chunks *(optional)*

**File:** `services/frame_reconciler.py`  
**Model:** configurable — default `gpt-4o-mini`  
**Condition:** runs per chunk that has at least one frame with OCR text or caption

```
Input:  chunks with frames attached
Output: chunks (mutated — adds corrected_text and visual_correction where relevant)
```

For each qualifying chunk, sends the transcript text and visual frame evidence to the LLM:

> *"Decide whether the visual evidence reveals a meaningful error or gap in the transcript — for example, a mishearing of an on-screen term, a command name, a proper noun, or technical text that the speech-to-text model got wrong."*

The model returns `has_correction: true/false`. When true, the chunk gains:
- `corrected_text` — the full corrected transcript text
- `visual_correction.reason` — explanation of what the OCR/caption showed vs. what was heard

---

### Step 11 — Embed & store

**File:** `services/vector_store.py`  
**Model:** OpenAI `text-embedding-3-small` (1536 dimensions)  
**Index:** FAISS `IndexFlatIP` (inner product after L2 normalisation = cosine similarity)

```
Input:  chunks
Output: chunks.json   — chunk metadata without embeddings
        faiss.index   — FAISS binary index
```

All chunk texts are embedded in a single batched API call. Vectors are L2-normalised before being added to the index. Both files are written to the job directory on disk.

If FAISS is unavailable (import error), falls back to a NumPy `.npy` file with brute-force cosine similarity at query time.

---

### Step 12 — Extract topics

**File:** `services/topic_extractor.py`  
**Model:** configurable — default `gpt-4o-mini`

```
Input:  summary.md (if exists) or transcript.txt
Output: parent_topic, main_topic, topic_confidence (stored in DB)
```

Classifies the video into a broad domain (`parent_topic`) and a specific subject (`main_topic`). Retries once on JSON parse failure.

---

### Job status progression

| Status | Progress | Description |
|---|---|---|
| `uploaded` | 5% | File received, job created |
| `extracting_audio` | 10–20% | ffmpeg audio extraction |
| `transcribing` | 25–44% | Whisper API in progress |
| `counting_tokens` | 46% | tiktoken running |
| `summarizing` | 48–58% | Summary generation (conditional) |
| `extracting_frames` | 62–65% | ffmpeg frame extraction |
| `running_ocr` | 66% | Tesseract OCR |
| `captioning_frames` | 68% | gpt-4o frame captions |
| `chunking` | 75% | Transcript chunking |
| `embedding` | 88–90% | FAISS embedding |
| `ready` | 100% | Pipeline complete |
| `failed` | — | Unrecoverable error (see `error` field) |
| `interrupted` | — | App was closed mid-run |

---

## Phase 2 — Q&A Pipeline

Triggered per question. Runs synchronously inside the FastAPI request handler.

```
Question
  └─ Step 1: Classify question
  └─ Step 2: Embed retrieval query
  └─ Step 3: Retrieve top-5 chunks (FAISS)
  └─ Step 4: Initial answer
  └─ Step 5: Web search          (conditional)
  └─ Step 6: Final answer
  └─ Save turn to conversation history
```

---

### Step 1 — Classify question

**Model:** selected at chat time (default `gpt-4o-mini`)

Classifies the question and produces a search-optimised retrieval query:

```json
{
  "question_type": "video_specific | conceptual_explanation | how_to | fact_check | ...",
  "needs_video_evidence": true,
  "needs_external_search": false,
  "retrieval_query": "concise rephrasing for semantic search (max 15 words)"
}
```

The `retrieval_query` is used for embedding lookup — often a better match than the raw question.

---

### Step 2 & 3 — Embed and retrieve

**Model:** OpenAI `text-embedding-3-small`

The retrieval query is embedded with the same model used during ingestion. The query vector is L2-normalised, then a FAISS inner-product search returns the top-5 most semantically similar chunks.

Each retrieved chunk includes its transcript text, timestamps, and any attached frame OCR / captions.

---

### Step 4 — Initial answer

**Model:** selected at chat time  
**Context:** global context (summary or full transcript) + top-5 retrieved chunks

The LLM is prompted as a domain expert. Rules:
- Do not simply copy from the transcript
- Combine video evidence with expert understanding
- If the question requires laws, prices, versions, or current data — set `need_search: true`

```json
{
  "answer": "...",
  "need_search": false,
  "search_query": null,
  "confidence": "high",
  "used_chunks": ["chunk_003", "chunk_004"]
}
```

---

### Step 5 — Web search *(conditional)*

**Engine:** DuckDuckGo (via `duckduckgo_search`)  
**Condition:** `need_search: true` AND `search_query` is non-null

Performs a web search for up to 5 results. Failures are silently swallowed — the pipeline continues with empty search results.

---

### Step 6 — Final answer

**Model:** selected at chat time  
**Context:** global context + retrieved chunks + initial answer + conversation history + search results

Synthesizes the final response. Output structure:

```json
{
  "answer": "Full answer text",
  "based_on_video": ["point supported by video", "..."],
  "expert_explanation": ["expert context not in video", "..."],
  "relevant_timestamps": ["02:05-03:00", "..."],
  "search_note": "note about search results used, or null",
  "confidence": "high | medium | low"
}
```

Conversation history (last 5 turns) is included in the prompt so follow-up questions are coherent.

---

## Data model

### Job record (SQLite `jobs` table)

| Field | Description |
|---|---|
| `job_id` | UUID hex — primary key |
| `status` | Current pipeline status string |
| `progress` | 0–100 integer |
| `error` | Error message if status = `failed` |
| `video_path` | Absolute path to uploaded video |
| `audio_path` | Absolute path to extracted WAV |
| `frames_index_path` | Absolute path to `frames/index.json` |
| `job_dir` | Absolute path to job working directory |
| `transcript_path` | Path to `transcript.json` |
| `transcript_txt_path` | Path to `transcript.txt` |
| `transcript_token_count` | Exact or estimated token count |
| `summary` | Boolean — was summarization triggered |
| `summary_path` | Path to `summary.md` |
| `context_mode` | `full_transcript` or `summary_plus_retrieval` |
| `chunk_count` | Number of chunks produced |
| `parent_topic` | Broad domain (e.g. `art`) |
| `main_topic` | Specific subject (e.g. `drawing techniques`) |
| `topic_confidence` | `high`, `medium`, or `low` |
| `extract_video` | Boolean — were frame steps enabled |
| `openai_api_key` | Key used for this job |
| `model_summarize` | Model used for summarization |
| `model_topic` | Model used for topic extraction |
| `model_frame_caption` | Model used for frame captioning |
| `model_frame_reconcile` | Model used for chunk reconciliation |

### Job directory layout

```
%APPDATA%\VideoAssistant\uploads\<job_id>\
├── video.mp4
├── audio.wav
├── audio_chunks\          (only for long videos)
│   ├── chunk_000.wav
│   └── chunk_001.wav
├── transcript.json
├── transcript.txt
├── summary.md             (only if token_count > 20 000)
├── chunks.json
├── faiss.index
└── frames\                (only if extract_video = true)
    ├── frame_000001.jpg
    ├── frame_000002.jpg
    ├── ...
    └── index.json
```

---

## API endpoints

| Method | Path | Description |
|---|---|---|
| `POST` | `/upload` | Upload video, create job, start pipeline |
| `GET` | `/status/{job_id}` | Poll job state |
| `POST` | `/ask/{job_id}` | Ask a question about a processed video |
| `GET` | `/config` | Returns `requires_api_key` and `openai_key_saved` |
| `POST` | `/config/openai-key` | Save OpenAI key to `config.json` |
| `DELETE` | `/config/openai-key` | Remove saved key |

### Key resolution order (upload and ask)

```
1. X-OpenAI-Key request header
2. OPENAI_API_KEY environment variable
3. %APPDATA%\VideoAssistant\config.json
```

---

## OpenAI API calls summary

| Step | Model | Calls per video |
|---|---|---|
| Transcription | `whisper-1` | 1 (or N if audio > 24 MB) |
| Summarization | `gpt-5.5` (configurable) | 1 (conditional) |
| Frame captioning | `gpt-4o` (configurable) | ~1 per 10s of video |
| Chunk reconciliation | `gpt-4o-mini` (configurable) | 1 per chunk with frames |
| Topic extraction | `gpt-4o-mini` (configurable) | 1 |
| Embeddings (ingestion) | `text-embedding-3-small` | 1 (batched) |
| **Per question** | | |
| Classification | selected model | 1 |
| Embed query | `text-embedding-3-small` | 1 |
| Initial answer | selected model | 1 |
| Final answer | selected model | 1 |
