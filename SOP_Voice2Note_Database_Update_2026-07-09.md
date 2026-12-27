# Voice2Note operating procedure

| Owner | Original issue | Revised | Applies to |
| --- | --- | --- | --- |
| Michael | 9 July 2026 | 27 December 2026 | Windows intake, database updates, review and Obsidian export |

[Stack diagram](Voice2Note_Data_Flow_Diagram.md) · [Setup and reference](README.md) · [Open Voice2Note](http://127.0.0.1:8765)

Use this procedure to turn a recording, picture, document, email or web page into a searchable note and verify the result. **SQLite is the system of record. A configured Obsidian export can happen before you review the note.** Check the vault destination before importing sensitive material. Approval changes local status. There is no current Notion publishing step.

## 1. Prepare the workstation

Run commands from `C:\Users\micha\DEV\voice2note`. The launchers use `.\.venv\Scripts\python.exe`. On a new workstation or after dependencies change, run `.\setup.ps1` with Python 3.13 installed. It installs the locked Python packages. Follow the [installation checks](README.md#installation-and-environment-checks) for external tools.

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
Test-Path .\.venv\Scripts\python.exe
Test-Path .\tools\ffmpeg\bin\ffprobe.exe
Test-Path .\tools\ffmpeg\bin\ffmpeg.exe
ollama list
```

- For local summaries, set `VOICE2NOTE_LOCAL_AI_ENABLED=true` and `OLLAMA_MODEL=qwen2.5:3b` in `.env`. For photo descriptions use `OLLAMA_VISION_MODEL=gemma3:4b`, the default. Keep `OLLAMA_BASE_URL=http://127.0.0.1:11434` for local processing.
- Install missing models with `ollama pull qwen2.5:3b` or `ollama pull gemma3:4b`. Windows OCR needs an installed OCR language and works independently of Ollama. The speech model is Faster Whisper `base` on CPU using `int8`.
- Confirm the Obsidian folder in `obsidian_export.json` or its override `VOICE2NOTE_OBSIDIAN_DIR`. The configured folder is `C:\Users\micha\Documents\ObsidianRoot\Voice to Notes\Notes`. Its vault must contain a `.obsidian` directory.
- After an update, let active imports finish and restart the affected processes. Reload the browser. Keep `.env`, OAuth files, recordings and the database private.

## 2. Start only the processes you need

Check existing processes first. Windows may start the Drive watcher at sign-in. A virtual environment can show both a launcher and its child for one invocation. Compare parent IDs and command lines before starting a second copy.

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -match 'watch_intake\.py|gmail_intake\.py|uvicorn app:app' } |
    Select-Object ProcessId, ParentProcessId, CommandLine
Test-Path "G:\My Drive\Transcribeit"
```

| Need | Command in its own PowerShell window | Check |
| --- | --- | --- |
| Web intake and review | `.\start_app.ps1` | Open [the local app](http://127.0.0.1:8765) and check `Invoke-RestMethod http://127.0.0.1:8765/api/stats`. |
| Automatic Drive intake | `.\start_watcher.ps1` | Start only with the folder mounted and no existing watcher. Verify a source appears in Intake. |
| Optional Gmail collection | `.\start_gmail_watcher.ps1` | Complete [OAuth setup](README.md#optional-gmail-intake) first. Confirm the configured query before polling. |

Keep manually started windows open. After imports finish, stop each foreground process with Ctrl+C. A PID file alone cannot establish watcher health. Browser uploads work independently of the watchers.

## 3. Choose the intake route

| Source | Procedure | Expected result |
| --- | --- | --- |
| Files and public links | Open **Intake**, add files or one public URL per line, optionally enter a title, category and tags, then select **Process intake**. | A package with separate source results. Each successful source links to a note. |
| Photo with a scene description | Upload the picture directly. Under **Photo processing**, choose **Read text and describe photos locally with Ollama**. | Gemma describes the first frame or page. Windows OCR adds visible text when present. A text-free picture can still produce a note. |
| Receipt, screenshot or scan | Use **Read visible text locally** for text alone. Export image-only PDF pages to image files first. | OCR reads multi-page TIFFs in order. The default mode needs readable text. |
| Drive | Place a finished file directly in `G:\My Drive\Transcribeit`. Wait for sync, polling and size checks. | The watcher copies the file into a local package. It moves the Drive original to `processed` or `failed` based on the main source. Subfolders are ignored. |
| Saved mail or Gmail | Upload a saved `.eml` or use the authorized collector. With the default query apply the `Voice2Note` label. | Inspect the body and each supported attachment separately. The Gmail processed label alone does not establish successful extraction. |

**Image descriptions apply only to direct picture uploads.** Drive, Gmail and saved-email attachments use OCR alone. To describe a photo from one of those routes, upload the picture itself and check for an existing note first. A new upload can create another note.

### Format and size checks

- Media accepts MP3, WAV, M4A, MP4, AAC, MOV, MPEG and MPG. Only the audio track is transcribed. The 32,000-byte minimum is a size check. Recordings over one hour are split as needed.
- Pictures accept JPG, JPEG, JPE, JFIF, PNG, APNG, WebP, GIF, BMP, TIF, TIFF, HEIC, HEIF and AVIF. Animated images use the first frame. Limits are 64 megapixels per page, 50 pages and 160 megapixels total.
- Documents accept PDF with selectable text, DOCX, TXT, MD, CSV, JSON, LOG, RTF, HTML, HTM and EML. Select **All files** for LOG or RTF if needed. Ordinary document text must contain at least 20 cleaned characters. Short image text is allowed.
- File uploads and Drive imports are capped at 500 MiB each. Use trusted public HTTP(S) links only. Web retrieval is limited to 20 MiB and does not execute page scripts. A TXT file containing only a URL triggers web capture and links to a generated Markdown file.

### Legacy audio inbox

Use only for a one-time pass over `inbox_audio`. Supply a numeric filename such as `Recording 647.wav` and an MP3, WAV, M4A, MP4 or AAC file. Run `.\.venv\Scripts\python.exe .\main.py`. This route skips intake packages. Check `output\processed_inbox_audio` or `output\failed_inbox_audio` and result JSON in `output\state`. The Drive watcher does not use this inbox.

## 4. Verify the database update and review the note

1. In **Intake**, open the package. Check every source, including warnings on completed sources. A mixed outcome is `needs_review`. A wholly failed package is `failed`. If processing persists, inspect logs before resubmitting.
2. Search for a distinctive phrase and follow the note link. Compare the transcript or extracted text against the original. Check names, numbers, dates, OCR artifacts and any invented visual details.
3. In **Notes**, review the summary, lessons and supporting quotes. Use **Edit note** to correct the content. Confirm who owns each follow-up. `action` means your commitment, `waiting_on` means another person's response, and `suggested` is optional.
4. In **Tasks**, check the project and choose `inbox`, `next`, `done` or `dismissed`. Create projects in **Projects**. Reopen the note to verify saved changes.
5. Select **Approve** for reviewed notes, leave uncertain notes in `review`, or **Archive** inactive notes. Check export separately.

### Persistence and reprocessing

`data\voice2note.db` holds packages, sources, tags, search data, notes, lessons, tasks and projects. `intake_sources.note_id` links to `notes.id`. The note's `source_id` controls replacement. **Reusing a source ID replaces extracted tasks and lessons and can discard manual work.** Record edits and back up first. Keep the original file until the result has been verified.

| Artifact | Location |
| --- | --- |
| Stored source copies | `data\intake\package_######` |
| Media backup and transcript | `output\audio_backups` and `output\raw_transcripts` |
| Generated working Markdown | `output\structured_notes` |
| Media review records and watcher state | `output\review_queue` and `output\state` |
| Processing log | `logs\voice2note.log` |

For maintenance, let imports finish, stop writers and make a dated copy of the database and source files before any repair. Include the vault separately if you need to preserve exported edits. Never overwrite the live database to troubleshoot a single failed import. Run this read-only check from the project directory.

```powershell
.\.venv\Scripts\python.exe -c "import sqlite3; db=sqlite3.connect('file:data/voice2note.db?mode=ro', uri=True); print(db.execute('PRAGMA quick_check').fetchall()); db.close()"
```

Expect `[('ok',)]`. If the check reports errors, stop imports, preserve the files and investigate before resuming. A passing check establishes database consistency only.

## 5. Verify the Obsidian copy

1. Check **Notes → Obsidian** for the export path, status and error. Open the Markdown file and confirm it matches the expected source. SQLite saves first, so an export failure can coexist with successful intake.
2. For a failed export, restore access to the configured vault and check write permissions and hard-link support. Choose **Export to Obsidian**. An already exported note is never automatically overwritten or recreated, even after edits, approval or reprocessing.
3. Review `Master_Actions_Linked.md` at the vault root. This separate dashboard refreshes on app startup, note export and web edits to notes or tasks. Obsidian check marks stay in the dashboard. Update task status in Voice2Note for a database change.
4. If the dashboard is stale, inspect the log and run `.\.venv\Scripts\python.exe .\obsidian_dashboard.py`. Preserve personal content outside the managed block. Investigate damaged markers or unfamiliar content before attempting repairs.

## 6. Recover and validate

| Symptom | Next action |
| --- | --- |
| No incoming file | Check the mount, extension, root folder, file size and active watcher. A growing or empty file can hold up later files. Inspect `output\state\intake_locks` and the PID file. Never remove an active lock. |
| Interrupted or queued source | Check `Get-Content .\logs\voice2note.log -Tail 40`, package, notes and archives. There is no automatic queue recovery. Resubmit only after checking for an existing result. |
| Media failure | Check the original plays, meets the size threshold and contains speech. Verify FFprobe, FFmpeg and storage space. |
| Missing OCR or description | Check Windows OCR language support, crop or sharpen the text, confirm the upload mode and run `ollama list`. A vision failure may leave a completed text-only note with a warning. |
| Missing summary or follow-up | Check the enrichment flag, `ollama list`, source content and processing issues. Verify commitments manually against the original. |

After a software update run `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. For an operational check, use a non-sensitive spoken phrase and a clearly labeled photo with a known object. Confirm search, source links, note accuracy and export status. A live test creates real records and may publish to the configured vault.
