from __future__ import annotations

import shutil
from dataclasses import asdict
from pathlib import Path

from config import INBOX_DIR, INBOX_FAILED_DIR, INBOX_PROCESSED_DIR, STATE_DIR, ensure_directories
from helpers import logger, write_json
from pipeline import process_audio_file


SUPPORTED_AUDIO_SUFFIXES = {".mp3", ".wav", ".m4a", ".mp4", ".aac"}


def archive_inbox_file(audio_file: Path, completed: bool) -> Path:
    archive_dir = INBOX_PROCESSED_DIR if completed else INBOX_FAILED_DIR
    target_path = archive_dir / audio_file.name
    if not target_path.exists():
        shutil.move(str(audio_file), str(target_path))
        return target_path

    index = 1
    while True:
        candidate = archive_dir / f"{audio_file.stem}_{index}{audio_file.suffix}"
        if not candidate.exists():
            shutil.move(str(audio_file), str(candidate))
            return candidate
        index += 1


def write_processing_result(audio_file: Path, result, archived_source_path: Path) -> None:
    result.asset.source_path = archived_source_path
    state_path = STATE_DIR / f"{audio_file.stem}_result.json"
    write_json(
        state_path,
        {
            "timestamp": result.timestamp,
            "completed": result.completed,
            "asset": {
                "source_path": str(result.asset.source_path),
                "backup_path": str(result.asset.backup_path) if result.asset.backup_path else None,
                "duration_seconds": result.asset.duration_seconds,
                "split_paths": [str(path) for path in result.asset.split_paths],
                "checksum": result.asset.checksum,
            },
            "transcript": {
                "source_filename": result.transcript.source_filename,
                "source_id": result.transcript.source_id,
                "raw_transcript_path": str(result.transcript.raw_transcript_path)
                if result.transcript.raw_transcript_path
                else None,
                "structured_note_path": str(result.transcript.structured_note_path)
                if result.transcript.structured_note_path
                else None,
            },
            "decision": asdict(result.decision),
            "storage_result": result.storage_result,
            "notion_result": result.notion_result,
        },
    )


def process_audio_files(audio_files: list[Path]) -> None:
    if not audio_files:
        logger.info("No audio files found in %s", INBOX_DIR)
        return

    for audio_file in audio_files:
        if not audio_file.exists():
            logger.warning("Inbox audio file is no longer available: %s", audio_file)
            continue
        result = process_audio_file(audio_file)
        archived_source_path = archive_inbox_file(audio_file, completed=result.completed)
        write_processing_result(audio_file, result, archived_source_path)
        logger.info(
            "Finished %s | completed=%s | archived_to=%s",
            audio_file.name,
            result.completed,
            archived_source_path,
        )


def main() -> None:
    ensure_directories()
    audio_files = sorted(
        path
        for path in INBOX_DIR.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_AUDIO_SUFFIXES
    )
    process_audio_files(audio_files)


if __name__ == "__main__":
    main()
