# Voice2Note Data Flow Diagram

This diagram shows the current Voice2Note data flow from audio intake through transcription, local enrichment, SQLite persistence, human review, and optional Notion sync. Function and model names match the Python codebase.

## Main Data Flow

```mermaid
flowchart LR
    drive[Google Drive intake<br/>G:\My Drive\Transcribeit]
    manual[Manual inbox<br/>inbox_audio]
    processedDrive[(Drive processed / failed folders)]
    inbox[(Local inbox_audio)]
    processedInbox[(output\processed_inbox_audio<br/>output\failed_inbox_audio)]
    backups[(output\audio_backups)]
    rawFiles[(output\raw_transcripts)]
    structuredFiles[(output\structured_notes)]
    stateFiles[(output\state result JSON)]
    sqlite[(SQLite<br/>data\voice2note.db)]
    app[Local web app<br/>FastAPI + web UI]
    notion[(Notion<br/>Voice Notes - Inbox<br/>Tasks Private optional)]
    ollama[Ollama API<br/>qwen2.5:3b]
    whisper[Faster Whisper<br/>base CPU int8]
    ffmpeg[FFmpeg / FFprobe]

    drive -->|watch_intake_folder| W1[watch_intake.py]
    W1 --> W2[iter_intake_files]
    W2 --> W3[process_intake_file]
    W3 --> W4[claim_intake_file]
    W3 --> W5[import_audio_file]
    W5 --> W6[wait_until_file_is_ready]
    W5 --> W7[make_inbox_path]
    W5 --> W8[copy_file_resiliently]
    W8 --> inbox
    W3 --> W9[archive_source_file]
    W9 --> processedDrive

    manual --> inbox
    inbox --> M1[main.py main]
    W3 --> M2[process_audio_files]
    M1 --> M2
    M2 --> P0[pipeline.process_audio_file]

    P0 --> D1[AudioAsset]
    P0 --> D2[TranscriptBundle]
    P0 --> D3[ProcessingDecision]

    P0 --> A1[audio_quality_ok]
    A1 -->|fail| R1[review.make_result<br/>completed=false]

    A1 --> A2[save_independent_backup]
    A2 --> backups
    A2 --> A3[sha256_file]
    A3 --> A4[verify_backup]
    A4 -->|fail| R1

    A4 --> A5[ffprobe_duration_seconds]
    A5 --> ffmpeg
    A5 --> A6[split_audio_if_needed]
    A6 --> ffmpeg
    A6 --> D1

    A6 --> T1[transcribe_audio_local]
    T1 --> whisper
    T1 --> D2

    D2 --> N1[build_source_id]
    D2 --> T2[save_raw_transcript]
    T2 --> rawFiles
    D2 --> N2[cleanup_transcript]

    N2 --> L1{local_ai_enabled?}
    L1 -->|yes| L2[extract_note_insights]
    L2 --> ollama
    L2 --> L3[parse_enrichment_response]
    L3 --> D4[NoteEnrichment<br/>summary, lessons, actions]
    D4 --> D5[ActionItem]
    L1 -->|no| D4

    N2 --> N3[validate_transcript_integrity]
    N2 --> N4[determine_note_type]
    D4 --> N5[structure_note]
    N4 --> N5
    N5 --> T3[save_structured_note]
    T3 --> structuredFiles
    N5 --> N6[is_note_ready_for_db_update]
    N6 -->|not ready| R1

    N6 --> N7[determine_stream]
    N7 --> S1[Voice2NoteStorage.save_note]
    D2 --> S1
    D3 --> S1
    S1 --> S2[initialize / migrate schema]
    S1 --> S3[_get_or_create_project]
    S1 --> sqlite
    sqlite --> Q1[(notes)]
    sqlite --> Q2[(lessons)]
    sqlite --> Q3[(tasks)]
    sqlite --> Q4[(projects)]

    S1 --> R2[review.make_result<br/>ProcessingResult completed=true]
    R1 --> M3[archive_inbox_file]
    R2 --> M3
    M3 --> processedInbox
    M3 --> M4[write_processing_result]
    M4 --> stateFiles

    sqlite --> app
    app --> API1[list_notes / get_note]
    app --> API2[update_note_status]
    app --> API3[list_tasks / update_task]
    app --> API4[list_projects / create_project]
    API2 --> sqlite
    API3 --> sqlite
    API4 --> sqlite

    app -->|approved note only| NS1[sync_note_to_notion]
    NS1 --> NS2[_validate_schema]
    NS1 --> NS3[_upsert_note_page]
    NS1 --> NS4[_sync_tasks]
    NS2 --> notion
    NS3 --> notion
    NS4 --> notion
    NS1 --> S4[update_note_notion_sync]
    NS4 --> S5[update_task_notion_sync]
    S4 --> sqlite
    S5 --> sqlite
```

## Core Python Models

```mermaid
classDiagram
    class AudioAsset {
        Path source_path
        Optional~Path~ backup_path
        Optional~float~ duration_seconds
        list~Path~ split_paths
        Optional~str~ checksum
    }

    class TranscriptBundle {
        str raw_text
        str cleaned_text
        str structured_text
        NoteEnrichment enrichment
        str source_filename
        str source_id
        Optional~Path~ raw_transcript_path
        Optional~Path~ structured_note_path
    }

    class NoteEnrichment {
        str summary
        list~str~ lessons_learned
        list~ActionItem~ actions
        str provider
        str model
    }

    class ActionItem {
        str title
        Optional~str~ project
        float confidence
    }

    class ProcessingDecision {
        NoteType note_type
        StreamType stream_type
        Optional~str~ database_name
        bool ready_for_db_update
        bool review_required
        list~str~ issues
    }

    class ProcessingResult {
        AudioAsset asset
        TranscriptBundle transcript
        ProcessingDecision decision
        dict storage_result
        dict notion_result
        bool completed
        str timestamp
    }

    class NoteType {
        meeting
        study
        general
        unknown
    }

    class StreamType {
        work
        private
        unknown
    }

    ProcessingResult --> AudioAsset
    ProcessingResult --> TranscriptBundle
    ProcessingResult --> ProcessingDecision
    TranscriptBundle --> NoteEnrichment
    NoteEnrichment --> ActionItem
    ProcessingDecision --> NoteType
    ProcessingDecision --> StreamType
```

## SQLite Entity Flow

```mermaid
erDiagram
    notes ||--o{ lessons : "note_id"
    notes ||--o{ tasks : "note_id"
    projects ||--o{ tasks : "project_id"

    notes {
        integer id PK
        text source_id UK
        text source_filename
        text audio_path
        text note_type
        text stream_type
        text status
        text raw_transcript
        text cleaned_transcript
        text structured_text
        text summary
        text issues_json
        text notion_page_id
        text notion_page_url
        text notion_sync_status
        text notion_synced_at
        text notion_sync_error
        text created_at
        text updated_at
    }

    lessons {
        integer id PK
        integer note_id FK
        text text
        integer position
    }

    tasks {
        integer id PK
        integer note_id FK
        integer project_id FK
        text title
        real confidence
        text status
        text notion_page_id
        text notion_page_url
        text notion_sync_status
        text notion_synced_at
        text notion_sync_error
        text created_at
        text updated_at
    }

    projects {
        integer id PK
        text name UK
        integer active
        text notion_page_id
        text created_at
    }
```

## Review and Sync Gate

```mermaid
flowchart LR
    note[SQLite note status=review]
    review[Review note<br/>summary, lessons, actions, transcript, sync state]
    edit[Edit tasks/projects as needed]
    approve{Approve note?}
    unapproved[Archive or leave unapproved]
    approved[SQLite note status=approved]
    sync{Sync to Notion?}
    localOnly[Remain local]
    notionSync[sync_note_to_notion]
    notionPage[Create/update Notion page<br/>and optional task pages]

    note --> review --> edit --> approve
    approve -->|No| unapproved
    approve -->|Yes| approved
    approved --> sync
    sync -->|No| localOnly
    sync -->|Yes| notionSync --> notionPage
```

## Key Function Responsibilities

- `watch_intake_folder()` polls the Google Drive intake folder and prevents duplicate watcher instances.
- `process_intake_file()` claims, imports, archives, and hands the local inbox file to processing.
- `process_audio_files()` loops local inbox files and writes result JSON state.
- `process_audio_file()` is the central pipeline orchestrator.
- `audio_quality_ok()`, `save_independent_backup()`, `verify_backup()`, `ffprobe_duration_seconds()`, and `split_audio_if_needed()` prepare safe audio input.
- `transcribe_audio_local()` produces the raw transcript with Faster Whisper.
- `save_raw_transcript()` writes the raw transcript file.
- `cleanup_transcript()`, `validate_transcript_integrity()`, `determine_note_type()`, `structure_note()`, `save_structured_note()`, `is_note_ready_for_db_update()`, and `determine_stream()` prepare the note package.
- `local_ai_enabled()`, `extract_note_insights()`, and `parse_enrichment_response()` enrich the note with summary, lessons, and actions.
- `Voice2NoteStorage.save_note()` persists notes, lessons, tasks, and projects to SQLite.
- FastAPI handlers in `app.py` expose local review, approval, task/project editing, and sync commands.
- `sync_note_to_notion()` validates the approved note, upserts the Notion page, optionally syncs tasks, and writes sync metadata back to SQLite.
