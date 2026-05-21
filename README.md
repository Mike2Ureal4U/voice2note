# Voice2Note

Voice2Note watches a local Google Drive intake folder for audio files, transcribes
them locally, structures the note, and sends the result to Notion.

## Known-Good Setup

Project folder:

```text
C:\Users\micha\DEV\voice2note
```

Shared virtual environment:

```text
C:\Users\micha\DEV\envs\main-venv
```

Expected interpreter:

```text
C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe
```

Expected Python version:

```text
3.13.9
```

Local FFmpeg binaries:

```text
C:\Users\micha\DEV\voice2note\tools\ffmpeg\bin\ffmpeg.exe
C:\Users\micha\DEV\voice2note\tools\ffmpeg\bin\ffprobe.exe
```

Local Whisper model cache:

```text
C:\Users\micha\DEV\voice2note\models\faster_whisper
```

Google Drive intake folders:

```text
G:\My Drive\Transcribeit
G:\My Drive\Transcribeit\processed
G:\My Drive\Transcribeit\failed
```

## Daily Use

Use the watcher for normal operation. It waits for audio files in
`G:\My Drive\Transcribeit`, imports them, runs the pipeline, and archives the
original Drive files.

Start the watcher:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
.\start_watcher.ps1
```

You can also run it directly without the launcher:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" ".\watch_intake.py"
```

Keep that PowerShell window open while you want Voice2Note watching for files.

## Check If It Is Running

From any PowerShell window:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -like '*voice2note*watch_intake.py*' } |
  Select-Object ProcessId, CommandLine
```

If you see a row with a `ProcessId`, the watcher is running. If nothing prints,
the watcher is not running.

The watcher also protects itself with a lock file and will exit with a warning if
another `watch_intake.py` process is already active.

## Stop The Watcher Safely

Preferred method: click the PowerShell window running the watcher and press:

```text
Ctrl+C
```

Then confirm it stopped:

```powershell
Get-CimInstance Win32_Process |
  Where-Object { $_.CommandLine -like '*voice2note*watch_intake.py*' } |
  Select-Object ProcessId, CommandLine
```

Only if the watcher is stuck, stop it by process id:

```powershell
Stop-Process -Id <ProcessId>
```

Replace `<ProcessId>` with the id returned by the check command.

## Manual Processing

Use manual processing only when you have already placed audio files directly in:

```text
C:\Users\micha\DEV\voice2note\inbox_audio
```

Run one manual pass:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
& "C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe" ".\main.py"
```

If no supported audio files are in `inbox_audio`, the app exits after logging
that no files were found.

## Verify The Environment

Run these if something seems off:

```powershell
Set-Location "C:\Users\micha\DEV\voice2note"
..\envs\main-venv\Scripts\Activate.ps1
python -c "import sys; print(sys.executable); print(sys.version)"
python -m pip show faster-whisper
.\tools\ffmpeg\bin\ffmpeg.exe -version
.\tools\ffmpeg\bin\ffprobe.exe -version
Test-Path "G:\My Drive\Transcribeit"
Test-Path "G:\My Drive\Transcribeit\processed"
Test-Path "G:\My Drive\Transcribeit\failed"
```

Expected Python executable:

```text
C:\Users\micha\DEV\envs\main-venv\Scripts\python.exe
```

Expected `faster-whisper` package:

```text
faster-whisper 1.2.1
```

## Configuration

Local settings live in:

```text
C:\Users\micha\DEV\voice2note\.env
```

Required Notion-related values:

```text
NOTION_API_TOKEN
NOTION_API_VERSION
VOICE2NOTE_DEFAULT_DATABASE
NOTION_SOURCE_NAME
NOTION_STATUS_NAME
NOTION_WORK_MEETING_DATA_SOURCE_ID
NOTION_WORK_GENERAL_DATA_SOURCE_ID
NOTION_PRIVATE_STUDY_DATA_SOURCE_ID
NOTION_PRIVATE_GENERAL_DATA_SOURCE_ID
NOTION_PRIVATE_MEETING_DATA_SOURCE_ID
```

`VOICE2NOTE_DEFAULT_DATABASE` should normally be:

```text
private_general_notes
```

Current logical database names used by the code:

- `work_meeting_notes`
- `work_general_notes`
- `private_study_notes`
- `private_general_notes`
- `private_meeting_notes`

## File Flow

Automatic watcher flow:

```text
Phone -> Google Drive -> G:\My Drive\Transcribeit -> watch_intake.py -> inbox_audio -> main.py -> Notion
```

After processing:

```text
Original Drive file -> G:\My Drive\Transcribeit\processed
Successful inbox file -> output\processed_inbox_audio
Failed inbox file -> output\failed_inbox_audio
Raw transcript -> output\raw_transcripts
Structured note -> output\structured_notes
Run state -> output\state
Logs -> logs
```

`inbox_audio` is a temporary queue. Files should not remain there after a
successful run.

## Project Files

- `start_watcher.ps1` starts the watcher with the known-good interpreter.
- `watch_intake.py` watches the Google Drive intake folder.
- `main.py` processes files already in `inbox_audio`.
- `config.py` defines local paths and loads `.env`.
- `audio.py` handles audio checks, backups, FFmpeg duration lookup, and splitting.
- `transcription.py` runs local Faster Whisper transcription.
- `notes.py` cleans and structures the transcript.
- `integrations.py` sends completed notes to Notion.
- `pipeline.py` orchestrates one audio file from intake to result.
