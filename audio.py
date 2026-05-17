from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from config import BACKUP_DIR, FFMPEG_BIN_DIR, WORK_DIR
from helpers import run_command, sha256_file


def audio_quality_ok(audio_path: Path) -> bool:
    """
    Placeholder for audio QC.
    Current basic logic:
    - file exists
    - file size above a minimal threshold

    Future improvements:
    - detect clipping
    - detect long silence ratio
    - detect average loudness
    - speech presence detection
    """
    if not audio_path.exists():
        return False
    min_size_bytes = 32_000
    return audio_path.stat().st_size >= min_size_bytes


def save_independent_backup(audio_path: Path) -> Path:
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = BACKUP_DIR / f"{audio_path.stem}_{timestamp}{audio_path.suffix}"
    shutil.copy2(audio_path, backup_path)
    return backup_path


def verify_backup(source_path: Path, backup_path: Path) -> bool:
    return sha256_file(source_path) == sha256_file(backup_path)


def resolve_ffmpeg_binary(name: str) -> str:
    local_binary = FFMPEG_BIN_DIR / f"{name}.exe"
    if local_binary.exists():
        return str(local_binary)

    raise RuntimeError(
        f"Missing local {name}.exe. Expected it at: {local_binary}. "
        "Install FFmpeg for this project under voice2note/tools/ffmpeg/bin."
    )


def ffprobe_duration_seconds(audio_path: Path) -> float:
    cmd = [
        resolve_ffmpeg_binary("ffprobe"),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(audio_path),
    ]
    result = run_command(cmd)
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()}")
    return float(result.stdout.strip())


def split_audio_if_needed(audio_path: Path, duration_seconds: float, max_seconds: int = 3600) -> list[Path]:
    if duration_seconds <= max_seconds:
        return [audio_path]

    output_pattern = WORK_DIR / f"{audio_path.stem}_part_%03d{audio_path.suffix}"
    cmd = [
        resolve_ffmpeg_binary("ffmpeg"),
        "-i",
        str(audio_path),
        "-f",
        "segment",
        "-segment_time",
        str(max_seconds),
        "-c",
        "copy",
        str(output_pattern),
        "-y",
    ]
    result = run_command(cmd)
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg split failed: {result.stderr.strip()}")

    parts = sorted(WORK_DIR.glob(f"{audio_path.stem}_part_*{audio_path.suffix}"))
    if not parts:
        raise RuntimeError("Audio split completed but no segment files were found.")
    return parts
