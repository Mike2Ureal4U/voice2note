from __future__ import annotations

import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config import DATABASE_PATH, STATE_DIR, ensure_directories, load_env_file
from integrations import _request_json
from notion_settings import notion_id
from notion_sync import sync_note_to_notion
from storage import Voice2NoteStorage


MEETINGS_NOTES_DATA_SOURCE_ID = notion_id("MEETINGS_NOTES_DATA_SOURCE_ID")
MEETINGS_NOTES_DATABASE_ID = notion_id("MEETINGS_NOTES_DATABASE_ID")
MEETINGS_NOTES_PARENT_PAGE_ID = notion_id("MEETINGS_NOTES_PARENT_PAGE_ID")


def _text(value: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": {"content": value}}]


def _select(*names: str) -> dict[str, Any]:
    return {"select": {"options": [{"name": name} for name in names]}}


def _query_all(data_source_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    cursor = None
    while True:
        payload: dict[str, Any] = {"page_size": 100}
        if cursor:
            payload["start_cursor"] = cursor
        response = _request_json(
            "POST", f"/data_sources/{data_source_id}/query", payload, legacy=False
        )
        rows.extend(response.get("results", []))
        if not response.get("has_more"):
            return rows
        cursor = response.get("next_cursor")


def snapshot_current_state() -> tuple[Path, Path]:
    ensure_directories()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    database_backup = STATE_DIR / f"voice2note_before_notion_workflow_{stamp}.db"
    snapshot_path = STATE_DIR / f"notion_before_workflow_{stamp}.json"
    shutil.copy2(DATABASE_PATH, database_backup)
    data_source = _request_json(
        "GET", f"/data_sources/{MEETINGS_NOTES_DATA_SOURCE_ID}", legacy=False
    )
    database = _request_json(
        "GET", f"/databases/{MEETINGS_NOTES_DATABASE_ID}", legacy=False
    )
    snapshot = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "database": database,
        "data_source": data_source,
        "pages": _query_all(MEETINGS_NOTES_DATA_SOURCE_ID),
    }
    snapshot_path.write_text(json.dumps(snapshot, indent=2), encoding="utf-8")
    return database_backup, snapshot_path


def _search_data_source(title: str) -> dict[str, Any] | None:
    response = _request_json(
        "POST",
        "/search",
        {
            "query": title,
            "page_size": 100,
            "filter": {"property": "object", "value": "data_source"},
        },
        legacy=False,
    )
    for item in response.get("results", []):
        item_title = "".join(part.get("plain_text", "") for part in item.get("title", []))
        if item_title.casefold() == title.casefold():
            return item
    return None


def _create_database(title: str, properties: dict[str, Any]) -> tuple[str, str]:
    existing = _search_data_source(title)
    if existing:
        data_source_id = existing["id"]
        database_id = existing.get("parent", {}).get("database_id")
        if not database_id:
            data_source = _request_json(
                "GET", f"/data_sources/{data_source_id}", legacy=False
            )
            database_id = data_source["parent"]["database_id"]
        return database_id, data_source_id

    created = _request_json(
        "POST",
        "/databases",
        {
            "parent": {
                "type": "page_id",
                "page_id": MEETINGS_NOTES_PARENT_PAGE_ID,
            },
            "title": _text(title),
            "initial_data_source": {"properties": properties},
        },
        legacy=False,
    )
    database_id = created["id"]
    data_sources = created.get("data_sources", [])
    if data_sources:
        return database_id, data_sources[0]["id"]
    found = _search_data_source(title)
    if not found:
        raise RuntimeError(f"Created {title!r}, but its data source could not be found.")
    return database_id, found["id"]


def _ensure_relation(
    source_data_source_id: str,
    property_name: str,
    target_data_source_id: str,
    reciprocal_name: str,
) -> None:
    source = _request_json(
        "GET", f"/data_sources/{source_data_source_id}", legacy=False
    )
    existing = source.get("properties", {}).get(property_name)
    if existing and existing.get("type") == "relation":
        return
    _request_json(
        "PATCH",
        f"/data_sources/{source_data_source_id}",
        {
            "properties": {
                property_name: {
                    "relation": {
                        "data_source_id": target_data_source_id,
                        "type": "dual_property",
                        "dual_property": {"synced_property_name": reciprocal_name},
                    }
                }
            }
        },
        legacy=False,
    )


def apply_schema() -> dict[str, str]:
    _request_json(
        "PATCH",
        f"/databases/{MEETINGS_NOTES_DATABASE_ID}",
        {"title": _text("Meetings and Notes")},
        legacy=False,
    )
    current_main = _request_json(
        "GET",
        f"/data_sources/{MEETINGS_NOTES_DATA_SOURCE_ID}",
        legacy=False,
    )
    current_properties = current_main.get("properties", {})
    property_updates = {
        "Local Note ID": {"rich_text": {}},
        "Source ID": {"rich_text": {}},
        "Record Type": _select("Meeting", "Note"),
        "Source Format": _select(
            "Audio", "Document", "Email", "Web", "Text", "Other"
        ),
    }
    for old_name, new_name in {
        "Note": "Meeting or Note",
        "Title ": "Source Filename",
        "Actions": "Action Summary",
        "Lessons learned": "Lesson Summary",
    }.items():
        if old_name in current_properties and new_name not in current_properties:
            property_updates[old_name] = {"name": new_name}

    _request_json(
        "PATCH",
        f"/data_sources/{MEETINGS_NOTES_DATA_SOURCE_ID}",
        {
            "title": _text("Meetings and Notes"),
            "properties": property_updates,
        },
        legacy=False,
    )

    projects_database_id, projects_data_source_id = _create_database(
        "Projects",
        {
            "Project": {"title": {}},
            "Local Project ID": {"rich_text": {}},
            "Status": _select("Active", "Inactive"),
            "Description": {"rich_text": {}},
        },
    )
    actions_database_id, actions_data_source_id = _create_database(
        "Actions",
        {
            "Action": {"title": {}},
            "Local Task ID": {"rich_text": {}},
            "Status": _select("Inbox", "Next", "Done", "Dismissed"),
            "Priority": _select("Low", "Medium", "High", "Critical"),
            "Owner": {"people": {}},
            "Due Date": {"date": {}},
            "Context": {"rich_text": {}},
            "Source": {"rich_text": {}},
            "Confidence": {"number": {"format": "number"}},
            "Recorded": {"date": {}},
        },
    )
    lessons_database_id, lessons_data_source_id = _create_database(
        "Lessons",
        {
            "Lesson": {"title": {}},
            "Local Lesson ID": {"rich_text": {}},
            "Status": _select("Proposed", "Reviewed", "Archived"),
            "Type": _select(
                "Lesson", "Finding", "Principle", "Technique", "Warning", "Decision"
            ),
            "Topics": {"multi_select": {"options": []}},
            "Evidence": {"rich_text": {}},
            "Confidence": {"number": {"format": "number"}},
            "Recorded": {"date": {}},
        },
    )

    _ensure_relation(
        actions_data_source_id,
        "Meeting or Note",
        MEETINGS_NOTES_DATA_SOURCE_ID,
        "Actions",
    )
    _ensure_relation(
        actions_data_source_id,
        "Project",
        projects_data_source_id,
        "Actions",
    )
    _ensure_relation(
        lessons_data_source_id,
        "Meeting or Note",
        MEETINGS_NOTES_DATA_SOURCE_ID,
        "Lessons",
    )
    _ensure_relation(
        lessons_data_source_id,
        "Project",
        projects_data_source_id,
        "Lessons",
    )

    return {
        "NOTION_MEETINGS_NOTES_DATA_SOURCE_ID": MEETINGS_NOTES_DATA_SOURCE_ID,
        "NOTION_PROJECTS_DATABASE_ID": projects_database_id,
        "NOTION_PROJECTS_DATA_SOURCE_ID": projects_data_source_id,
        "NOTION_TASKS_DATABASE_ID": actions_database_id,
        "NOTION_TASKS_DATA_SOURCE_ID": actions_data_source_id,
        "NOTION_LESSONS_DATABASE_ID": lessons_database_id,
        "NOTION_LESSONS_DATA_SOURCE_ID": lessons_data_source_id,
    }


def sync_approved(ids: dict[str, str]) -> dict[str, Any]:
    os.environ.update(ids)
    storage = Voice2NoteStorage()
    storage.initialize()
    notes = [note for note in storage.list_notes(limit=500) if note["status"] == "approved"]
    summary: dict[str, Any] = {"total": len(notes), "synced": 0, "partial": 0, "failed": 0, "errors": []}
    for index, note in enumerate(notes, start=1):
        try:
            result = sync_note_to_notion(int(note["id"]), storage=storage)
            if result.get("partial"):
                summary["partial"] += 1
            else:
                summary["synced"] += 1
        except Exception as exc:
            summary["failed"] += 1
            summary["errors"].append({"note_id": note["id"], "error": str(exc)})
        print(f"[{index}/{len(notes)}] note {note['id']} processed", flush=True)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create and populate the Meetings and Notes Notion workflow."
    )
    parser.add_argument(
        "--sync-approved",
        action="store_true",
        help="After the schema migration, synchronize every approved local note.",
    )
    args = parser.parse_args()

    load_env_file()
    if not all((MEETINGS_NOTES_DATA_SOURCE_ID, MEETINGS_NOTES_DATABASE_ID,
                MEETINGS_NOTES_PARENT_PAGE_ID)):
        parser.error("Configure the meeting IDs in notion.local.json before migration.")
    database_backup, snapshot_path = snapshot_current_state()
    ids = apply_schema()
    result: dict[str, Any] = {
        "database_backup": str(database_backup),
        "notion_snapshot": str(snapshot_path),
        "ids": ids,
    }
    if args.sync_approved:
        result["sync"] = sync_approved(ids)
    print(json.dumps(result, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
