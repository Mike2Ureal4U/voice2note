# Voice2Note

## Python Quick Start

Environment contract for this project:

```text
Shared virtual environment: C:\Users\micha\Documents\DEV\envs\main-venv
Expected Python version: 3.13.9
Expected interpreter: C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe
```

Plain-English rule:
When this virtual environment is activated, commands like `python` and `pip`
use the copies inside `envs/main-venv` first, before anything else on the
machine.

Activate the shared virtual environment in PowerShell:

```powershell
..\envs\main-venv\Scripts\Activate.ps1
```

Check that the correct Python is active:

```powershell
python -c "import sys; print(sys.executable)"
python -c "import sys; print(sys.version)"
python -m pip --version
```

Check your output against this contract:

```text
C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe
3.13.9
```

Note:
`python -m pip --version` usually reports only the major/minor interpreter
version, such as `python 3.13`. That is expected and still matches Python
`3.13.9`.

Install dependencies:

```powershell
python -m pip install faster-whisper
```

There is currently no `requirements.txt` file in this folder. The code imports
`faster_whisper` directly in `transcription.py`, so that is the package that
must be installed for transcription to work.

## Notion Setup

Voice2Note now supports a real Notion handoff using the official API.

Create a local config file:

```powershell
Copy-Item .\.env.example .\.env
```

Fill in these values in `.env`:

```text
NOTION_API_TOKEN
NOTION_API_VERSION
VOICE2NOTE_DEFAULT_DATABASE
NOTION_SOURCE_NAME
NOTION_STATUS_NAME
NOTION_TAGS
NOTION_WORK_MEETING_DATA_SOURCE_ID
NOTION_WORK_GENERAL_DATA_SOURCE_ID
NOTION_PRIVATE_STUDY_DATA_SOURCE_ID
NOTION_PRIVATE_GENERAL_DATA_SOURCE_ID
NOTION_PRIVATE_MEETING_DATA_SOURCE_ID
```

Important:

- the IDs above can be either a modern Notion `data_source_id` or a legacy `collection://...` database id
- the Notion integration must be shared with each target database or data source
- `VOICE2NOTE_DEFAULT_DATABASE` is optional and can be set to a logical name such as `private_general_notes`
- if you use the legacy schema provided by your Notion agent, `NOTION_SOURCE_NAME` and `NOTION_STATUS_NAME` must exactly match the Notion option names

Current known private general database from your Notion agent:

```text
collection://f317fe9e-5f71-4dcb-bc90-72f47cf11b55
```

Current logical database names used by the code:

- `work_meeting_notes`
- `work_general_notes`
- `private_study_notes`
- `private_general_notes`
- `private_meeting_notes`

Set up local FFmpeg binaries for this project:

```text
voice2note/tools/ffmpeg/bin/ffmpeg.exe
voice2note/tools/ffmpeg/bin/ffprobe.exe
```

`voice2note` now expects those binaries inside the project folder and does not rely on global PATH.

Whisper models are also stored locally for this project under:

```text
voice2note/models/faster_whisper/
```

Run the app:

```powershell
python .\main.py
```

Inbox file lifecycle:

```text
Drop new audio into voice2note/inbox_audio
main.py processes each file once
processed files are moved to output/processed_inbox_audio
incomplete or failed files are moved to output/failed_inbox_audio
```

`inbox_audio` is now treated as a temporary intake queue. Files should not stay
there after a run, otherwise they would be picked up again the next time the
program starts.

## Automatic Intake

Google Drive intake folder contract:

```text
Local synced intake folder: G:\My Drive\Transcribeit
Processed intake archive: G:\My Drive\Transcribeit\processed
Failed intake archive: G:\My Drive\Transcribeit\failed
```

Automatic intake flow:

```text
Phone -> Google Drive intake folder -> local synced folder -> watch_intake.py ->
voice2note/inbox_audio -> main.py -> structured note -> Notion handoff
```

Run the intake watcher:

```powershell
python .\watch_intake.py
```

What the watcher does:

- polls `G:\My Drive\Transcribeit` for supported audio files
- waits until a file size is stable before importing it
- copies the file into `voice2note/inbox_audio`
- moves the original intake file into `processed` so it does not re-trigger
- runs the existing `main.py` pipeline, which then archives inbox files after processing
- allows only one `watch_intake.py` process at a time and exits with a warning if another watcher is already running

The watcher uses only the local synced Google Drive folder. It does not call the
Google Drive web API directly.

## Project Structure

- `main.py`
  CLI entrypoint. Finds audio files in `inbox_audio`, runs the pipeline, and writes state output.
- `watch_intake.py`
  Watches the local Google Drive intake folder, imports new audio into `inbox_audio`, and triggers processing.
- `config.py`
  Central path configuration and directory creation, including the Google Drive intake folders.
- `models.py`
  Shared enums and dataclasses used across the pipeline.
- `audio.py`
  Audio QC, backup, local-FFmpeg duration lookup, and file splitting.
- `transcription.py`
  Local transcription and raw transcript file output.
- `notes.py`
  Transcript cleanup, note typing, structuring, readiness checks, and routing.
- `integrations.py`
  External system hooks, including the Notion API handoff.
- `review.py`
  Review queue output and result construction helpers.
- `pipeline.py`
  End-to-end orchestration for processing one audio file.
- `helpers.py`
  Shared utilities such as JSON writing, checksums, subprocess execution, and logger access.
- `logging_utils.py`
  Logging configuration for the app.
