from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from config import DATABASE_PATH


INTAKE_SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS intake_packages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    source_channel TEXT NOT NULL DEFAULT 'web',
    status TEXT NOT NULL DEFAULT 'processing',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS intake_sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    package_id INTEGER NOT NULL REFERENCES intake_packages(id) ON DELETE CASCADE,
    source_kind TEXT NOT NULL,
    original_name TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    stored_path TEXT,
    source_url TEXT,
    external_id TEXT,
    mime_type TEXT NOT NULL DEFAULT '',
    checksum TEXT,
    byte_size INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'queued',
    extracted_text TEXT NOT NULL DEFAULT '',
    error TEXT,
    note_id INTEGER,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS intake_package_tags (
    package_id INTEGER NOT NULL REFERENCES intake_packages(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (package_id, tag_id)
);

CREATE INDEX IF NOT EXISTS idx_intake_packages_updated ON intake_packages(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_intake_packages_category ON intake_packages(category COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_intake_sources_package ON intake_sources(package_id);
CREATE INDEX IF NOT EXISTS idx_intake_sources_checksum ON intake_sources(checksum);
CREATE INDEX IF NOT EXISTS idx_intake_sources_status ON intake_sources(status);
CREATE INDEX IF NOT EXISTS idx_tags_name ON tags(name COLLATE NOCASE);
"""


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_tags(tags: list[str] | str) -> list[str]:
    values = tags.split(",") if isinstance(tags, str) else tags
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        tag = " ".join(str(value).strip().split())
        key = tag.casefold()
        if tag and key not in seen:
            result.append(tag)
            seen.add(key)
    return result[:50]


class IntakeStorage:
    def __init__(self, database_path: Path = DATABASE_PATH):
        self.database_path = Path(database_path)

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
            connection.executescript(INTAKE_SCHEMA)
            existing_source_columns = {
                row["name"]
                for row in connection.execute("PRAGMA table_info(intake_sources)").fetchall()
            }
            if "external_id" not in existing_source_columns:
                connection.execute("ALTER TABLE intake_sources ADD COLUMN external_id TEXT")
            connection.execute(
                """
                CREATE UNIQUE INDEX IF NOT EXISTS idx_intake_sources_external
                ON intake_sources(source_kind, external_id) WHERE external_id IS NOT NULL
                """
            )
            try:
                connection.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS intake_search USING fts5(
                        source_id UNINDEXED, package_id UNINDEXED, title,
                        display_name, category, tags, content
                    )
                    """
                )
            except sqlite3.OperationalError:
                # LIKE-based search remains available on SQLite builds without FTS5.
                pass

    def create_package(
        self,
        *,
        title: str,
        category: str = "",
        description: str = "",
        tags: list[str] | str = (),
        source_channel: str = "web",
    ) -> int:
        self.initialize()
        clean_title = title.strip() or "Untitled intake"
        now = _timestamp()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO intake_packages (
                    title, category, description, source_channel, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'processing', ?, ?)
                """,
                (clean_title, category.strip(), description.strip(), source_channel, now, now),
            )
            package_id = int(cursor.lastrowid)
            self._replace_tags(connection, package_id, normalize_tags(tags), now)
        return package_id

    @staticmethod
    def _replace_tags(
        connection: sqlite3.Connection, package_id: int, tags: list[str], now: str
    ) -> None:
        connection.execute("DELETE FROM intake_package_tags WHERE package_id = ?", (package_id,))
        for tag in tags:
            connection.execute(
                "INSERT OR IGNORE INTO tags (name, created_at) VALUES (?, ?)", (tag, now)
            )
            row = connection.execute(
                "SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (tag,)
            ).fetchone()
            connection.execute(
                "INSERT OR IGNORE INTO intake_package_tags (package_id, tag_id) VALUES (?, ?)",
                (package_id, int(row["id"])),
            )

    def add_source(
        self,
        package_id: int,
        *,
        source_kind: str,
        original_name: str = "",
        display_name: str = "",
        stored_path: Optional[Path] = None,
        source_url: Optional[str] = None,
        external_id: Optional[str] = None,
        mime_type: str = "",
        checksum: Optional[str] = None,
        byte_size: int = 0,
        metadata: Optional[dict[str, Any]] = None,
    ) -> int:
        self.initialize()
        now = _timestamp()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO intake_sources (
                    package_id, source_kind, original_name, display_name, stored_path,
                    source_url, external_id, mime_type, checksum, byte_size, status, metadata_json,
                    created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?)
                """,
                (
                    package_id,
                    source_kind,
                    original_name,
                    display_name.strip() or original_name or source_url or "Source",
                    str(stored_path) if stored_path else None,
                    source_url,
                    external_id,
                    mime_type,
                    checksum,
                    byte_size,
                    json.dumps(metadata or {}),
                    now,
                    now,
                ),
            )
            connection.execute(
                "UPDATE intake_packages SET updated_at = ? WHERE id = ?", (now, package_id)
            )
            return int(cursor.lastrowid)

    def find_source_by_external_id(
        self, source_kind: str, external_id: str
    ) -> Optional[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM intake_sources WHERE source_kind = ? AND external_id = ?",
                (source_kind, external_id),
            ).fetchone()
        return dict(row) if row else None

    def update_source(
        self,
        source_id: int,
        *,
        status: str,
        extracted_text: str = "",
        error: Optional[str] = None,
        note_id: Optional[int] = None,
    ) -> None:
        now = _timestamp()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT package_id FROM intake_sources WHERE id = ?", (source_id,)
            ).fetchone()
            if row is None:
                raise ValueError("Intake source not found.")
            connection.execute(
                """
                UPDATE intake_sources
                SET status = ?, extracted_text = ?, error = ?, note_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, extracted_text, error, note_id, now, source_id),
            )
            package_id = int(row["package_id"])
            statuses = [
                item[0]
                for item in connection.execute(
                    "SELECT status FROM intake_sources WHERE package_id = ?", (package_id,)
                ).fetchall()
            ]
            package_status = (
                "failed" if statuses and all(item == "failed" for item in statuses)
                else "needs_review" if any(item in {"failed", "needs_review"} for item in statuses)
                else "complete" if statuses and all(item == "complete" for item in statuses)
                else "processing"
            )
            connection.execute(
                "UPDATE intake_packages SET status = ?, updated_at = ? WHERE id = ?",
                (package_status, now, package_id),
            )
            self._reindex_source(connection, source_id)

    def replace_source_artifact(
        self,
        source_id: int,
        *,
        stored_path: Path,
        original_name: str,
        display_name: str,
        mime_type: str,
        checksum: str,
        byte_size: int,
        source_url: Optional[str] = None,
    ) -> None:
        """Point an intake source at a derived file while retaining its source row."""
        now = _timestamp()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE intake_sources
                SET stored_path = ?, original_name = ?, display_name = ?, mime_type = ?,
                    checksum = ?, byte_size = ?, source_url = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    str(stored_path),
                    original_name,
                    display_name,
                    mime_type,
                    checksum,
                    byte_size,
                    source_url,
                    now,
                    source_id,
                ),
            )
            if not cursor.rowcount:
                raise ValueError("Intake source not found.")

    @staticmethod
    def _reindex_source(connection: sqlite3.Connection, source_id: int) -> None:
        try:
            connection.execute("DELETE FROM intake_search WHERE source_id = ?", (source_id,))
            connection.execute(
                """
                INSERT INTO intake_search (
                    source_id, package_id, title, display_name, category, tags, content
                )
                SELECT s.id, p.id, p.title, s.display_name, p.category,
                       COALESCE(GROUP_CONCAT(t.name, ' '), ''), s.extracted_text
                FROM intake_sources s
                JOIN intake_packages p ON p.id = s.package_id
                LEFT JOIN intake_package_tags pt ON pt.package_id = p.id
                LEFT JOIN tags t ON t.id = pt.tag_id
                WHERE s.id = ?
                GROUP BY s.id
                """,
                (source_id,),
            )
        except sqlite3.OperationalError:
            pass

    def get_source(self, source_id: int) -> Optional[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            row = connection.execute(
                "SELECT * FROM intake_sources WHERE id = ?", (source_id,)
            ).fetchone()
        return dict(row) if row else None

    def list_packages(self, *, query: str = "", limit: int = 100) -> list[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            package_ids: Optional[list[int]] = None
            if query.strip():
                try:
                    package_ids = [
                        int(row[0])
                        for row in connection.execute(
                            "SELECT DISTINCT package_id FROM intake_search WHERE intake_search MATCH ?",
                            (query.strip(),),
                        ).fetchall()
                    ]
                except sqlite3.OperationalError:
                    package_ids = None

            sql = """
                SELECT p.*,
                       COUNT(DISTINCT s.id) AS source_count,
                       COALESCE(GROUP_CONCAT(DISTINCT t.name), '') AS tags_csv
                FROM intake_packages p
                LEFT JOIN intake_sources s ON s.package_id = p.id
                LEFT JOIN intake_package_tags pt ON pt.package_id = p.id
                LEFT JOIN tags t ON t.id = pt.tag_id
            """
            parameters: list[Any] = []
            if query.strip():
                if package_ids is not None:
                    if not package_ids:
                        return []
                    placeholders = ",".join("?" for _ in package_ids)
                    sql += f" WHERE p.id IN ({placeholders})"
                    parameters.extend(package_ids)
                else:
                    pattern = f"%{query.strip()}%"
                    sql += """
                        WHERE p.title LIKE ? OR p.category LIKE ? OR p.description LIKE ?
                           OR s.display_name LIKE ? OR s.extracted_text LIKE ? OR t.name LIKE ?
                    """
                    parameters.extend([pattern] * 6)
            sql += " GROUP BY p.id ORDER BY p.updated_at DESC LIMIT ?"
            parameters.append(min(max(limit, 1), 500))
            rows = connection.execute(sql, parameters).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["tags"] = [tag for tag in item.pop("tags_csv").split(",") if tag]
            result.append(item)
        return result

    def get_package(self, package_id: int) -> Optional[dict[str, Any]]:
        self.initialize()
        with self.connect() as connection:
            package = connection.execute(
                "SELECT * FROM intake_packages WHERE id = ?", (package_id,)
            ).fetchone()
            if package is None:
                return None
            tags = connection.execute(
                """
                SELECT t.name FROM tags t
                JOIN intake_package_tags pt ON pt.tag_id = t.id
                WHERE pt.package_id = ? ORDER BY t.name COLLATE NOCASE
                """,
                (package_id,),
            ).fetchall()
            sources = connection.execute(
                "SELECT * FROM intake_sources WHERE package_id = ? ORDER BY id", (package_id,)
            ).fetchall()
        result = dict(package)
        result["tags"] = [row["name"] for row in tags]
        result["sources"] = [dict(row) for row in sources]
        for source in result["sources"]:
            source["metadata"] = json.loads(source.pop("metadata_json"))
        return result

    def update_package(
        self, package_id: int, *, title: str, category: str, description: str, tags: list[str] | str
    ) -> bool:
        now = _timestamp()
        with self.connect() as connection:
            cursor = connection.execute(
                """
                UPDATE intake_packages SET title = ?, category = ?, description = ?, updated_at = ?
                WHERE id = ?
                """,
                (title.strip() or "Untitled intake", category.strip(), description.strip(), now, package_id),
            )
            if cursor.rowcount:
                self._replace_tags(connection, package_id, normalize_tags(tags), now)
                source_ids = connection.execute(
                    "SELECT id FROM intake_sources WHERE package_id = ?", (package_id,)
                ).fetchall()
                for row in source_ids:
                    self._reindex_source(connection, int(row["id"]))
        return cursor.rowcount > 0

    def rename_source(self, source_id: int, display_name: str) -> bool:
        name = " ".join(display_name.strip().split())
        if not name:
            raise ValueError("Display name cannot be empty.")
        with self.connect() as connection:
            cursor = connection.execute(
                "UPDATE intake_sources SET display_name = ?, updated_at = ? WHERE id = ?",
                (name, _timestamp(), source_id),
            )
            if cursor.rowcount:
                self._reindex_source(connection, source_id)
        return cursor.rowcount > 0
