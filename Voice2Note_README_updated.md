# Voice2Note

## Start Here

This project can be run in two main ways:

1. **VS Code session** — useful when developing, debugging, or inspecting files
2. **Straight execution session** — useful when you just want to run the program from PowerShell without opening VS Code

For day-to-day operation, the recommended approach is the **straight execution session** with a short PowerShell launcher script.

---

## Quick Run Options

### Option A — VS Code session

Use this when you want an interactive development session.

#### 1. Open the project folder in VS Code

Open the `voice2note` project folder.

#### 2. Open a terminal in VS Code

Use the integrated PowerShell terminal.

#### 3. Activate the shared virtual environment

```powershell
..\envs\main-venv\Scripts\Activate.ps1
```

#### 4. Verify the correct Python is active

```powershell
python -c "import sys; print(sys.executable)"
python -c "import sys; print(sys.version)"
python -m pip --version
```

Expected interpreter:

```text
C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe
```

Expected Python version:

```text
3.13.9
```

#### 5. Run the app

Manual processing:

```powershell
python .\main.py
```

Automatic intake watcher:

```powershell
python .\watch_intake.py
```

---

### Option B — Straight execution session (no VS Code)

Use this when you want to run the app directly from PowerShell.

#### 1. Open PowerShell

#### 2. Change to the project folder

```powershell
cd C:\Users\micha\Documents\DEV\voice2note
```

#### 3. Run the program directly with the intended interpreter

Manual processing:

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" ".\main.py"
```

Automatic intake watcher:

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" ".\watch_intake.py"
```

### Important note

When you call the interpreter directly like this, you do **not** need to activate the virtual environment first.

This is often the more deterministic way to run the project because it removes ambiguity about which Python is being used.

---

## Recommended Daily Run Method

For regular operation, use a short PowerShell launcher script so you do not have to type the full interpreter path each time.

Create a file named:

```text
run_voice2note.ps1
```

Put this in the file:

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" `
"C:\Users\micha\Documents\DEV\voice2note\watch_intake.py"
```

Then run it from PowerShell:

```powershell
.\run_voice2note.ps1
```

### Why this is recommended

- shorter command
- always uses the correct interpreter
- no need to activate the environment manually
- easier to treat the program like a real tool instead of a development task

You can also create a second launcher for manual runs if needed:

```text
run_voice2note_manual.ps1
```

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" `
"C:\Users\micha\Documents\DEV\voice2note\main.py"
```

---

## Environment Contract

Shared virtual environment:

```text
C:\Users\micha\Documents\DEV\envs\main-venv
```

Expected Python version:

```text
3.13.9
```

Expected interpreter:

```text
C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe
```

Plain-English rule:

When this virtual environment is activated, commands like `python` and `pip` use the copies inside `envs/main-venv` first, before anything else on the machine.

When you run the interpreter by full path, that same environment is used directly without activation.

---

## One-Time Setup

### Install dependencies

You do **not** need to do this every time.

Only do this when:

- setting up the project for the first time
- rebuilding the virtual environment
- adding new packages
- fixing a missing-package issue

```powershell
python -m pip install faster-whisper
```

There is currently no `requirements.txt` file in this folder. The code imports `faster_whisper` directly in `transcription.py`, so that is the package that must be installed for transcription to work.

---

## Notion Setup

Voice2Note now supports a real Notion handoff using the official API.

### Create a local config file

```powershell
Copy-Item .\.env.example .\.env
```

### Fill in these values in `.env`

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

### Important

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

---

## Local Dependencies

### FFmpeg binaries

Store local FFmpeg binaries for this project here:

```text
voice2note/tools/ffmpeg/bin/ffmpeg.exe
voice2note/tools/ffmpeg/bin/ffprobe.exe
```

`voice2note` expects those binaries inside the project folder and does not rely on global PATH.

### Whisper models

Whisper models are stored locally for this project under:

```text
voice2note/models/faster_whisper/
```

---

## Inbox File Lifecycle

```text
Drop new audio into voice2note/inbox_audio
main.py processes each file once
processed files are moved to output/processed_inbox_audio
incomplete or failed files are moved to output/failed_inbox_audio
```

`inbox_audio` is treated as a temporary intake queue. Files should not stay there after a run, otherwise they would be picked up again the next time the program starts.

---

## Automatic Intake

### Google Drive intake folder contract

```text
Local synced intake folder: G:\My Drive\Transcribeit
Processed intake archive: G:\My Drive\Transcribeit\processed
Failed intake archive: G:\My Drive\Transcribeit\failed
```

### Automatic intake flow

```text
Phone -> Google Drive intake folder -> local synced folder -> watch_intake.py -> voice2note/inbox_audio -> main.py -> structured note -> Notion handoff
```

### Run the intake watcher

VS Code session:

```powershell
python .\watch_intake.py
```

Straight execution session:

```powershell
& "C:\Users\micha\Documents\DEV\envs\main-venv\Scripts\python.exe" "C:\Users\micha\Documents\DEV\voice2note\watch_intake.py"
```

Or recommended launcher:

```powershell
.\run_voice2note.ps1
```

### What the watcher does

- polls `G:\My Drive\Transcribeit` for supported audio files
- waits until a file size is stable before importing it
- copies the file into `voice2note/inbox_audio`
- moves the original intake file into `processed` so it does not re-trigger
- runs the existing `main.py` pipeline, which then archives inbox files after processing
- allows only one `watch_intake.py` process at a time and exits with a warning if another watcher is already running

The watcher uses only the local synced Google Drive folder. It does not call the Google Drive web API directly.

---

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
