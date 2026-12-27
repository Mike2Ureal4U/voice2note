# Voice2Note

Voice2Note turns recordings, photos and documents into searchable notes on Windows. Review tasks and summaries in the browser and optionally export to an existing Obsidian vault.

## Before starting

- Use Python 3.13 and run `.\setup.ps1` from the checkout. Paths such as `C:\Projects\voice2note` in these guides are examples.
- Copy `.env.example` to `.env` only on a new installation. Keep private credentials and project mappings outside Git. Set `VOICE2NOTE_INTAKE_DIR` to change the default Drive folder before launching the watcher.
- For Obsidian, copy `obsidian_export.example.json` to `obsidian_export.json` and edit the path. Export can occur before review. For legacy Notion tools only, copy `notion.example.json` to `notion.local.json` and supply your own identifiers.
- Keep the web app on loopback. It has no login. Use trusted links only. Gmail, synced folders and web captures may transmit data. Use a local Ollama endpoint for text analysis.
- [MIT license](LICENSE) | [Security and privacy](SECURITY.md)

[Operating procedure](SOP_Voice2Note_Database_Update_2026-07-09.md) | [Architecture and data flow](Voice2Note_Data_Flow_Diagram.md) | [Open the app](http://127.0.0.1:8765)

Updated 27 December 2026. Use the procedure for daily operations and recovery.
The November audit at the end of this file describes a previous version.


Voice2Note is a local-first information-intake and voice-note processing
application for Windows. It accepts audio, images, documents, saved email, and public
web pages through a Google Drive watched folder or the local browser interface.
Audio is transcribed locally; text is extracted from other sources; and a local
language model creates summaries, lessons, and actions. The results and the
searchable intake catalog are stored in SQLite.

The browser interface is available only on the local computer. The processing
pipeline saves notes to SQLite and attempts a one-time Markdown export to
Obsidian when configured. The current interface has no Notion sync action.

## Project environment

Open this folder in VS Code. Run `./setup.ps1` once (Python 3.13 recommended).
The launchers use the project `.venv` automatically. `requirements.txt` lists
direct dependencies; `requirements-lock.txt` pins the environment used by setup.
Setup installs Python packages; it does not install Ollama, its models, FFmpeg,
Google Drive for desktop, or an Obsidian vault. Those must be available separately.
Restart processes after code or configuration changes.

## Current Stack

![Voice2Note stack from intake to SQLite, review and export](Voice2Note_Stack.png)

| Component | Version / configuration | Role |
| --- | --- | --- |
| Python | 3.13.17, 64-bit (verified November 1, 2026) | Pipeline, watcher, API, and storage runtime |
| Faster Whisper | 1.2.1, `base`, CPU `int8` | Local speech-to-text transcription |
| CTranslate2 | 4.7.1 | Optimized inference engine used by Faster Whisper |
| Ollama | Local API on port `11434` | Local language-model runtime |
| Qwen2.5 | `qwen2.5:3b` (configured default) | Summary, lesson, and action extraction |
| Gemma 3 | `gemma3:4b` in local Ollama | Optional scene descriptions on direct image uploads |
| Windows OCR | WinRT, Pillow 13.0.0 and pillow-heif 1.9.0 | Image decoding, orientation and visible text |
| Obsidian | Existing local vault | One-time note exports and a refreshed actions dashboard |
| SQLite | Python standard-library driver | Local relational system of record |
| FastAPI | 0.138.1 | Local JSON API |
| Uvicorn | 0.49.0, bound to `127.0.0.1:8765` | Local ASGI web server |
| Frontend | HTML, CSS, and JavaScript | Local Intake, Notes, Tasks, and Projects interface |
| FFmpeg | Project-local Windows binaries | Duration probing and long-audio splitting |
| pypdf / python-docx | Project Python dependencies | PDF and Word text extraction |
| Gmail API | Optional OAuth integration | Label- or inbox-query-based email intake |
| DB Browser for SQLite | Optional separate installation | Optional database inspection tool |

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

### Ollama models

`OLLAMA_MODEL` selects Qwen2.5 for text analysis. When enabled, the app
splits long text into bounded UTF-8 chunks and requests a 32,768-token context.
It merges summaries, lessons and follow-ups. Review the evidence and owner
for each commitment. An AI error may leave a saved note with processing issues.

`OLLAMA_VISION_MODEL` selects Gemma 3 for optional image descriptions.
The photo setting is independent of `VOICE2NOTE_LOCAL_AI_ENABLED`. Windows
OCR runs even when both model features are off. Image requests use a local
loopback server and check for vision support before sending a preview.
Keep `OLLAMA_BASE_URL` local for text analysis too.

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
Project:       C:\Projects\voice2note
Python:        C:\Projects\voice2note\.venv\Scripts\python.exe
Web app:       http://127.0.0.1:8765
Ollama API:    http://127.0.0.1:11434
Database:      C:\Projects\voice2note\data\voice2note.db
Drive intake:  G:\My Drive\Transcribeit
Stored intake: C:\Projects\voice2note\data\intake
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
C:\Projects\voice2note\.venv\Scripts\python.exe
```

Do not start the app or watcher with bare commands such as `python app.py` or
`python watch_intake.py`. Being in the right folder only sets the working
directory; it does not guarantee Windows is using the Voice2Note virtual
environment. Using the wrong Python can make installed dependencies, such as
`faster-whisper`, appear to be missing.

### Start the local app

```powershell
Set-Location "C:\Projects\voice2note"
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
actions. Saving is atomic. Removed actions are marked `dismissed`. Changes remain in
SQLite and do not update an already exported Obsidian note. The separate actions dashboard refreshes after edits.

### Start the watcher

Check the [startup procedure](SOP_Voice2Note_Database_Update_2026-07-09.md)
first. Windows may already have started the watcher at sign-in. Compare command
lines and parent process IDs before launching another instance.

```powershell
Set-Location "C:\Projects\voice2note"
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
  -> intake package and source records
  -> media: validate/split -> Faster Whisper transcription
     picture: Windows OCR plus optional local Gemma description on direct upload
     document/email: local text extraction
     public URL: validated download -> HTML/text extraction
  -> optional Ollama summary, lessons, and action extraction
  -> structured Markdown note
  -> SQLite note + searchable intake index
  -> local web app + one-time Obsidian export (when configured)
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
.jpg  .jpeg  .jpe .jfif .png  .apng  .webp .gif .bmp .tif .tiff .heic .heif .avif
```

The watcher and server-side intake processor accept the complete list above.
The browser file picker currently advertises the common subset and may require
selecting **All files** for `.log` or `.rtf`. Files smaller than 32,000 bytes
fail the current basic audio-quality check; that size check applies only to
media processing.

## Photos and screenshots

In **Intake**, choose one or more pictures under **Files and photos** and
select **Process intake**. The watched folder and supported email attachments
use the same local Windows OCR engine. The app keeps the original and uses
recognized text for search, notes and optional AI summaries. Review the text
for mistakes, especially handwriting and small print. With local OCR alone, pictures without
readable text are flagged for review.

For scene descriptions, choose **Read text and describe photos locally with
Ollama** under **Photo processing**. Run `ollama pull gemma3:4b` once on a
new installation. To use another installed vision model, set
`OLLAMA_VISION_MODEL` in `.env` and restart Voice2Note. The text model
(`OLLAMA_MODEL`) continues to handle note enrichment.

Voice2Note passes a JPEG preview of the first frame or page of each direct
image upload to the local Ollama server. The description becomes searchable
even when the picture has no text. If Ollama fails, any readable text is
saved with a warning. Watched folders and email attachments use OCR alone.

Multi-page TIFF scans are read in order. Animated images use the first frame.
The limits are 64 megapixels per image, 50 pages and 160 megapixels total.
If OCR is unavailable, run `.\setup.ps1`, check Windows language settings
for OCR support and restart the app and watcher.

## Unified Intake

Open **Intake** in the local web app to create a package containing any mixture
of supported files and public web links. A package has an editable title,
category, description, and comma-separated tags. Each source also has an
editable display name. Ordinary file intake preserves the original filename and stored copy; changing
the display name does not rename the source. A `.txt` containing only one
HTTP(S) URL is a special case: the app fetches it and changes the indexed source
and download to a generated `.md` capture. The copied `.txt` stays on disk.
Direct URL intake stores captured text locally but does not populate the
source download path in the current implementation.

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

The default Gmail query selects messages labeled `Voice2Note` and excludes
`Voice2Note/Processed`. The collector also marks previously seen message IDs
as processed. An individual source can fail even if the label is applied.
Check every source in **Intake** before treating the message as complete.

One-time Gmail setup:

1. Create or select a Google Cloud project and enable the Gmail API.
2. Configure the OAuth consent screen and create an OAuth client with the
   **Desktop app** application type.
3. Download the client JSON, rename it to `gmail_credentials.json`, and place it
   in `C:\Projects\voice2note`.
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
Set-Location "C:\Projects\voice2note"
.\start_gmail_watcher.ps1
```

The Google Drive watcher now accepts the unified format list above. It assigns
the `drive-intake` tag and `Drive intake` category automatically.

Original intake files are stored under:

```text
data\intake\package_######
```

Important limits and review cases:

- Stored file uploads (including Drive intake) are limited to 500 MiB per file.
- Web captures are limited to public HTTP(S) addresses and 20 MiB.
- Web capture validates the initial hostname against non-public IP addresses
  and uses a 20-second request timeout. Redirect targets are not revalidated;
  this protection needs hardening before broader deployment. Web capture
  extracts fetched HTML/text, does not execute JavaScript, and does not
  transcribe video from a YouTube link or saved HTML page.
- For image-only PDFs, export the pages as images to use OCR.
  Password-protected PDFs still require manual review.
- Unsupported email attachments remain represented by the original `.eml`, but
  are not extracted as separate sources.
- Failed sources remain visible with their error instead of being silently
  discarded.

### Intake API

FastAPI exposes the following local endpoints for the intake interface:

- `GET /api/intake` lists or searches packages (1-500 results).
- `POST /api/intake` creates and immediately processes a mixed file/link package.
  Set `X-Describe-Images: true` for local vision on direct image uploads.
- `GET /api/intake/packages/{id}` returns a package and all its sources.
- `PATCH /api/intake/packages/{id}` edits its title, category, description, and tags.
- `PATCH /api/intake/sources/{id}` changes a source display name.
- `GET /api/intake/sources/{id}/download` downloads a preserved local source.

Interactive API documentation is available at `http://127.0.0.1:8765/api/docs`.

## Local AI Operations

Example of the merged enrichment fields used when saving a note

```json
{
  "topic_label": "project planning",
  "summary": "Short factual summary",
  "lessons_learned": [
    "A durable insight supported by the transcript"
  ],
  "actions": [
    {
      "title": "Send the revised plan",
      "category": "action",
      "owner": "Note author",
      "evidence": "I will send the revised plan.",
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

For both AI features, install these models with `ollama pull`

```text
qwen2.5:3b
gemma3:4b
```

## SQLite Storage

The active system of record is:

```text
C:\Projects\voice2note\data\voice2note.db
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

If DB Browser for SQLite is installed in its standard location, launch:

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

## Obsidian export

Configure `directory` in `obsidian_export.json` or set `VOICE2NOTE_OBSIDIAN_DIR`
to an absolute folder inside an existing vault. The vault must have a
`.obsidian` directory in the destination or an ancestor. Example destination in an existing vault

```text
C:\Example\Vault\Notes
```

SQLite saves first, then automatically attempts export, including unreviewed
notes. The Notes list/detail shows export status and errors. **Export to
Obsidian** retries an unsuccessful export. Export failure does not remove the
SQLite note or necessarily make intake fail.

New filenames are `YYYY-MM-DD topic label - <20-character ID>.md`.
The date comes from the note's UTC creation timestamp; the ID is derived from
its source ID. A one- or two-word AI topic label is sanitized for Windows;
summary/transcript keywords provide a fallback, then `untitled`.
Existing exports are not renamed. Audio intermediate structured filenames also
include a topic; document intermediates use `intake_########_structured.md`.

Export is one-way and once per note. Editing, approving, reprocessing, moving,
or deleting an already exported note does not export it again. Review status
is a snapshot at export. Existing files are never overwritten. Publishing uses
a filesystem hard link, so the destination filesystem must support that operation.

## Legacy Notion integration

`notion_sync.py`, `integrations.py`, migration/reconciliation scripts, database
metadata, and mocked synchronization tests remain for historical/manual use.
The current app and normal intake pipeline do not offer or automatically run
Notion sync. Old Notion settings in `.env.example` are not prerequisites for
normal operation. Use the [current operating procedure](SOP_Voice2Note_Database_Update_2026-07-09.md) for review and export.

## Configuration

Local settings live in:

```text
C:\Projects\voice2note\.env
```

Active local-AI settings:

```dotenv
VOICE2NOTE_LOCAL_AI_ENABLED=true
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
OLLAMA_VISION_MODEL=gemma3:4b
OLLAMA_TIMEOUT_SECONDS=180
```

Optional Gmail settings:

```dotenv
GMAIL_INTAKE_QUERY=label:Voice2Note -label:Voice2Note/Processed
GMAIL_PROCESSED_LABEL=Voice2Note/Processed
GMAIL_POLL_SECONDS=60
```

The poll interval has a 15-second minimum. Gmail OAuth credentials belong in
`gmail_credentials.json`; the generated refresh token is stored at
`data\gmail\token.json`. Both locations are ignored by Git.

The Drive path defaults to the value in config.py unless VOICE2NOTE_INTAKE_DIR is set.

## Manual Processing

The legacy one-pass command is for audio only. Place `.mp3`, `.wav`, `.m4a`,
`.mp4`, or `.aac` files in:

```text
C:\Projects\voice2note\inbox_audio
```

Run one processing pass:

```powershell
Set-Location "C:\Projects\voice2note"
& "C:\Projects\voice2note\.venv\Scripts\python.exe" ".\main.py"
```

The command processes one snapshot of the inbox and then exits. Legacy audio
filenames must contain a numeric token (for example `Recording 647.wav`),
because this route derives its source ID from the filename and modification
date. The Drive/UI intake routes assign their own source IDs. For documents, saved email, URLs,
and the full media-format list, use the Drive watcher or the browser Intake
page instead.

## Installation and Environment Checks

Install or refresh Python dependencies:

```powershell
Set-Location "C:\Projects\voice2note"
.\setup.ps1
```

Verify core components:

```powershell
& "C:\Projects\voice2note\.venv\Scripts\python.exe" --version
& "C:\Projects\voice2note\.venv\Scripts\python.exe" -m pip show faster-whisper
.\tools\ffmpeg\bin\ffmpeg.exe -version
.\tools\ffmpeg\bin\ffprobe.exe -version
Test-Path "G:\My Drive\Transcribeit"
Test-Path ".\data\voice2note.db"
Invoke-RestMethod "http://127.0.0.1:8765/api/stats"
```

Run the automated tests:

```powershell
& "C:\Projects\voice2note\.venv\Scripts\python.exe" -m unittest discover -s tests -v
```

The suite covers local-AI parsing, note/task persistence and editing, intake
packages and search metadata, Windows OCR, mocked vision requests,
document/email extraction, Gmail deduplication,
Obsidian export/naming, and legacy mocked Notion synchronization. It does not
exercise a live Drive watcher, speech recognition, Ollama inference, or Gmail OAuth.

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

The watcher attempts to prevent duplicate instances using a PID file. This
is not a reliable Windows singleton guarantee; see the historical audit below.
A PID file alone does not establish that the watcher is healthy.

## Troubleshooting

### Local app does not open

Run `start_app.ps1` in a visible PowerShell window and read the startup error.
Confirm that port `8765` is not already occupied.

### Watcher exits immediately

Confirm that `G:\My Drive\Transcribeit` is mounted and accessible. If the
folder is absent, the watcher can keep polling silently rather than exiting.
Inspect `logs\voice2note.log` and the running processes before launching
another watcher. Do not delete a lock belonging to an active process.

### A file is not appearing

1. Use the exact folder `G:\My Drive\Transcribeit` (not a similarly spelled
   folder). Put files directly in its root; subfolders and unsupported suffixes
   are silently ignored. Ensure Google Drive has finished syncing the file.
2. Confirm both app and watcher are running. Opening the browser alone does
   not start intake. Avoid launching duplicate watchers.
3. Allow up to 10 seconds for polling plus roughly 15 seconds of size-stability
   checks, then transcription/AI time. Files are processed sequentially.
4. Check `processed` and `failed`, then **Intake** and **Notes** in the app.
   A completed intake can still be an unreviewed note or have a failed export.
5. Read the newest log lines:

   ```powershell
   Get-Content .\logs\voice2note.log -Tail 40
   ```

For the phone test, place a spoken `.m4a`, `.wav`, or `.mp3` directly in that
folder. Check the resulting transcript for accuracy, then its Obsidian export.
An `.mp4` uses its audio track; saved web pages do not extract video audio.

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
- `image_intake.py` decodes images and runs Windows OCR.
- `image_description.py` requests local Ollama vision descriptions.
- `obsidian_dashboard.py` refreshes the vault actions dashboard.
- `pipeline.py` orchestrates transcription, enrichment, and local persistence.
- `notion_sync.py` contains legacy manual Notion synchronization.
- `local_ai.py` calls Ollama and validates structured extraction.
- `transcription.py` runs Faster Whisper.
- `notes.py` creates structured Markdown notes.
- `obsidian_export.py` exports saved notes once to an existing vault.
- `note_naming.py` sanitizes and derives topic labels.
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

## Historical August 2026 Update Summary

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

## Automatic Obsidian actions dashboard

`Master_Actions_Linked.md` in the configured vault is refreshed after each
note export (including retries), on local web-app startup, and after task or
note edits made through the web app. No Obsidian community plugin is required.
It includes actions from all exported notes, grouped by status and project
name, with links to existing source Markdown notes and a latest-notes list.

The first refresh archives the recognized old exported action snapshot next
to the dashboard. Subsequent refreshes replace only the marked managed block.
Personal notes outside that block and checked action IDs are retained. A check
in Obsidian is local to the dashboard: it does not update SQLite or source
notes. App-completed tasks remain completed; dismissed tasks are listed as
reference items. Edit task titles/projects in Voice to Notes, as generated
wording is refreshed from SQLite. Source notes remain one-time exports.

Dashboard failures are logged and returned in the export/API result's
`dashboard` field; a dashboard failure does not undo a successful note export.
An unavailable vault is never recreated. Unknown existing dashboard content or
malformed markers are not overwritten. To retry or manually refresh:

```powershell
.\.venv\Scripts\python.exe .\obsidian_dashboard.py
```

## Long transcripts and follow-up categories

Extraction explicitly uses a 32768-token context and bounded UTF-8 input chunks;
every character is covered. Output-length failures are reported. Follow-ups use
separate action, waiting_on, and suggested categories, with owner and evidence
fields. Existing tasks default to action. Invalid evidence is excluded with a
processing warning. The local 3B model can still misclassify ownership and confuse
hypothetical discussion with commitments: review generated results before acting.
Obsidian notes, the master dashboard, and the app detail view display categories.
Suggested follow-ups are optional, never agreed commitments or deadlines.

## Historical audit - November 1, 2026

**Assessment: the core local workflow is operational, with reliability work still
needed. This is not a claim that every integration or transcription is correct.**

- The local API returned note, task and project statistics.
- Ollama responded and listed `qwen2.5:3b`.
- The watcher archived a test video and created a linked SQLite note.
  The Markdown export was recorded as successful. This test verified the intake
  and export path only. Review the transcript separately to assess speech recognition.
- The Drive root had no pending supported files when inspected. Its remaining
  saved-page asset directory is ignored because the watcher is not recursive.
- All **32 automated tests passed**; SQLite `PRAGMA quick_check` returned `ok`.
- A fresh phone recording, real Gmail authorization/intake, and all supported
  file formats were not tested end to end in this audit.

Implemented: local audio transcription, document/email/public-link intake,
searchable packages, note/task/project editing, optional local AI, and automatic
one-time Obsidian export. Gmail collection is implemented but optional. Notion
is legacy code, no longer a current UI destination.

Open reliability work found during inspection:

- Two watcher process trees were present. The PID probe uses `os.kill(pid, 0)` instead of a Windows-native
  process-liveness check; singleton handling needs review and Windows testing. Do not rely on starting a second watcher as a
  health check. No processes were stopped or restarted during this audit.
- File locks have no automatic stale recovery. A stale lock can block a new file with the same name.
- Zero-byte or continuously changing files can wait indefinitely and block the
  sequential watcher. Missing Drive mounts have no visible health alert.
- An interrupted import left a queued source. A second import of the same PDF completed.
  There is no automatic queue recovery or source retry button. Check for an existing note before resubmitting.
- Audio quality checking is only a 32,000-byte minimum, not speech, silence,
  clipping, or loudness detection. Transcript cleanup and classification are
  basic rules, and recognition/AI output still needs human review.
- At the time of this audit, OCR, robust job recovery, watcher integration tests, and redirect validation
  for web captures were gaps. Image OCR was added in December. There is no automatic Windows service startup.
