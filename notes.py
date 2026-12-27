from __future__ import annotations

import os
import re
from datetime import datetime
from pathlib import Path
from typing import Optional

from config import STRUCTURED_NOTES_DIR
from models import NoteEnrichment, NoteType, StreamType
from note_naming import topic_label


def cleanup_transcript(raw_text: str) -> str:
    """
    Placeholder cleanup.
    In production, use a local LLM or a rules-based pass.
    Constraint: wording can be corrected, meaning should not change.
    """
    text = raw_text.strip()
    text = text.replace("  ", " ")
    return text


def validate_transcript_integrity(raw_text: str, cleaned_text: str) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if not raw_text.strip():
        issues.append("Raw transcript is empty.")
    if len(cleaned_text.strip()) < max(20, int(len(raw_text.strip()) * 0.2)):
        issues.append("Cleaned transcript appears unexpectedly short.")
    return (len(issues) == 0, issues)


def determine_note_type(text: str) -> NoteType:
    lowered = text.lower()
    if any(token in lowered for token in ["agenda", "attendees", "action items", "meeting"]):
        return NoteType.MEETING
    if any(token in lowered for token in ["study", "lesson", "learning", "concept"]):
        return NoteType.STUDY
    if lowered.strip():
        return NoteType.GENERAL
    return NoteType.UNKNOWN


def build_source_id(audio_path: Path) -> str:
    timestamp = datetime.fromtimestamp(audio_path.stat().st_mtime)
    date_prefix = timestamp.strftime("%y%m%d")
    numeric_tokens = re.findall(r"\d+", audio_path.stem)
    if not numeric_tokens:
        raise ValueError(f"Expected a numeric token in source filename: {audio_path.name}")
    return f"{date_prefix}_{numeric_tokens[-1]}"


def structure_note(
    cleaned_text: str,
    note_type: NoteType,
    *,
    source_filename: str,
    source_id: str,
    enrichment: Optional[NoteEnrichment] = None,
) -> str:
    title = f"# {note_type.value.title()} Note - {source_id}"
    body = cleaned_text.strip()
    sections = [
        f"{title}\n\n"
        "## Source Metadata\n\n"
        f"Original File: {source_filename}\n"
        f"Entry ID: {source_id}\n\n"
        "## Source Transcript\n\n"
        f"{body}\n",
    ]

    if enrichment and enrichment.summary:
        sections.append(f"\n## Summary\n\n{enrichment.summary}\n")

    if enrichment and enrichment.lessons_learned:
        lessons = "\n".join(f"- {lesson}" for lesson in enrichment.lessons_learned)
        sections.append(f"\n## Lessons Learned\n\n{lessons}\n")

    if enrichment:
        for category, heading in [('action', 'Actions'), ('waiting_on', 'Waiting on'), ('suggested', 'Suggested follow-ups')]:
            action_lines = []
            for action in enrichment.actions:
                if action.category != category:
                    continue
                project = f" ({action.project})" if action.project else ""
                action_lines.append(f"[ ]{project} {action.title}")
            sections.append(f"\n## {heading}\n\n" + ('\n'.join(action_lines) or '(None extracted.)') + '\n')

    return "".join(sections)


def save_structured_note(audio_path: Path, structured_text: str, *, label: str = '', content: str = '') -> Path:
    topic = topic_label(label, content or structured_text)
    path = STRUCTURED_NOTES_DIR / f"{audio_path.stem} - {topic}_structured.md"
    path.write_text(structured_text, encoding="utf-8")
    return path


def is_note_ready_for_db_update(structured_text: str, integrity_ok: bool) -> tuple[bool, list[str]]:
    issues: list[str] = []
    if not integrity_ok:
        issues.append("Transcript integrity validation failed.")
    if len(structured_text.split()) < 10:
        issues.append("Structured note is too short for reliable database updates.")
    return (len(issues) == 0, issues)


def determine_stream(structured_text: str) -> StreamType:
    lowered = structured_text.lower()
    work_markers = ["project", "client", "proposal", "meeting", "deadline", "stakeholder"]
    private_markers = ["personal", "home", "health", "study", "journal"]
    work_hits = sum(1 for marker in work_markers if marker in lowered)
    private_hits = sum(1 for marker in private_markers if marker in lowered)

    if work_hits > private_hits:
        return StreamType.WORK
    if private_hits > work_hits:
        return StreamType.PRIVATE
    return StreamType.UNKNOWN


def select_database(stream: StreamType, note_type: NoteType) -> Optional[str]:
    mapping = {
        (StreamType.WORK, NoteType.MEETING): "work_meeting_notes",
        (StreamType.WORK, NoteType.GENERAL): "work_general_notes",
        (StreamType.PRIVATE, NoteType.STUDY): "private_study_notes",
        (StreamType.PRIVATE, NoteType.GENERAL): "private_general_notes",
        (StreamType.PRIVATE, NoteType.MEETING): "private_meeting_notes",
    }
    explicit_match = mapping.get((stream, note_type))
    if explicit_match:
        return explicit_match

    fallback_database = os.getenv("VOICE2NOTE_DEFAULT_DATABASE")
    if fallback_database:
        return fallback_database

    return None
