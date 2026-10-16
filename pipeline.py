from __future__ import annotations

from pathlib import Path

from audio import (
    audio_quality_ok,
    ffprobe_duration_seconds,
    save_independent_backup,
    split_audio_if_needed,
    verify_backup,
)
from helpers import logger, sha256_file
from local_ai import LocalAIError, extract_note_insights, local_ai_enabled
from models import AudioAsset, ProcessingDecision, ProcessingResult, TranscriptBundle
from notes import (
    build_source_id,
    cleanup_transcript,
    determine_note_type,
    determine_stream,
    is_note_ready_for_db_update,
    save_structured_note,
    structure_note,
    validate_transcript_integrity,
)
from review import make_result
from storage import Voice2NoteStorage
from transcription import save_raw_transcript, transcribe_audio_local


def process_audio_file(
    audio_path: Path,
    *,
    source_filename: str | None = None,
    source_id: str | None = None,
) -> ProcessingResult:
    logger.info("Starting processing for: %s", audio_path)

    asset = AudioAsset(source_path=audio_path)
    transcript = TranscriptBundle()
    decision = ProcessingDecision()

    if not audio_quality_ok(audio_path):
        decision.issues.append("Audio quality check failed. Re-record required.")
        return make_result(asset, transcript, decision, completed=False)

    backup_path = save_independent_backup(audio_path)
    asset.backup_path = backup_path
    asset.checksum = sha256_file(audio_path)

    if not verify_backup(audio_path, backup_path):
        decision.issues.append("Backup verification failed. Re-save and re-verify required.")
        return make_result(asset, transcript, decision, completed=False)

    try:
        asset.duration_seconds = ffprobe_duration_seconds(audio_path)
    except Exception as exc:
        decision.issues.append(f"Duration check failed: {exc}")
        return make_result(asset, transcript, decision, completed=False)

    try:
        asset.split_paths = split_audio_if_needed(audio_path, asset.duration_seconds)
    except Exception as exc:
        decision.issues.append(f"Audio split failed: {exc}")
        return make_result(asset, transcript, decision, completed=False)

    try:
        transcript.raw_text = transcribe_audio_local(asset.split_paths)
    except Exception as exc:
        decision.issues.append(f"Transcription failed: {exc}")
        return make_result(asset, transcript, decision, completed=False)

    transcript.source_filename = source_filename or audio_path.name
    transcript.source_id = source_id or build_source_id(audio_path)
    transcript.raw_transcript_path = save_raw_transcript(
        audio_path,
        transcript.raw_text,
        source_filename=transcript.source_filename,
        source_id=transcript.source_id,
    )
    transcript.cleaned_text = cleanup_transcript(transcript.raw_text)

    if local_ai_enabled():
        try:
            transcript.enrichment = extract_note_insights(transcript.cleaned_text)
        except LocalAIError as exc:
            decision.issues.append(f"Local AI enrichment unavailable: {exc}")

    integrity_ok, integrity_issues = validate_transcript_integrity(
        transcript.raw_text,
        transcript.cleaned_text,
    )
    decision.issues.extend(integrity_issues)

    decision.note_type = determine_note_type(transcript.cleaned_text)
    transcript.structured_text = structure_note(
        transcript.cleaned_text,
        decision.note_type,
        source_filename=transcript.source_filename,
        source_id=transcript.source_id,
        enrichment=transcript.enrichment,
    )
    transcript.structured_note_path = save_structured_note(
        audio_path, transcript.structured_text, label=transcript.enrichment.topic_label,
        content=transcript.enrichment.summary or transcript.cleaned_text,
    )

    ready, readiness_issues = is_note_ready_for_db_update(transcript.structured_text, integrity_ok)
    decision.ready_for_db_update = ready
    decision.issues.extend(readiness_issues)

    if not ready:
        return make_result(asset, transcript, decision, completed=False)

    decision.stream_type = determine_stream(transcript.structured_text)
    decision.database_name = "local_sqlite"
    try:
        storage_result = Voice2NoteStorage().save_note(
            transcript,
            decision,
            audio_path=asset.backup_path or asset.source_path,
        )
    except Exception as exc:
        decision.issues.append(f"Local storage failed: {exc}")
        storage_result = {"success": False, "error": str(exc)}

    success = bool(storage_result.get("success"))
    return make_result(
        asset,
        transcript,
        decision,
        storage_result=storage_result,
        completed=success,
    )
