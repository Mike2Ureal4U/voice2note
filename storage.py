from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from config import DATABASE_PATH
from models import ProcessingDecision, TranscriptBundle
from note_naming import topic_label


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id TEXT NOT NULL UNIQUE,
    source_filename TEXT NOT NULL,
    audio_path TEXT,
    note_type TEXT NOT NULL,
    stream_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'review',
    raw_transcript TEXT NOT NULL,
    cleaned_transcript TEXT NOT NULL,
    structured_text TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    issues_json TEXT NOT NULL DEFAULT '[]',
    notion_page_id TEXT,
    notion_page_url TEXT,
    notion_sync_status TEXT NOT NULL DEFAULT 'not_synced',
    notion_synced_at TEXT,
    notion_sync_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lessons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    text TEXT NOT NULL,
    position INTEGER NOT NULL DEFAULT 0,
    lesson_type TEXT NOT NULL DEFAULT 'Lesson',
    confidence REAL NOT NULL DEFAULT 1.0,
    notion_page_id TEXT,
    notion_page_url TEXT,
    notion_sync_status TEXT NOT NULL DEFAULT 'not_synced',
    notion_synced_at TEXT,
    notion_sync_error TEXT
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    active INTEGER NOT NULL DEFAULT 1,
    notion_page_id TEXT,
    notion_page_url TEXT,
    notion_sync_status TEXT NOT NULL DEFAULT 'not_synced',
    notion_synced_at TEXT,
    notion_sync_error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    project_id INTEGER REFERENCES projects(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'inbox',
    notion_page_id TEXT,
    notion_page_url TEXT,
    notion_sync_status TEXT NOT NULL DEFAULT 'not_synced',
    notion_synced_at TEXT,
    notion_sync_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notes_updated_at ON notes(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_note_id ON tasks(note_id);
CREATE INDEX IF NOT EXISTS idx_lessons_note_id ON lessons(note_id);
"""

DEFAULT_PROJECTS = {
    "Interview Enhancement": None,
    "Computer Data Organization": None,
    "AV Twitch": None,
    "AV Instagram": None,
    "Job Search": None,
    "Bank Application": None,
    "AV Art Gallery": None,
    "Taxes": None,
    "Learn Python": None,
    "Miscellaneous": None,
}

MIGRATION_COLUMNS = {
    "lessons": {
        "project_id": "INTEGER REFERENCES projects(id) ON DELETE SET NULL",
        "lesson_type": "TEXT NOT NULL DEFAULT 'Lesson'",
        "confidence": "REAL NOT NULL DEFAULT 1.0",
        "notion_page_id": "TEXT",
        "notion_page_url": "TEXT",
        "notion_sync_status": "TEXT NOT NULL DEFAULT 'not_synced'",
        "notion_synced_at": "TEXT",
        "notion_sync_error": "TEXT",
    },
    "notes": {
        "topic_label": "TEXT NOT NULL DEFAULT ''",
        "obsidian_export_status": "TEXT NOT NULL DEFAULT 'not_exported'",
        "obsidian_path": "TEXT",
        "obsidian_exported_at": "TEXT",
        "obsidian_export_error": "TEXT",
        "notion_page_id": "TEXT",
        "notion_page_url": "TEXT",
        "notion_sync_status": "TEXT NOT NULL DEFAULT 'not_synced'",
        "notion_synced_at": "TEXT",
        "notion_sync_error": "TEXT",
    },
    "projects": {
        "notion_page_id": "TEXT",
        "notion_page_url": "TEXT",
        "notion_sync_status": "TEXT NOT NULL DEFAULT 'not_synced'",
        "notion_synced_at": "TEXT",
        "notion_sync_error": "TEXT",
    },
    "tasks": {
        "category": "TEXT NOT NULL DEFAULT 'action'",
        "owner": "TEXT NOT NULL DEFAULT ''",
        "evidence": "TEXT NOT NULL DEFAULT ''",
        "notion_page_id": "TEXT",
        "notion_page_url": "TEXT",
        "notion_sync_status": "TEXT NOT NULL DEFAULT 'not_synced'",
        "notion_synced_at": "TEXT",
        "notion_sync_error": "TEXT",
    },
}


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


class Voice2NoteStorage:
    def __init__(self, database_path: Path = DATABASE_PATH, *, obsidian_directory: Path | None = None):
        self.database_path = Path(database_path)
        from obsidian_export import configured_directory
        self.obsidian_directory = obsidian_directory
        if obsidian_directory is None and self.database_path.resolve() == Path(DATABASE_PATH).resolve():
            self.obsidian_directory = configured_directory()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection:
            connection.executescript(SCHEMA)
            self._migrate_columns(connection)
            now = _timestamp()
            connection.executemany(
                """
                INSERT INTO projects (name, notion_page_id, created_at)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    notion_page_id = COALESCE(projects.notion_page_id, excluded.notion_page_id)
                """,
                ((name, notion_page_id, now) for name, notion_page_id in DEFAULT_PROJECTS.items()),
            )
            miscellaneous = connection.execute(
                "SELECT id FROM projects WHERE name = 'Miscellaneous' COLLATE NOCASE"
            ).fetchone()
            if miscellaneous is None:
                raise RuntimeError("Unable to initialize the Miscellaneous project.")
            connection.execute(
                "UPDATE tasks SET project_id = ? WHERE project_id IS NULL",
                (int(miscellaneous["id"]),),
            )
            connection.executescript(
                """
                CREATE TRIGGER IF NOT EXISTS tasks_require_project_insert
                BEFORE INSERT ON tasks
                WHEN NEW.project_id IS NULL
                BEGIN
                    SELECT RAISE(ABORT, 'Every action requires a project.');
                END;

                CREATE TRIGGER IF NOT EXISTS tasks_require_project_update
                BEFORE UPDATE OF project_id ON tasks
                WHEN NEW.project_id IS NULL
                BEGIN
                    SELECT RAISE(ABORT, 'Every action requires a project.');
                END;
                """
            )

    @staticmethod
    def _migrate_columns(connection: sqlite3.Connection) -> None:
        for table_name, columns in MIGRATION_COLUMNS.items():
            existing = {
                row["name"]
                for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            for column_name, definition in columns.items():
                if column_name not in existing:
                    connection.execute(
                        f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"
                    )

    def save_note(
        self,
        transcript: TranscriptBundle,
        decision: ProcessingDecision,
        *,
        audio_path: Optional[Path] = None,
    ) -> dict[str, Any]:
        self.initialize()
        now = _timestamp()
        with self.connect() as connection:
            connection.execute(
                """
                INSERT INTO notes (
                    source_id, source_filename, audio_path, note_type, stream_type,
                    status, raw_transcript, cleaned_transcript, structured_text,
                    summary, topic_label, issues_json, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, 'review', ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(source_id) DO UPDATE SET
                    source_filename = excluded.source_filename,
                    audio_path = excluded.audio_path,
                    note_type = excluded.note_type,
                    stream_type = excluded.stream_type,
                    raw_transcript = excluded.raw_transcript,
                    cleaned_transcript = excluded.cleaned_transcript,
                    structured_text = excluded.structured_text,
                    summary = excluded.summary,
                    topic_label = excluded.topic_label,
                    issues_json = excluded.issues_json,
                    updated_at = excluded.updated_at
                """,
                (
                    transcript.source_id,
                    transcript.source_filename,
                    str(audio_path) if audio_path else None,
                    decision.note_type.value,
                    decision.stream_type.value,
                    transcript.raw_text,
                    transcript.cleaned_text,
                    transcript.structured_text,
                    transcript.enrichment.summary,
                    topic_label(transcript.enrichment.topic_label,
                                transcript.enrichment.summary or transcript.cleaned_text),
                    json.dumps(decision.issues + transcript.enrichment.warnings),
                    now,
                    now,
                ),
            )
            note_row = connection.execute(
                "SELECT id FROM notes WHERE source_id = ?",
                (transcript.source_id,),
            ).fetchone()
            if note_row is None:
                raise RuntimeError("Unable to retrieve saved note.")
            note_id = int(note_row["id"])

            connection.execute("DELETE FROM lessons WHERE note_id = ?", (note_id,))
            connection.execute("DELETE FROM tasks WHERE note_id = ?", (note_id,))

            for position, lesson in enumerate(transcript.enrichment.lessons_learned):
                connection.execute(
                    "INSERT INTO lessons (note_id, text, position) VALUES (?, ?, ?)",
                    (note_id, lesson, position),
                )

            task_ids: list[int] = []
            for action in transcript.enrichment.actions:
                project_id = self._get_or_create_project(connection, action.project, now)
                cursor = connection.execute(
                    """
                    INSERT INTO tasks (
                        note_id, project_id, title, confidence, status, created_at, updated_at, category, owner, evidence
                    )
                    VALUES (?, ?, ?, ?, 'inbox', ?, ?, ?, ?, ?)
                    """,
                    (
                        note_id,
                        project_id,
                        action.title,
                        action.confidence,
                        now,
                        now,
                        action.category,
                        action.owner,
                        action.evidence,
                    ),
                )
                task_ids.append(int(cursor.lastrowid))

        export_result = None
        if self.obsidian_directory is not None:
            from obsidian_export import export_note
            export_result = export_note(self, note_id)
        return {
            "obsidian_export": export_result,
            "success": True,
            "database_path": str(self.database_path),
            "note_id": note_id,
            "task_ids": task_ids,
            "lesson_count": len(transcript.enrichment.lessons_learned),
        }

    @staticmethod
    def _get_or_create_project(
        connection: sqlite3.Connection,
        project_name: Optional[str],
        now: str,
    ) -> int:
        project_name = project_name.strip() if project_name else "Miscellaneous"
        connection.execute(
            "INSERT OR IGNORE INTO projects (name, created_at) VALUES (?, ?)",
            (project_name, now),
        )
        row = connection.execute(
            "SELECT id FROM projects WHERE name = ? COLLATE NOCASE",
            (project_name,),
        ).fetchone()
        if row is None:
            raise RuntimeError("Unable to resolve an action project.")
        return int(row["id"])

    def list_notes(self, *, limit: int = 100) -> list[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT
                    n.*,
                    COUNT(DISTINCT CASE WHEN t.status != 'dismissed' THEN t.id END) AS task_count,
                    COUNT(DISTINCT l.id) AS lesson_count
                FROM notes n
                LEFT JOIN tasks t ON t.note_id = n.id
                LEFT JOIN lessons l ON l.note_id = n.id
                GROUP BY n.id
                ORDER BY n.updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_note(self, note_id: int) -> Optional[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            note = connection.execute(
                "SELECT * FROM notes WHERE id = ?",
                (note_id,),
            ).fetchone()
            if note is None:
                return None
            lessons = connection.execute(
                """
                SELECT l.*, p.name AS project_name
                FROM lessons l
                LEFT JOIN projects p ON p.id = l.project_id
                WHERE l.note_id = ?
                ORDER BY l.position, l.id
                """,
                (note_id,),
            ).fetchall()
            tasks = connection.execute(
                """
                SELECT
                    t.*,
                    p.name AS project_name,
                    p.notion_page_id AS project_notion_page_id
                FROM tasks t
                LEFT JOIN projects p ON p.id = t.project_id
                WHERE t.note_id = ?
                ORDER BY t.id
                """,
                (note_id,),
            ).fetchall()

        result = dict(note)
        result["issues"] = json.loads(result.pop("issues_json"))
        result["lessons"] = [dict(row) for row in lessons]
        result["tasks"] = [dict(row) for row in tasks]
        return result

    def list_tasks(self, *, status: Optional[str] = None) -> list[dict[str, Any]]:
        self.initialize()
        query = """
            SELECT
                t.*,
                p.name AS project_name,
                n.source_id,
                n.source_filename,
                n.summary AS note_summary
            FROM tasks t
            JOIN notes n ON n.id = t.note_id
            LEFT JOIN projects p ON p.id = t.project_id
        """
        parameters: tuple[Any, ...] = ()
        if status:
            query += " WHERE t.status = ?"
            parameters = (status,)
        query += " ORDER BY t.created_at DESC, t.id DESC"
        with self.connect() as connection:
            rows = connection.execute(query, parameters).fetchall()
        return [dict(row) for row in rows]

    def list_projects(self) -> list[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT p.*, COUNT(t.id) AS task_count
                FROM projects p
                LEFT JOIN tasks t ON t.project_id = p.id
                GROUP BY p.id
                ORDER BY p.active DESC, p.name COLLATE NOCASE
                """
            ).fetchall()
        return [dict(row) for row in rows]

    def create_project(self, name: str) -> dict[str, Any]:
        name = name.strip()
        if not name:
            raise ValueError("Project name cannot be empty.")
        self.initialize()
        now = _timestamp()
        with self.connect() as connection:
            connection.execute(
                "INSERT OR IGNORE INTO projects (name, created_at) VALUES (?, ?)",
                (name, now),
            )
            row = connection.execute(
                "SELECT * FROM projects WHERE name = ? COLLATE NOCASE",
                (name,),
            ).fetchone()
        if row is None:
            raise RuntimeError("Unable to create project.")
        return dict(row)

    def get_stats(self) -> dict[str, int]:
        self.initialize()
        with self.connect() as connection:
            note_count = connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0]
            review_count = connection.execute(
                "SELECT COUNT(*) FROM notes WHERE status = 'review'"
            ).fetchone()[0]
            task_count = connection.execute(
                "SELECT COUNT(*) FROM tasks WHERE status NOT IN ('done', 'dismissed')"
            ).fetchone()[0]
            project_count = connection.execute(
                "SELECT COUNT(*) FROM projects WHERE active = 1"
            ).fetchone()[0]
        return {
            "notes": int(note_count),
            "review": int(review_count),
            "open_tasks": int(task_count),
            "projects": int(project_count),
        }

    def update_note_status(self, note_id: int, status: str) -> bool:
        if status not in {"review", "approved", "archived"}:
            raise ValueError("Invalid note status.")
        with self.connect() as connection:
            cursor = connection.execute(
                "UPDATE notes SET status = ?, updated_at = ? WHERE id = ?",
                (status, _timestamp(), note_id),
            )
        return cursor.rowcount > 0

    def update_note_content(
        self,
        note_id: int,
        *,
        summary: str,
        cleaned_transcript: str,
        lessons: list[dict[str, Any]],
        tasks: list[dict[str, Any]],
    ) -> bool:
        valid_task_statuses = {"inbox", "next", "done", "dismissed"}
        normalized_lessons: list[tuple[Optional[int], str]] = []
        for lesson in lessons:
            text = str(lesson.get("text", "")).strip()
            if not text:
                raise ValueError("Lesson text cannot be empty.")
            lesson_id = lesson.get("id")
            normalized_lessons.append(
                (int(lesson_id) if lesson_id is not None else None, text)
            )

        normalized_tasks: list[dict[str, Any]] = []
        for task in tasks:
            title = str(task.get("title", "")).strip()
            if not title:
                raise ValueError("Task title cannot be empty.")
            status = str(task.get("status", "inbox"))
            if status not in valid_task_statuses:
                raise ValueError("Invalid task status.")
            task_id = task.get("id")
            project_id = task.get("project_id")
            normalized_tasks.append(
                {
                    "id": int(task_id) if task_id is not None else None,
                    "title": title,
                    "status": status,
                    "project_id": int(project_id) if project_id is not None else None,
                }
            )

        now = _timestamp()
        with self.connect() as connection:
            note_exists = connection.execute(
                "SELECT 1 FROM notes WHERE id = ?", (note_id,)
            ).fetchone()
            if note_exists is None:
                return False

            miscellaneous = connection.execute(
                "SELECT id FROM projects WHERE name = 'Miscellaneous' COLLATE NOCASE"
            ).fetchone()
            if miscellaneous is None:
                raise RuntimeError("Miscellaneous project is unavailable.")
            miscellaneous_id = int(miscellaneous["id"])
            for task in normalized_tasks:
                if task["project_id"] is None:
                    task["project_id"] = miscellaneous_id

            existing_lesson_ids = {
                int(row["id"])
                for row in connection.execute(
                    "SELECT id FROM lessons WHERE note_id = ?", (note_id,)
                ).fetchall()
            }
            supplied_lesson_ids = {
                lesson_id for lesson_id, _text in normalized_lessons if lesson_id is not None
            }
            if not supplied_lesson_ids.issubset(existing_lesson_ids):
                raise ValueError("A lesson does not belong to this note.")

            existing_task_ids = {
                int(row["id"])
                for row in connection.execute(
                    "SELECT id FROM tasks WHERE note_id = ?", (note_id,)
                ).fetchall()
            }
            supplied_task_ids = {
                task["id"] for task in normalized_tasks if task["id"] is not None
            }
            if not supplied_task_ids.issubset(existing_task_ids):
                raise ValueError("A task does not belong to this note.")

            connection.execute(
                """
                UPDATE notes
                SET summary = ?, cleaned_transcript = ?, updated_at = ?
                WHERE id = ?
                """,
                (summary.strip(), cleaned_transcript.strip(), now, note_id),
            )

            removed_lesson_ids = existing_lesson_ids - supplied_lesson_ids
            if removed_lesson_ids:
                connection.executemany(
                    "DELETE FROM lessons WHERE id = ?",
                    ((lesson_id,) for lesson_id in removed_lesson_ids),
                )
            for position, (lesson_id, text) in enumerate(normalized_lessons):
                if lesson_id is None:
                    connection.execute(
                        "INSERT INTO lessons (note_id, text, position) VALUES (?, ?, ?)",
                        (note_id, text, position),
                    )
                else:
                    connection.execute(
                        "UPDATE lessons SET text = ?, position = ? WHERE id = ?",
                        (text, position, lesson_id),
                    )

            removed_task_ids = existing_task_ids - supplied_task_ids
            if removed_task_ids:
                connection.executemany(
                    "UPDATE tasks SET status = 'dismissed', updated_at = ? WHERE id = ?",
                    ((now, task_id) for task_id in removed_task_ids),
                )
            for task in normalized_tasks:
                if task["id"] is None:
                    connection.execute(
                        """
                        INSERT INTO tasks (
                            note_id, project_id, title, confidence, status,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, 1.0, ?, ?, ?)
                        """,
                        (
                            note_id,
                            task["project_id"],
                            task["title"],
                            task["status"],
                            now,
                            now,
                        ),
                    )
                else:
                    connection.execute(
                        """
                        UPDATE tasks
                        SET title = ?, status = ?, project_id = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (
                            task["title"],
                            task["status"],
                            task["project_id"],
                            now,
                            task["id"],
                        ),
                    )
        return True

    def update_note_notion_sync(
        self,
        note_id: int,
        *,
        status: str,
        page_id: Optional[str] = None,
        page_url: Optional[str] = None,
        error: Optional[str] = None,
    ) -> bool:
        if status not in {"not_synced", "syncing", "synced", "partial", "failed"}:
            raise ValueError("Invalid Notion sync status.")
        synced_at = _timestamp() if status in {"synced", "partial"} else None
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE notes
                SET notion_sync_status = ?,
                    notion_page_id = COALESCE(?, notion_page_id),
                    notion_page_url = COALESCE(?, notion_page_url),
                    notion_synced_at = ?,
                    notion_sync_error = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (status, page_id, page_url, synced_at, error, _timestamp(), note_id),
            )
        return cursor.rowcount > 0

    def update_task_notion_sync(
        self,
        task_id: int,
        *,
        status: str,
        page_id: Optional[str] = None,
        page_url: Optional[str] = None,
        error: Optional[str] = None,
    ) -> bool:
        if status not in {"not_synced", "syncing", "synced", "failed", "skipped"}:
            raise ValueError("Invalid Notion sync status.")
        synced_at = _timestamp() if status == "synced" else None
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET notion_sync_status = ?,
                    notion_page_id = COALESCE(?, notion_page_id),
                    notion_page_url = COALESCE(?, notion_page_url),
                    notion_synced_at = ?,
                    notion_sync_error = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (status, page_id, page_url, synced_at, error, _timestamp(), task_id),
            )
        return cursor.rowcount > 0

    def update_lesson_notion_sync(
        self,
        lesson_id: int,
        *,
        status: str,
        page_id: Optional[str] = None,
        page_url: Optional[str] = None,
        error: Optional[str] = None,
    ) -> bool:
        if status not in {"not_synced", "syncing", "synced", "failed", "skipped"}:
            raise ValueError("Invalid Notion sync status.")
        synced_at = _timestamp() if status == "synced" else None
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE lessons
                SET notion_sync_status = ?,
                    notion_page_id = COALESCE(?, notion_page_id),
                    notion_page_url = COALESCE(?, notion_page_url),
                    notion_synced_at = ?,
                    notion_sync_error = ?
                WHERE id = ?
                """,
                (status, page_id, page_url, synced_at, error, lesson_id),
            )
        return cursor.rowcount > 0

    def update_project_notion_sync(
        self,
        project_id: int,
        *,
        status: str,
        page_id: Optional[str] = None,
        page_url: Optional[str] = None,
        error: Optional[str] = None,
    ) -> bool:
        if status not in {"not_synced", "syncing", "synced", "failed"}:
            raise ValueError("Invalid Notion sync status.")
        synced_at = _timestamp() if status == "synced" else None
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE projects
                SET notion_sync_status = ?,
                    notion_page_id = COALESCE(?, notion_page_id),
                    notion_page_url = COALESCE(?, notion_page_url),
                    notion_synced_at = ?,
                    notion_sync_error = ?
                WHERE id = ?
                """,
                (status, page_id, page_url, synced_at, error, project_id),
            )
        return cursor.rowcount > 0

    def update_task(
        self,
        task_id: int,
        *,
        title: Optional[str] = None,
        status: Optional[str] = None,
        project_id: Optional[int] = None,
        clear_project: bool = False,
    ) -> bool:
        if status is not None and status not in {"inbox", "next", "done", "dismissed"}:
            raise ValueError("Invalid task status.")

        updates: list[str] = []
        parameters: list[Any] = []
        if title is not None:
            if not title.strip():
                raise ValueError("Task title cannot be empty.")
            updates.append("title = ?")
            parameters.append(title.strip())
        if status is not None:
            updates.append("status = ?")
            parameters.append(status)
        if clear_project:
            with self.connect() as connection:
                miscellaneous = connection.execute(
                    "SELECT id FROM projects WHERE name = 'Miscellaneous' COLLATE NOCASE"
                ).fetchone()
            if miscellaneous is None:
                raise RuntimeError("Miscellaneous project is unavailable.")
            updates.append("project_id = ?")
            parameters.append(int(miscellaneous["id"]))
        elif project_id is not None:
            updates.append("project_id = ?")
            parameters.append(project_id)
        if not updates:
            return False

        updates.append("updated_at = ?")
        parameters.append(_timestamp())
        parameters.append(task_id)
        with self.connect() as connection:
            cursor = connection.execute(
                f"UPDATE tasks SET {', '.join(updates)} WHERE id = ?",
                parameters,
            )
        return cursor.rowcount > 0
