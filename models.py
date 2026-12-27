from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Optional


class NoteType(str, Enum):
    MEETING = "meeting"
    STUDY = "study"
    GENERAL = "general"
    UNKNOWN = "unknown"


class StreamType(str, Enum):
    WORK = "work"
    PRIVATE = "private"
    UNKNOWN = "unknown"


@dataclass
class ActionItem:
    title: str
    project: Optional[str] = None
    confidence: float = 0.0
    category: str = "action"
    owner: str = ""
    evidence: str = ""


@dataclass
class NoteEnrichment:
    summary: str = ""
    lessons_learned: list[str] = field(default_factory=list)
    actions: list[ActionItem] = field(default_factory=list)
    provider: str = ""
    model: str = ""
    topic_label: str = ""
    warnings: list[str] = field(default_factory=list)


@dataclass
class AudioAsset:
    source_path: Path
    backup_path: Optional[Path] = None
    duration_seconds: Optional[float] = None
    split_paths: list[Path] = field(default_factory=list)
    checksum: Optional[str] = None


@dataclass
class TranscriptBundle:
    raw_text: str = ""
    cleaned_text: str = ""
    structured_text: str = ""
    enrichment: NoteEnrichment = field(default_factory=NoteEnrichment)
    source_filename: str = ""
    source_id: str = ""
    raw_transcript_path: Optional[Path] = None
    structured_note_path: Optional[Path] = None


@dataclass
class ProcessingDecision:
    note_type: NoteType = NoteType.UNKNOWN
    stream_type: StreamType = StreamType.UNKNOWN
    database_name: Optional[str] = None
    ready_for_db_update: bool = False
    review_required: bool = True
    issues: list[str] = field(default_factory=list)


@dataclass
class ProcessingResult:
    asset: AudioAsset
    transcript: TranscriptBundle
    decision: ProcessingDecision
    storage_result: dict[str, Any] = field(default_factory=dict)
    notion_result: dict[str, Any] = field(default_factory=dict)
    completed: bool = False
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
