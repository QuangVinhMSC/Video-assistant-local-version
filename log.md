The app.log file is empty while a 7-minute video stays at Transcribing for more than 10 minutes. Add detailed timestamped logging to the local exe build.

Log the following:
1. app startup and selected port
2. upload received: filename and size
3. audio extraction start/end
4. extracted audio path, format, and file size in MB
5. transcription start
6. for each Whisper chunk: chunk index, chunk size MB, start time, end time
7. Whisper API timeout value
8. transcription completed
9. token counting start/end
10. summary decision start/end
11. every job status/progress update
12. full exception traceback on failure

Also verify that stdout/stderr redirection writes to %APPDATA%\VideoAssistant\logs\app.log, and add explicit logging.FileHandler to the same file so normal logger messages are written there too.