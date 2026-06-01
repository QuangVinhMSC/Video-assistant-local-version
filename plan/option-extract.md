# Option: Extract Video Frames

## Goal

Add a user-facing toggle on the upload screen: **"Extract video frames"** (default: on).

- **On (default):** full pipeline runs as today — frame extraction, OCR, captioning, reconciliation, then audio processing.
- **Off:** pipeline skips all frame-related steps and processes audio only — faster, lower cost, no visual context in answers.

---

## Affected Pipeline Steps

| Step | When on | When off |
|---|---|---|
| extract_audio | always | always |
| extract_frames | runs | **skipped** |
| running_ocr | runs | **skipped** |
| captioning_frames | runs | **skipped** |
| transcribing | always | always |
| summarizing | conditional | conditional |
| chunking | always | always |
| attach_frames_to_chunks | runs | **skipped** |
| reconcile_chunks | runs | **skipped** |
| embedding | always | always |
| extract_topics | always | always |

---

## Changes Required

### 1. `models/job.py`

Add one field to `JobState`:

```python
extract_video: bool = True
```

No enum change needed.

---

### 2. `db.py`

Add `extract_video` to `_NEW_COLUMNS` so existing databases are migrated automatically:

```python
_NEW_COLUMNS = {
    ...
    "extract_video": "BOOLEAN NOT NULL DEFAULT 1",
}
```

---

### 3. `routers/video.py`

Accept the new form field and forward it to `create_job`:

```python
extract_video: bool = Form(True),
```

Pass it when creating the job:

```python
create_job(
    job_id, str(video_path), str(job_dir),
    ...
    extract_video=extract_video,
)
```

---

### 4. `tasks/pipeline.py`

Read `extract_video` from job config and gate all frame steps behind it:

```python
extract_video = job_config.extract_video

if extract_video:
    update_job(job_id, status=JobStatus.extracting_frames, ...)
    index_path = extract_frames(...)
    ...run_ocr, caption_frames...
else:
    index_path = None
```

The existing `if index_path:` guards on `attach_frames_to_chunks` and `reconcile_chunks` already skip those steps when `index_path` is `None`, so those blocks need no changes.

---

### 5. `frontend/src/api.js`

Add `extract_video` to the `uploadVideo` FormData:

```js
export async function uploadVideo(file, pipelineModels = {}, extractVideo = true) {
  const form = new FormData();
  form.append("file", file);
  form.append("extract_video", extractVideo ? "true" : "false");
  form.append("model_summarize", ...);
  ...
}
```

---

### 6. `frontend/src/views/UploadView.jsx`

**Add state:**

```jsx
const [extractVideo, setExtractVideo] = useState(true);
```

**Add toggle inside the Advanced settings panel**, above the model selectors:

```jsx
<div className="flex items-center justify-between gap-4">
  <label className="text-xs text-gray-600 w-40">Extract video frames</label>
  <input
    type="checkbox"
    checked={extractVideo}
    onChange={(e) => setExtractVideo(e.target.checked)}
    className="h-4 w-4 accent-violet-600"
  />
</div>
```

**Conditionally hide frame-related model selectors** when `extractVideo` is false:

The two steps that become irrelevant when frames are off are `frame_caption` and `frame_reconcile`. Filter them out of the rendered list:

```jsx
const visibleSteps = extractVideo
  ? PIPELINE_STEPS
  : PIPELINE_STEPS.filter(({ key }) => key !== "frame_caption" && key !== "frame_reconcile");
```

Render `visibleSteps` instead of `PIPELINE_STEPS`.

**Pass `extractVideo` into the upload call:**

```jsx
const data = await uploadVideo(file, pipelineModels, extractVideo);
```

---

## File Changes Summary

| File | Change |
|---|---|
| `models/job.py` | Add `extract_video: bool = True` field |
| `db.py` | Add `"extract_video": "BOOLEAN NOT NULL DEFAULT 1"` to `_NEW_COLUMNS` |
| `routers/video.py` | Accept `extract_video: bool = Form(True)`, pass to `create_job` |
| `tasks/pipeline.py` | Gate frame steps behind `if job_config.extract_video` |
| `frontend/src/api.js` | Add `extractVideo` param, append to FormData |
| `frontend/src/views/UploadView.jsx` | Add toggle, hide frame model selectors when off |
