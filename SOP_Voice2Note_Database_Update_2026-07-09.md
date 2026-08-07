# SOP: Voice2Note Final Report and Database Update

**Effective date:** 2026-07-09  
**System owner:** Michael  
**System location:** `C:\Users\micha\DEV\voice2note`  
**Primary database:** `C:\Users\micha\DEV\voice2note\data\voice2note.db`  
**Local web app:** `http://127.0.0.1:8765`

## Purpose

This SOP defines the current Voice2Note process for converting voice recordings into reviewed notes, lessons, and action items. The current organization is local-first: recordings are processed on the Windows computer, all results are written to SQLite first, and approved notes are synced to Notion only when explicitly requested from the local web interface.

## Scope

Use this SOP for routine processing of supported voice-note audio files, review of generated notes, local database verification, and optional Notion synchronization.

Supported intake formats:

- `.mp3`
- `.wav`
- `.m4a`
- `.mp4`
- `.aac`

Files smaller than 32,000 bytes fail the current basic audio-quality check and should be reviewed before reprocessing.

## System Overview

Voice2Note uses these local components:

- Faster Whisper for local speech-to-text transcription.
- Ollama with `qwen2.5:3b` for summary, lesson, and action extraction.
- SQLite as the operational system of record.
- FastAPI and a local browser interface for review, approval, task edits, project assignment, archiving, and Notion sync.
- A Google Drive watcher for automatic intake from `G:\My Drive\Transcribeit`.

The system does not treat Notion as the first database of record. Notion is a collaboration and planning destination for approved notes after local review.

## Folder Organization

Project paths:

```text
Project root:        C:\Users\micha\DEV\voice2note
Python runtime:      C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe
Local database:      C:\Users\micha\DEV\voice2note\data\voice2note.db
Manual inbox:        C:\Users\micha\DEV\voice2note\inbox_audio
Drive intake:        G:\My Drive\Transcribeit
Raw transcripts:     C:\Users\micha\DEV\voice2note\output\raw_transcripts
Structured notes:    C:\Users\micha\DEV\voice2note\output\structured_notes
Review state:        C:\Users\micha\DEV\voice2note\output\review_queue
Run state:           C:\Users\micha\DEV\voice2note\output\state
Logs:                C:\Users\micha\DEV\voice2note\logs
```

After processing, files are organized as follows:

```text
Original Drive file   -> G:\My Drive\Transcribeit\processed
Failed Drive file     -> G:\My Drive\Transcribeit\failed
Successful inbox file -> output\processed_inbox_audio
Failed inbox file     -> output\failed_inbox_audio
Audio backup          -> output\audio_backups
Raw transcript        -> output\raw_transcripts
Structured note       -> output\structured_notes
SQLite database       -> data\voice2note.db
```

## Daily Startup

Open two separate PowerShell windows.

In the first window, start the local web app:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
.\start_app.ps1
```

Open the interface:

```text
http://127.0.0.1:8765
```

In the second window, start the Google Drive intake watcher:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
.\start_watcher.ps1
```

Keep both PowerShell windows open during normal operation. Press `Ctrl+C` in each window to stop the process.

Do not start the app or watcher with bare `python` commands. Always use the project scripts so Windows uses the correct virtual environment.

## Processing Workflow

1. Place audio in `G:\My Drive\Transcribeit` for automatic intake, or place it in `C:\Users\micha\DEV\voice2note\inbox_audio` for manual processing.
2. The watcher copies Drive intake files into the local inbox.
3. Voice2Note checks audio size and availability, backs up audio, and splits recordings longer than one hour when required.
4. Faster Whisper transcribes the audio locally.
5. Voice2Note writes the raw transcript to `output\raw_transcripts`.
6. The cleaned transcript is sent to local Ollama for structured extraction.
7. Ollama returns JSON containing a summary, lessons learned, and actions.
8. Voice2Note validates and normalizes the extracted data.
9. Voice2Note writes a structured Markdown note to `output\structured_notes`.
10. Voice2Note saves the note, lessons, actions, project associations, status, and sync metadata to SQLite.
11. The local web app displays the processed note for review.

## Manual Processing

Use manual processing when files are already in the local inbox or when the watcher is not running.

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" ".\main.py"
```

The command exits when the local inbox is empty.

## Review and Approval

Use the local web app for all normal review work.

The transcription-ready stage begins after Voice2Note has created the raw transcript, structured note, and SQLite record. At this point, the operator reviews the note package before deciding whether it should become an approved note.

Transcription-ready review flow:

```text
Review note
  -> Edit tasks/projects as needed
  -> Approve note?
       |-- No  -> Archive or leave unapproved
       `-- Yes -> Approved local note, eligible for explicit Notion sync
```

1. Open `http://127.0.0.1:8765`.
2. Review the **Notes** list.
3. Open each new note and inspect:
   - summary
   - lessons learned
   - extracted actions
   - transcript
   - status
   - Notion sync state
4. Edit task status or project assignment in the **Tasks** view as needed.
5. Create or adjust projects in the **Projects** view as needed.
6. Approve the note only when the generated content is accurate enough to sync or retain as a final reviewed note.
7. Archive notes that should remain local but no longer need active review.

## SQLite Database Update Rules

SQLite is the system of record. The active database is:

```text
C:\Users\micha\DEV\voice2note\data\voice2note.db
```

Primary tables:

- `notes` stores source metadata, transcripts, summaries, status, issues, and Notion sync metadata.
- `lessons` stores extracted lessons in display order.
- `tasks` stores extracted actions, confidence, status, Notion sync metadata, and optional project assignment.
- `projects` stores local project names and active state.

Relationships:

```text
notes.id
  |-- lessons.note_id
  `-- tasks.note_id

projects.id
  `-- tasks.project_id
```

Reprocessing the same `source_id` updates the existing note and replaces its extracted lessons and tasks. It should not create duplicate child rows.

Avoid manual row edits while a recording is actively processing.

## Notion Sync Procedure

Notion sync is optional and explicit. Only approved notes should be synced.

1. Open the local web app.
2. Open the note.
3. Confirm the note status is `approved`.
4. Select **Sync to Notion**.
5. Confirm the sync result message.
6. If a Notion page URL is shown, open it only after confirming the local sync status is `synced`.

The note sync creates or updates one row in `Voice Notes - Inbox` with these fields:

- `Note`
- `Title `
- `Transcript`
- `Summary`
- `Lessons learned`
- `Actions`
- `Recorded`
- `Source`
- `Status`
- `Allocation`
- `Tags`

Actions are written into the note's `Actions` property as checklist-style lines. Lessons are written into `Lessons learned` as bullet lines.

The local SQLite row records the Notion page ID, page URL, sync status, sync timestamp, and error text. Repeated syncs update the same Notion page when local page metadata is present. If local page metadata is missing, Voice2Note searches by the full note title and recording-number suffix before creating a new page.

Individual task rows sync to `Actions - Voice Notes` when `NOTION_TASKS_DATA_SOURCE_ID` is configured and the target database is shared with the `voice2note` integration. Each row includes Action, Status, Source, Confidence, Recorded, its Voice Note relation, and the locally assigned project in the `Project Name` text field.

## Verification Checks

Use these checks when starting the system, troubleshooting, or validating a database update.

Check the local app:

```powershell
Invoke-RestMethod "http://127.0.0.1:8765/api/stats"
Get-NetTCPConnection -LocalPort 8765 -State Listen
```

Check the watcher:

```powershell
$watcherPid = Get-Content ".\output\state\watch_intake.pid"
Get-Process -Id $watcherPid
```

Check the database file:

```powershell
Test-Path ".\data\voice2note.db"
```

Check Ollama and the local model:

```powershell
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" --version
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" list
Invoke-RestMethod "http://127.0.0.1:11434/api/tags"
```

The model list should include:

```text
qwen2.5:3b
```

Run automated tests after code or schema changes:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" -m unittest discover -s tests -v
```

## Troubleshooting

### Local App Does Not Open

Run `start_app.ps1` in a visible PowerShell window and read the startup error. Confirm port `8765` is not already occupied.

### Watcher Exits Immediately

Confirm `G:\My Drive\Transcribeit` is mounted and accessible. Check `output\state\watch_intake.pid`; another watcher may already be running.

### Local AI Enrichment Is Missing

Confirm Ollama is running, `.env` has `VOICE2NOTE_LOCAL_AI_ENABLED=true`, and `OLLAMA_MODEL=qwen2.5:3b` names an installed local model.

### Audio Processing Fails

Check that `tools\ffmpeg\bin\ffmpeg.exe` and `tools\ffmpeg\bin\ffprobe.exe` exist. Review the newest files under `output\state`, `output\review_queue`, and `logs`.

### Notion Sync Fails

Confirm the note is approved before syncing. Check `.env` for `NOTION_VOICE_NOTES_DATA_SOURCE_ID`, `NOTION_API_VERSION`, and the local Notion token. Review the note's sync error text in the local app.

## Change Summary

This update replaces the older direct final-report database-update framing with the current Voice2Note organization:

- SQLite is the first and authoritative database.
- The local web app is the review and approval interface.
- Notion sync is explicit, optional, and limited to approved notes.
- Audio, transcripts, structured notes, processed files, failures, state, and logs are organized under the current project paths.
- Reprocessing updates an existing `source_id` instead of creating duplicate note, lesson, or task records.
