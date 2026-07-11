from __future__ import annotations

from dataclasses import asdict
from typing import Optional

from config import REVIEW_QUEUE_DIR
from helpers import write_json
from models import AudioAsset, ProcessingDecision, ProcessingResult, TranscriptBundle


def queue_for_human_review(result: ProcessingResult) -> None:
    review_path = REVIEW_QUEUE_DIR / f"{result.asset.source_path.stem}_review.json"
    write_json(
        review_path,
        {
            "timestamp": result.timestamp,
            "asset": {
                "source_path": str(result.asset.source_path),
                "backup_path": str(result.asset.backup_path) if result.asset.backup_path else None,
                "duration_seconds": result.asset.duration_seconds,
                "split_paths": [str(path) for path in result.asset.split_paths],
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
            "completed": result.completed,
        },
    )


def make_result(
    asset: AudioAsset,
    transcript: TranscriptBundle,
    decision: ProcessingDecision,
    *,
    storage_result: Optional[dict[str, object]] = None,
    notion_result: Optional[dict[str, object]] = None,
    completed: bool = False,
    queue_review: bool = True,
) -> ProcessingResult:
    decision.review_required = queue_review
    result = ProcessingResult(
        asset=asset,
        transcript=transcript,
        decision=decision,
        storage_result=storage_result or {},
        notion_result=notion_result or {},
        completed=completed,
    )
    if queue_review:
        queue_for_human_review(result)
    return result
