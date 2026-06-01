Step Frame Processing

1. Extract representative frames
   - MVP: 1 frame every 2 seconds
   - Later: scene-change detection

2. Save frame with timestamp
   - frame_000001.jpg
   - timestamp: 00:00:02

3. Optional OCR
   - extract text from slides/screens/videos

4. Optional visual caption
   - describe what appears in the frame

5. Merge with transcript
   - match frame timestamp with transcript chunk

6. Use in QA
   - if user asks visual question, retrieve relevant frame info