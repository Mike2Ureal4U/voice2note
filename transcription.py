from __future__ import annotations

from pathlib import Path

from config import RAW_TRANSCRIPTS_DIR, WHISPER_MODELS_DIR


DEFAULT_WHISPER_MODEL_SIZE = "base"


def transcribe_audio_local(audio_paths: list[Path]) -> str:
    """
    Local transcription using faster-whisper

    Requirements:
        pip install faster-whisper

    Notes:
    - Uses CPU by default; will use GPU if available
    - Model size can be adjusted (tiny, base, small, medium, large-v2)
    - Models are cached locally under voice2note/models/faster_whisper
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError as exc:
        raise RuntimeError("faster-whisper not installed. Run: pip install faster-whisper") from exc

    model = WhisperModel(
        DEFAULT_WHISPER_MODEL_SIZE,
        device="cpu",
        compute_type="int8",
        download_root=str(WHISPER_MODELS_DIR),
    )

    full_text: list[str] = []
    for path in audio_paths:
        segments, _ = model.transcribe(str(path))
        text_parts = [segment.text.strip() for segment in segments]
        full_text.append(" ".join(text_parts))

    return "\n\n".join(full_text)


def save_raw_transcript(
    audio_path: Path,
    raw_text: str,
    *,
    source_filename: str,
    source_id: str,
) -> Path:
    path = RAW_TRANSCRIPTS_DIR / f"{audio_path.stem}_raw.txt"
    transcript_text = (
        f"Original File: {source_filename}\n"
        f"Entry ID: {source_id}\n\n"
        f"{raw_text}"
    )
    path.write_text(transcript_text, encoding="utf-8")
    return path
