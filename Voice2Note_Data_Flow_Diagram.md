# Voice2Note architecture and data flow

Updated 27 December 2026 · [Operating procedure](SOP_Voice2Note_Database_Update_2026-07-09.md) · [Configuration](README.md#configuration) · [Scalable diagram](Voice2Note_Stack.svg)

![Web, Drive and Gmail sources pass through extraction, optional enrichment and SQLite before review and Obsidian output.](Voice2Note_Stack.png)

**SQLite owns the working copy.** The browser edits that copy. An Obsidian note captures a single point in time, while the actions dashboard reads the latest tasks for exported notes. A successful import, a human approval and an export are three separate events.

## Processing routes

```mermaid
flowchart TD
    Web["Browser via FastAPI"] --> Intake["Intake package and source records"]
    Drive["Drive watcher"] --> Intake
    Gmail["Optional Gmail collector"] --> Email["Saved message and supported attachments"]
    Email --> Intake
    Intake --> Media["Audio or video"]
    Legacy["Legacy inbox_audio via main.py"] --> Media
    Media --> Backup["Size and backup checks, FFprobe and FFmpeg"]
    Backup --> Speech["Faster Whisper on CPU"]
    Speech --> Text["Extracted text"]
    Intake --> Picture["Image"]
    Picture --> OCR["Windows OCR"]
    OCR --> Text
    Picture -.->|Direct upload with descriptions selected| Vision["Ollama with Gemma 3 4B"]
    Vision --> Text
    Intake --> Docs["PDF, DOCX, text, HTML or email body"]
    Intake --> URL["Public URL or URL-only TXT"]
    URL --> Docs
    Docs --> Text
    Text -->|Enrichment on| Qwen["Ollama with Qwen2.5 3B"]
    Text -->|Enrichment off| Note["Structured Markdown"]
    Qwen --> Note
    Note --> DB[("SQLite")]
    DB <-->|Read and edit| App["Notes, Tasks and Projects"]
    DB -->|When configured| Vault["One-time Markdown export"]
    DB -->|Exported notes only| Dash["Master_Actions_Linked.md"]
```

The legacy inbox skips package creation and intake search. The Drive watcher calls the unified processor directly. Email attachments re-enter the file router independently. A web upload of an email does not enable image descriptions for its attachments.

## Components and boundaries

| Responsibility | Implementation | Result |
| --- | --- | --- |
| Local UI | `web/`, `app.py`, Uvicorn on `127.0.0.1:8765` | Intake, search, note review, tasks and projects |
| Intake | `watch_intake.py`, `gmail_intake.py`, `intake_processor.py`, `intake_storage.py` | Package, source metadata, preserved files, extracted text and processing status |
| Media | `pipeline.py`, `audio.py`, `transcription.py` | Verified backup, raw transcript, cleaned text and readiness checks |
| Pictures | `image_intake.py`, `image_description.py` | Pillow and pillow-heif decode images. Windows reads text. A local vision model can describe the first frame or page. |
| Documents | `intake_processor.py` | pypdf, python-docx, email and HTML parsers extract text. Image-only PDFs need page conversion. |
| Text analysis | `local_ai.py`, `models.py`, `notes.py` | Chunked text, validated summaries, lessons and follow-ups with supporting quotes |
| Persistence | `storage.py`, `intake_storage.py` | SQLite records and FTS5 search, with a LIKE fallback |
| Publication | `obsidian_export.py`, `note_naming.py`, `obsidian_dashboard.py` | One Markdown file per exported note and a separately refreshed dashboard |

The Windows app uses Python 3.13 in `.venv`. Ollama serves both models on `127.0.0.1:11434`. Image requests check the model's vision capability, reject cloud models and use a direct loopback connection. The text model uses the configured `OLLAMA_BASE_URL`. Keep that address local for local text processing. Drive sync, Gmail, public links and model downloads can use the network. Voice2Note has no OpenAI dependency for images. Notion code remains for historical use.

## Working data

```mermaid
erDiagram
    intake_packages ||--o{ intake_sources : groups
    intake_packages ||--o{ intake_package_tags : has
    tags ||--o{ intake_package_tags : labels
    intake_sources o|..o| notes : links
    notes ||--o{ lessons : contains
    notes ||--o{ tasks : contains
    projects o|--o{ tasks : organizes
```

`intake_sources.note_id` is an application link without a database foreign key. The independent `notes.source_id` identifies a note on save. Reusing it replaces the extracted lessons and tasks. Uploading the same file again normally creates a new intake source. The intake index stores source text, so review edits in SQLite need not match the original searchable text.

## Where to look when results differ

| Observation | First check |
| --- | --- |
| File moved to `processed`, attachment missing | Check every source in the package. The Drive archive follows the parent file's status. |
| Text present, no picture description | Confirm direct upload, selected mode and the source warning. |
| Note exists, no actions | Check AI settings, processing issues and exact evidence. A note can have no supported commitments. |
| Approved note still shows review in Obsidian | The initial export preserves the original status. |
| Task differs between dashboard and note | The dashboard reads current SQLite tasks. The exported note is a snapshot. |

See the [SOP](SOP_Voice2Note_Database_Update_2026-07-09.md) for verification, recovery and safe reprocessing.
