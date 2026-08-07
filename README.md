# Voice2Note

Voice2Note is a local-first voice-note processing application for Windows. It
watches a Google Drive intake folder, transcribes audio locally, uses a local
language model to extract summaries, lessons, and actions, and stores the
results in SQLite.

The browser interface is available only on the local computer. The processing
pipeline always writes to SQLite first. Approved notes can then be synced to
Notion explicitly from the local interface.

## Current Stack

| Component | Version / configuration | Role |
| --- | --- | --- |
| Python | 3.13.9, 64-bit | Pipeline, watcher, API, and storage runtime |
| Faster Whisper | 1.2.1, `base`, CPU `int8` | Local speech-to-text transcription |
| CTranslate2 | 4.7.1 | Optimized inference engine used by Faster Whisper |
| Ollama | 0.30.11, local API on port `11434` | Local language-model runtime |
| Qwen2.5 | `qwen2.5:3b`, Q4_K_M, 1.9 GB | Summary, lesson, and action extraction |
| SQLite | Python standard-library driver | Local relational system of record |
| FastAPI | 0.138.1 | Local JSON API |
| Uvicorn | 0.49.0, bound to `127.0.0.1:8765` | Local ASGI web server |
| Frontend | HTML, CSS, and JavaScript | Local Notes, Tasks, and Projects interface |
| FFmpeg | Project-local Windows binaries | Duration probing and long-audio splitting |
| DB Browser for SQLite | 3.13.1 | Optional database inspection tool |

### Transcription Runtime

Faster Whisper is a CTranslate2 implementation of Whisper. Voice2Note currently
uses:

```text
Model:          base
Device:         CPU
Compute type:   int8
Model cache:    models\faster_whisper
Input splitting: one-hour segments when required
```

`int8` inference reduces CPU memory use and improves local processing speed at
the cost of a small amount of numerical precision. Audio decoding is handled by
PyAV, while the project-local FFmpeg tools are used for duration checks and
splitting recordings longer than one hour.

### Ollama and Qwen2.5

Ollama is the local model server. It loads model files, manages inference, and
exposes an HTTP API on the loopback interface:

```text
Runtime:        Ollama 0.30.11
API:            http://127.0.0.1:11434
Chat endpoint:  /api/chat
Network scope:  local computer only
```

The installed language model is the instruction-tuned Qwen2.5 3B model:

```text
Model tag:              qwen2.5:3b
Parameters:             3.09 billion
Non-embedding params:   2.77 billion
Transformer layers:     36
Attention heads:        16 query / 2 key-value
Ollama quantization:    Q4_K_M
Installed size:         approximately 1.9 GB
Context window:         32,768 tokens
Maximum model output:   up to 8,192 tokens
Input type:             text
```

Q4_K_M quantization stores model weights at roughly four-bit precision with
additional accuracy-preserving treatment for important tensors. This makes the
3B model practical for routine local inference while retaining enough quality
for structured extraction.

Voice2Note sends only the cleaned transcript and extraction instructions to
Ollama. The request uses:

```text
Temperature:      0
Streaming:        disabled
Response format:  enforced JSON schema
Required fields:  summary, lessons_learned, actions
```

The application validates the returned JSON and normalizes action titles,
projects, and confidence values before writing to SQLite. Qwen does not process
the audio directly; it operates on the transcript produced by Faster Whisper.

Technical references:

- [Faster Whisper](https://github.com/SYSTRAN/faster-whisper)
- [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs)
- [Qwen2.5-3B-Instruct model card](https://huggingface.co/Qwen/Qwen2.5-3B-Instruct)

### Application and Storage

FastAPI exposes the local JSON endpoints used by the browser interface. Uvicorn
binds only to `127.0.0.1`, so the application is not exposed to other computers
on the network by default.

SQLite stores all operational data in one file and enforces foreign keys for
notes, lessons, tasks, and projects. Each request opens a short-lived database
connection, commits successful changes, and rolls back failed transactions.
The frontend is dependency-free at runtime and uses the local API rather than a
cloud service.

## Project Locations

```text
Project:       C:\Users\micha\DEV\voice2note
Python:        C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe
Web app:       http://127.0.0.1:8765
Ollama API:    http://127.0.0.1:11434
Database:      C:\Users\micha\DEV\voice2note\data\voice2note.db
Audio intake:  G:\My Drive\Transcribeit
```

## Daily Use

Voice2Note has two long-running processes:

1. The local web application.
2. The Google Drive intake watcher.

Open separate PowerShell windows for each process.

Always launch through the PowerShell scripts below, even when you are already in
the correct project folder. The scripts explicitly use:

```text
C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe
```

Do not start the app or watcher with bare commands such as `python app.py` or
`python watch_intake.py`. Being in the right folder only sets the working
directory; it does not guarantee Windows is using the Voice2Note virtual
environment. Using the wrong Python can make installed dependencies, such as
`faster-whisper`, appear to be missing.

### Start the local app

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
.\start_app.ps1
```

Open:

```text
http://127.0.0.1:8765
```

The app contains:

- **Intake** for files, saved emails, web links, tags, categories, naming, and search.
- **Notes** for summaries, lessons, transcripts, approval, and archiving.
- **Tasks** for extracted actions, status changes, and project assignment.
- **Projects** for project creation and task counts.

Open a note and select **Edit note** to revise its summary or transcript, add or
remove lessons, and add, remove, rename, reassign, or change the status of its
actions. Saving is atomic. Removed actions are marked `dismissed` so a later
Notion sync can propagate their status instead of leaving an active orphan task.

### Start the watcher

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
.\start_watcher.ps1
```

The watcher polls:

```text
G:\My Drive\Transcribeit
```

Keep both PowerShell windows open during normal operation. Press `Ctrl+C` in
each window to stop its process.

## Processing Flow

```text
Audio file
  -> Google Drive intake
  -> local inbox
  -> audio quality and backup checks
  -> duration check and optional one-hour splitting
  -> Faster Whisper transcription
  -> Ollama summary, lessons, and action extraction
  -> structured Markdown note
  -> SQLite
  -> local web app
```

After processing:

```text
Original Drive file   -> G:\My Drive\Transcribeit\processed
Failed Drive file     -> G:\My Drive\Transcribeit\failed
Successful inbox file -> output\processed_inbox_audio
Failed inbox file     -> output\failed_inbox_audio
Audio backup          -> output\audio_backups
Raw transcript        -> output\raw_transcripts
Structured note       -> output\structured_notes
Review state          -> output\review_queue
Run state             -> output\state
SQLite database       -> data\voice2note.db
```

Supported intake formats:

```text
.pdf  .docx  .txt  .md  .csv  .json  .html  .htm  .eml
.mp3  .wav   .m4a .mp4  .aac  .mov   .mpeg .mpg
```

Files smaller than 32,000 bytes fail the current basic audio-quality check.

## Unified Intake

Open **Intake** in the local web app to create a package containing any mixture
of supported files and public web links. A package has an editable title,
category, description, and comma-separated tags. Each source also has an
editable display name. Voice2Note always preserves the original filename and
stored file; changing the display name does not rename or overwrite the source.

The intake index searches package titles, categories, tags, source display
names, and extracted document, email, transcript, and web-page text. Each
successfully processed source links to the note generated from that source.

Saved `.eml` messages are processed as complete sources. Voice2Note indexes the
message headers and body, then imports every supported attachment as another
source in the same package.

### Ad-hoc Gmail intake

Gmail collection is deliberately label-based. It does not process the entire
mailbox. Apply the Gmail label `Voice2Note` only to messages that should enter
the system. After Voice2Note has preserved and processed a message, it adds
`Voice2Note/Processed`. A failed message is not marked processed, so it remains
retryable.

One-time Gmail setup:

1. Create or select a Google Cloud project and enable the Gmail API.
2. Configure the OAuth consent screen and create an OAuth client with the
   **Desktop app** application type.
3. Download the client JSON, rename it to `gmail_credentials.json`, and place it
   in `C:\Users\micha\DEV\voice2note`.
4. Run `authorize_gmail.ps1`. A browser opens for Gmail authorization. The local
   refresh token is stored under the ignored `data\gmail` directory.
5. In Gmail, apply the `Voice2Note` label to a test message.
6. Run `start_gmail_watcher.ps1` in its own PowerShell window.

For a separate Gmail address used only for selectively forwarded intake, set
this in `.env` instead:

```text
GMAIL_INTAKE_QUERY=in:inbox -label:Voice2Note/Processed
```

The default same-mailbox query is narrower:

```text
GMAIL_INTAKE_QUERY=label:Voice2Note -label:Voice2Note/Processed
```

Optional subject organization is supported:

```text
Quarterly receipts [category: Finance] [tags: tax, 2026, receipts]
```

Gmail message IDs are stored as deduplication keys. Restarting the watcher or
reapplying the intake label will not create another package for the same
message. OAuth client files and tokens are excluded from Git.

The Google Drive watcher now accepts the unified format list above. It assigns
the `drive-intake` tag and `Drive intake` category automatically.

Original intake files are stored under:

```text
data\intake\package_######
```

Important limits and review cases:

- Local web uploads are limited to 500 MB per file.
- Web captures are limited to public HTTP(S) addresses and 20 MB.
- Password-protected or image-only PDFs require manual review; OCR is not yet
  included.
- Unsupported email attachments remain represented by the original `.eml`, but
  are not extracted as separate sources.
- Failed sources remain visible with their error instead of being silently
  discarded.

## Local AI Operations

The validated enrichment contract has this shape:

```json
{
  "summary": "Short factual summary",
  "lessons_learned": [
    "A durable insight supported by the transcript"
  ],
  "actions": [
    {
      "title": "Complete the next step",
      "project": "Project name or null",
      "confidence": 0.9
    }
  ]
}
```

Confirm that Ollama and the model are available:

```powershell
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" --version
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" list
```

The model list should include:

```text
qwen2.5:3b
```

## SQLite Storage

The active system of record is:

```text
C:\Users\micha\DEV\voice2note\data\voice2note.db
```

Tables:

- `notes` stores source metadata, transcripts, summaries, state, and issues.
- `lessons` stores extracted lessons in display order.
- `tasks` stores extracted actions, confidence, status, and project assignment.
- `projects` stores local project names and active state.

Relationships:

```text
notes.id
  |-- lessons.note_id
  `-- tasks.note_id

projects.id
  `-- tasks.project_id
```

Reprocessing the same `source_id` updates the existing note and replaces its
extracted lessons and tasks instead of creating duplicate children.

### Inspect the database

DB Browser for SQLite is installed at:

```text
C:\Program Files\DB Browser for SQLite\DB Browser for SQLite.exe
```

Open `data\voice2note.db`, then use:

- **Database Structure** to inspect tables and indexes.
- **Browse Data** to inspect rows.
- **Execute SQL** to run queries.

To list every foreign-key relationship:

```sql
SELECT
    m.name AS source_table,
    fk."from" AS source_column,
    fk."table" AS target_table,
    fk."to" AS target_column
FROM sqlite_master AS m
JOIN pragma_foreign_key_list(m.name) AS fk
WHERE m.type = 'table';
```

Avoid manually editing rows while a recording is actively being processed.

## Notion Collaboration Sync

SQLite remains the source of truth. Notion is an optional collaboration and
planning destination for approved notes.

Open an approved note in the local app and select **Sync to Notion**. The sync
creates or updates one row in `Voice Notes - Inbox` with:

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

Actions are written as separate checklist-style lines in the note's `Actions`
property. Lessons are written as separate bullet lines in `Lessons learned`.

The local database records the Notion page ID, URL, sync status, timestamp, and
error text. Repeated syncs update the same page. If local page metadata is
missing, Voice2Note searches by the full note title and then by the recording
number suffix before creating a new page.

Individual action rows also sync to `Actions - Voice Notes` when that database is
shared with the `voice2note` integration and exposes this API schema:

```text
Action       title
Status       status
Source       rich_text
Confidence   number (percent format)
Recorded     date
Voice Note   relation
Project Name  rich_text
```

The `Project Name` field receives the local project name. It is intentionally
plain text, so the separate Notion Projects database does not need to be shared
with the integration. The distinct name avoids conflicting with Notion's hidden
`Project` relation when its related database is not shared.

## Configuration

Local settings live in:

```text
C:\Users\micha\DEV\voice2note\.env
```

Active local-AI settings:

```dotenv
VOICE2NOTE_LOCAL_AI_ENABLED=true
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_TIMEOUT_SECONDS=180
```

Active Notion sync settings:

```dotenv
NOTION_API_VERSION=2025-09-03
NOTION_VOICE_NOTES_DATA_SOURCE_ID=f317fe9e-5f71-4dcb-bc90-72f47cf11b55
NOTION_TASKS_DATA_SOURCE_ID=c9dd905b-7216-46a2-a1f3-33ea9388233c
NOTION_SOURCE_NAME=Home computer
NOTION_STATUS_NAME=New
```

The Notion API token remains in the local `.env` file and must not be committed.

The Google Drive intake path and local storage paths are defined in
`config.py`.

## Manual Processing

Place supported audio files in:

```text
C:\Users\micha\DEV\voice2note\inbox_audio
```

Run one processing pass:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" ".\main.py"
```

The command exits when the inbox is empty.

## Installation and Environment Checks

Install or refresh Python dependencies:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" -m pip install -r requirements.txt
```

Verify core components:

```powershell
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" --version
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" -m pip show faster-whisper
.\tools\ffmpeg\bin\ffmpeg.exe -version
.\tools\ffmpeg\bin\ffprobe.exe -version
Test-Path "G:\My Drive\Transcribeit"
Test-Path ".\data\voice2note.db"
Invoke-RestMethod "http://127.0.0.1:8765/api/stats"
```

Run the automated tests:

```powershell
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" -m unittest discover -s tests -v
```

## Process Checks

### Local app

Check the server:

```powershell
Invoke-RestMethod "http://127.0.0.1:8765/api/stats"
```

Check the port:

```powershell
Get-NetTCPConnection -LocalPort 8765 -State Listen
```

### Watcher

The watcher stores its process ID in:

```text
output\state\watch_intake.pid
```

Check it:

```powershell
$watcherPid = Get-Content ".\output\state\watch_intake.pid"
Get-Process -Id $watcherPid
```

The watcher prevents a second instance from starting while its lock belongs to
a running process.

## Troubleshooting

### Local app does not open

Run `start_app.ps1` in a visible PowerShell window and read the startup error.
Confirm that port `8765` is not already occupied.

### Watcher exits immediately

Confirm that `G:\My Drive\Transcribeit` is mounted and accessible. Also inspect
`output\state\watch_intake.pid`; a watcher may already be running.

### Local AI enrichment is missing

Confirm:

```powershell
& "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" list
Invoke-RestMethod "http://127.0.0.1:11434/api/tags"
```

Verify that `.env` enables local AI and names an installed model.

### Audio processing fails

Check that local `ffmpeg.exe` and `ffprobe.exe` exist under
`tools\ffmpeg\bin`. Review the newest files under `output\state`,
`output\review_queue`, and `logs`.

## Main Project Files

- `app.py` exposes the local FastAPI application and JSON API.
- `web/` contains the local browser interface.
- `storage.py` owns the SQLite schema and repository operations.
- `pipeline.py` orchestrates transcription, enrichment, and local persistence.
- `notion_sync.py` performs explicit, idempotent Notion synchronization.
- `local_ai.py` calls Ollama and validates structured extraction.
- `transcription.py` runs Faster Whisper.
- `notes.py` creates structured Markdown notes.
- `audio.py` validates, backs up, probes, and splits audio.
- `watch_intake.py` watches the Google Drive intake folder.
- `main.py` processes files already in the local inbox.
- `models.py` defines processing and enrichment data structures.
- `config.py` defines paths and loads `.env`.
- `start_app.ps1` starts the local web application.
- `start_watcher.ps1` starts the intake watcher.
- `tests/` contains local-AI and SQLite tests.

- `integrations.py` provides the shared Notion HTTP client.

Launch
The quickest current method is two PowerShell commands:
cd C:\Users\micha\DEV\voice2note
.\start_app.ps1

Then in a second PowerShell window:
cd C:\Users\micha\DEV\voice2note
.\start_watcher.ps1

Open the interface at:
http://127.0.0.1:8765
A combined one-click launcher would be faster long-term: it could start Ollama, the interface, and watcher in the background, then open the browser automatically.
