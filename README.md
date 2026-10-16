## Obsidian export

New Markdown filenames include a one- or two-word topic from the local AI analysis:
`YYYY-MM-DD circle visuals - <unique ID>.md`. Labels are stored with the note in
SQLite and sanitized for Windows filenames. If AI analysis is unavailable or
omits the label, keywords from the summary or transcript are used (or `untitled`
when there is no usable text). Structured Markdown output also includes the topic.
Existing exported files are not automatically renamed. Restart running app and
watcher processes after updating to load the new naming behavior.

New processed notes are saved in SQLite and then automatically exported as Markdown,
including unreviewed notes. Configure `directory` in `obsidian_export.json` (an absolute
folder inside an existing Obsidian vault), or set `VOICE2NOTE_OBSIDIAN_DIR`.
The local AI pipeline is unchanged. The Notes list shows export status and errors;
use **Export to Obsidian** in note details to retry a failed export.

Export is one-way and once per note: SQLite tracks the destination and export time.
Reprocessing, app edits, approval changes, moving or deleting the Markdown file do
not re-export a successfully exported note. Review status is a snapshot at export.
Existing files are never overwritten; a conflicting filename is reported for manual
resolution. Export failure leaves the SQLite note intact. The former Notion UI/API
route is replaced; legacy Notion scripts remain available for historical use.

# Voice2Note

Voice2Note is a local-first information-intake and voice-note processing
application for Windows. It accepts audio, documents, saved email, and public
web pages through a Google Drive watched folder or the local browser interface.
Audio is transcribed locally; text is extracted from other sources; and a local
language model creates summaries, lessons, and actions. The results and the
searchable intake catalog are stored in SQLite.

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
| Frontend | HTML, CSS, and JavaScript | Local Intake, Notes, Tasks, and Projects interface |
| FFmpeg | Project-local Windows binaries | Duration probing and long-audio splitting |
| pypdf / python-docx | Project Python dependencies | PDF and Word text extraction |
| Gmail API | Optional OAuth integration | Label- or inbox-query-based email intake |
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
Drive intake:  G:\My Drive\Transcribeit
Stored intake: C:\Users\micha\DEV\voice2note\data\intake
```

## Daily Use

Voice2Note normally has two long-running processes:

1. The local web application.
2. The Google Drive intake watcher.

The Gmail watcher is a third, optional process. It is not needed when saved
email, PDFs, and attachments are placed in the Drive intake folder manually.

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
Google Drive folder | local Intake page | optional Gmail watcher
  -> intake package and preserved source file
  -> media: validate/split -> Faster Whisper transcription
     document/email: local text extraction
     public URL: validated download -> HTML/text extraction
  -> optional Ollama summary, lessons, and action extraction
  -> structured Markdown note
  -> SQLite note + searchable intake index
  -> local web app
```

After processing:

```text
Successful Drive original -> G:\My Drive\Transcribeit\processed
Failed Drive original     -> G:\My Drive\Transcribeit\failed
Preserved intake source   -> data\intake\package_######
Audio backup (media only) -> output\audio_backups
Raw transcript (media)    -> output\raw_transcripts
Structured note           -> output\structured_notes
Review state (media)      -> output\review_queue
Run and watcher state     -> output\state
SQLite database           -> data\voice2note.db
```

Supported intake formats:

```text
.pdf  .docx  .txt  .md  .csv  .json  .log  .rtf  .html  .htm  .eml
.mp3  .wav   .m4a .mp4  .aac  .mov   .mpeg .mpg
```

The watcher and server-side intake processor accept the complete list above.
The browser file picker currently advertises the common subset and may require
selecting **All files** for `.log` or `.rtf`. Files smaller than 32,000 bytes
fail the current basic audio-quality check; that size check applies only to
media processing.

## Unified Intake

Open **Intake** in the local web app to create a package containing any mixture
of supported files and public web links. A package has an editable title,
category, description, and comma-separated tags. Each source also has an
editable display name. Voice2Note always preserves the original filename and
stored file; changing the display name does not rename or overwrite the source.

The intake index searches package titles, categories, tags, source display
names, and extracted document, email, transcript, and web-page text. Each
successfully processed source links to the note generated from that source.
The package detail also provides the preserved original for download. Package
status is derived from its sources: `processing`, `complete`, `needs_review`,
or `failed`.

Saved `.eml` messages are processed as complete sources. Voice2Note indexes the
message headers and body, then imports every supported attachment as another
source in the same package.

### Manual email intake without Gmail authorization

Gmail integration is optional. For a no-integration workflow, save an email and
place it in `G:\My Drive\Transcribeit` while the Drive watcher is running:

- Prefer `.eml` when available. Voice2Note keeps the headers and body together
  and imports supported attachments into the same intake package.
- Alternatively, save the email as PDF and place the PDF plus each attachment
  in the watched folder. Each top-level file is processed as its own intake
  package, so related files can be found later through their names or content.
- Successfully handled originals move to `Transcribeit\processed`; failures
  move to `Transcribeit\failed`.

### Optional Gmail intake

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

The Gmail watcher is independent of the app and Drive watcher. Start it only
after authorization:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
.\start_gmail_watcher.ps1
```

The Google Drive watcher now accepts the unified format list above. It assigns
the `drive-intake` tag and `Drive intake` category automatically.

Original intake files are stored under:

```text
data\intake\package_######
```

Important limits and review cases:

- Local web uploads are limited to 500 MB per file.
- Web captures are limited to public HTTP(S) addresses and 20 MB.
- Web capture rejects private, loopback, and other non-public resolved IP
  addresses and uses a 20-second request timeout.
- Password-protected or image-only PDFs require manual review; OCR is not yet
  included.
- Unsupported email attachments remain represented by the original `.eml`, but
  are not extracted as separate sources.
- Failed sources remain visible with their error instead of being silently
  discarded.

### Intake API

FastAPI exposes the following local endpoints for the intake interface:

- `GET /api/intake` lists or searches packages (1-500 results).
- `POST /api/intake` creates and immediately processes a mixed file/link package.
- `GET /api/intake/packages/{id}` returns a package and all its sources.
- `PATCH /api/intake/packages/{id}` edits its title, category, description, and tags.
- `PATCH /api/intake/sources/{id}` changes a source display name.
- `GET /api/intake/sources/{id}/download` downloads a preserved local source.

Interactive API documentation is available at `http://127.0.0.1:8765/api/docs`.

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
- `intake_packages` stores package organization, source channel, and aggregate status.
- `intake_sources` stores preserved-source metadata, extraction status and text,
  optional external deduplication IDs, and the generated note ID.
- `tags` stores normalized, case-insensitive intake tags.
- `intake_package_tags` provides the package-to-tag relationship.
- `intake_search` is an FTS5 index over package/source metadata and extracted
  content when the local SQLite build supports FTS5. Search falls back to
  `LIKE` queries when it does not.

Relationships:

```text
notes.id
  |-- lessons.note_id
  `-- tasks.note_id

projects.id
  `-- tasks.project_id

intake_packages.id
  |-- intake_sources.package_id
  `-- intake_package_tags.package_id

tags.id
  `-- intake_package_tags.tag_id
```

`intake_sources.note_id` records the note created for a source but is not
declared as a foreign key, so intake history remains readable independently of
later note maintenance. Source files are checksummed with SHA-256. Gmail
message IDs and attachment IDs provide deduplication keys for the optional
collector.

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
property, excluding locally dismissed actions. Lessons are written as separate
bullet lines in `Lessons learned`.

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

Optional Gmail settings:

```dotenv
GMAIL_INTAKE_QUERY=label:Voice2Note -label:Voice2Note/Processed
GMAIL_PROCESSED_LABEL=Voice2Note/Processed
GMAIL_POLL_SECONDS=60
```

The poll interval has a 15-second minimum. Gmail OAuth credentials belong in
`gmail_credentials.json`; the generated refresh token is stored at
`data\gmail\token.json`. Both locations are ignored by Git.

The Google Drive intake path and local storage paths are defined in
`config.py`.

## Manual Processing

The legacy one-pass command is for audio only. Place `.mp3`, `.wav`, `.m4a`,
`.mp4`, or `.aac` files in:

```text
C:\Users\micha\DEV\voice2note\inbox_audio
```

Run one processing pass:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" ".\main.py"
```

The command exits when the inbox is empty. For documents, saved email, URLs,
and the full media-format list, use the Drive watcher or the browser Intake
page instead.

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

The suite covers local-AI parsing, note/task persistence and editing, intake
packages and search metadata, document/email extraction, Gmail deduplication,
and Notion note/action synchronization.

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
- `intake_storage.py` owns intake packages, sources, tags, and search indexing.
- `intake_processor.py` preserves uploads and extracts/processes files, saved
  email, attachments, and public web pages.
- `gmail_intake.py` implements optional OAuth authorization, Gmail queries,
  deduplication, and processed-label handling.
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
- `authorize_gmail.ps1` performs the optional interactive Gmail OAuth setup.
- `start_gmail_watcher.ps1` starts the optional Gmail polling process.
- `tests/` contains local-AI, SQLite, intake, Gmail, editing, and Notion-sync tests.
- `integrations.py` provides the shared Notion HTTP client.

## August 2026 Update Summary

The August 7 unified-intake release added:

- Mixed file and public-link intake packages with editable organization,
  preserved originals, extraction status, generated-note links, and search.
- Document, saved-email, attachment, and web-page text extraction alongside the
  existing local audio pipeline.
- Google Drive watcher support for all unified formats.
- Optional narrow-query Gmail collection with OAuth, processed labels,
  subject directives, attachment import, and message-level deduplication.
- In-app editing of note summaries, transcripts, lessons, and actions. Removed
  actions become `dismissed`; new manual actions receive confidence `1.0`.
- Task-table note summaries, associated-note links, and inline task-title editing.
- Updated Notion action rows using `Action`, `Status`, `Source`, `Confidence`,
  `Recorded`, `Voice Note`, and `Project Name`.
