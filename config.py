from __future__ import annotations

import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


def load_env_file() -> None:
    if not ENV_FILE.exists():
        return

    for raw_line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


load_env_file()

TOOLS_DIR = BASE_DIR / "tools"
FFMPEG_DIR = TOOLS_DIR / "ffmpeg"
FFMPEG_BIN_DIR = FFMPEG_DIR / "bin"
MODELS_DIR = BASE_DIR / "models"
WHISPER_MODELS_DIR = MODELS_DIR / "faster_whisper"
INBOX_DIR = BASE_DIR / "inbox_audio"
INTAKE_DIR = Path(os.getenv("VOICE2NOTE_INTAKE_DIR", "").strip() or r"G:\My Drive\Transcribeit")
INTAKE_PROCESSED_DIR = INTAKE_DIR / "processed"
INTAKE_FAILED_DIR = INTAKE_DIR / "failed"
WORK_DIR = BASE_DIR / "work"
OUTPUT_DIR = BASE_DIR / "output"
LOCAL_DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = LOCAL_DATA_DIR / "voice2note.db"
INTAKE_STORAGE_DIR = LOCAL_DATA_DIR / "intake"
GMAIL_DATA_DIR = LOCAL_DATA_DIR / "gmail"
GMAIL_CREDENTIALS_PATH = BASE_DIR / "gmail_credentials.json"
GMAIL_TOKEN_PATH = GMAIL_DATA_DIR / "token.json"
LOG_DIR = BASE_DIR / "logs"
INBOX_PROCESSED_DIR = OUTPUT_DIR / "processed_inbox_audio"
INBOX_FAILED_DIR = OUTPUT_DIR / "failed_inbox_audio"
RAW_TRANSCRIPTS_DIR = OUTPUT_DIR / "raw_transcripts"
STRUCTURED_NOTES_DIR = OUTPUT_DIR / "structured_notes"
REVIEW_QUEUE_DIR = OUTPUT_DIR / "review_queue"
BACKUP_DIR = OUTPUT_DIR / "audio_backups"
STATE_DIR = OUTPUT_DIR / "state"

ALL_DIRECTORIES = [
    TOOLS_DIR,
    FFMPEG_DIR,
    FFMPEG_BIN_DIR,
    MODELS_DIR,
    WHISPER_MODELS_DIR,
    INBOX_DIR,
    WORK_DIR,
    OUTPUT_DIR,
    LOCAL_DATA_DIR,
    INTAKE_STORAGE_DIR,
    GMAIL_DATA_DIR,
    LOG_DIR,
    INBOX_PROCESSED_DIR,
    INBOX_FAILED_DIR,
    RAW_TRANSCRIPTS_DIR,
    STRUCTURED_NOTES_DIR,
    REVIEW_QUEUE_DIR,
    BACKUP_DIR,
    STATE_DIR,
]


def ensure_directories() -> None:
    for directory in ALL_DIRECTORIES:
        directory.mkdir(parents=True, exist_ok=True)
