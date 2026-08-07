from __future__ import annotations

import os
from typing import Any, Optional

from integrations import NOTION_RICH_TEXT_LIMIT, _normalize_notion_id, _request_json
from storage import Voice2NoteStorage


DEFAULT_VOICE_NOTES_DATA_SOURCE_ID = "f317fe9e-5f71-4dcb-bc90-72f47cf11b55"
NOTE_REQUIRED_PROPERTIES = {
    "Note": "title",
    "Transcript": "rich_text",
    "Summary": "rich_text",
    "Actions": "rich_text",
    "Lessons learned": "rich_text",
    "Recorded": "date",
    "Source": "select",
    "Status": "status",
}
TASK_REQUIRED_PROPERTIES = {
    "Action": "title",
    "Status": "status",
    "Source": "rich_text",
    "Confidence": "number",
    "Recorded": "date",
    "Voice Note": "relation",
    "Project Name": "rich_text",
}

TASK_STATUS_NAMES = {
    "inbox": "Inbox",
    "next": "Next",
    "done": "Done",
    "dismissed": "Dismissed",
}


class NotionSyncError(RuntimeError):
    pass


def _data_source_id(env_name: str, default: str = "") -> str:
    raw_id = os.getenv(env_name, "").strip() or default
    return _normalize_notion_id(raw_id)


def _rich_text(content: str) -> list[dict[str, Any]]:
    content = content.strip()
    if not content:
        return []
    chunks = [
        content[index : index + NOTION_RICH_TEXT_LIMIT]
        for index in range(0, len(content), NOTION_RICH_TEXT_LIMIT)
    ][:100]
    return [
        {
            "type": "text",
            "text": {"content": chunk},
        }
        for chunk in chunks
    ]


def _title(content: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "text",
            "text": {"content": content.strip()[:200] or "Voice2Note Entry"},
        }
    ]


def _validate_schema(
    data_source_id: str,
    required_properties: dict[str, str],
) -> dict[str, Any]:
    data_source = _request_json(
        "GET",
        f"/data_sources/{data_source_id}",
        legacy=False,
    )
    properties = data_source.get("properties", {})
    problems = []
    for name, expected_type in required_properties.items():
        actual_type = properties.get(name, {}).get("type")
        if actual_type != expected_type:
            problems.append(f"{name!r}: expected {expected_type}, found {actual_type or 'missing'}")
    if problems:
        raise NotionSyncError("Notion schema mismatch: " + "; ".join(problems))
    return data_source


def _note_title(note: dict[str, Any]) -> str:
    return f"{note['note_type'].title()} Note - {note['source_id']}"


def _actions_text(tasks: list[dict[str, Any]]) -> str:
    lines = []
    for task in tasks:
        if task.get("status") == "dismissed":
            continue
        project = f" ({task['project_name']})" if task.get("project_name") else ""
        lines.append(f"[ ]{project} {task['title']}")
    return "\n".join(lines)


def _lessons_text(lessons: list[dict[str, Any]]) -> str:
    return "\n".join(f"- {lesson['text']}" for lesson in lessons)


def _note_status(note: dict[str, Any]) -> str:
    if note["status"] == "archived":
        return "Archived"
    return os.getenv("NOTION_STATUS_NAME", "").strip() or "New"


def _build_note_properties(note: dict[str, Any]) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "Note": {"title": _title(_note_title(note))},
        "Title ": {"rich_text": _rich_text(note["source_filename"])},
        "Transcript": {"rich_text": _rich_text(note["cleaned_transcript"])},
        "Summary": {"rich_text": _rich_text(note["summary"])},
        "Actions": {"rich_text": _rich_text(_actions_text(note["tasks"]))},
        "Lessons learned": {"rich_text": _rich_text(_lessons_text(note["lessons"]))},
        "Recorded": {"date": {"start": note["created_at"]}},
        "Source": {
            "select": {
                "name": os.getenv("NOTION_SOURCE_NAME", "").strip() or "Home computer"
            }
        },
        "Status": {"status": {"name": _note_status(note)}},
        "Allocation": {
            "status": {
                "name": "Allocated" if note["tasks"] else "Unallocated"
            }
        },
    }

    tag_name = "Work" if note["stream_type"] == "work" else "Private"
    properties["Tags"] = {"multi_select": [{"name": tag_name}]}
    return properties


def _query_note_pages(
    data_source_id: str,
    title_filter: dict[str, str],
) -> list[dict[str, Any]]:
    result = _request_json(
        "POST",
        f"/data_sources/{data_source_id}/query",
        {
            "filter": {
                "property": "Note",
                "title": title_filter,
            },
            "page_size": 2,
        },
        legacy=False,
    )
    return result.get("results", [])


def _find_note_page(
    data_source_id: str,
    title: str,
    source_id: str,
) -> Optional[dict[str, Any]]:
    exact_matches = _query_note_pages(data_source_id, {"equals": title})
    if exact_matches:
        return exact_matches[0]

    source_suffix = source_id.rsplit("_", 1)[-1]
    suffix_matches = _query_note_pages(data_source_id, {"contains": f"_{source_suffix}"})
    return suffix_matches[0] if len(suffix_matches) == 1 else None


def _upsert_note_page(
    note: dict[str, Any],
    data_source_id: str,
) -> dict[str, Any]:
    properties = _build_note_properties(note)
    page_id = note.get("notion_page_id")
    page_url = note.get("notion_page_url")

    if not page_id:
        existing = _find_note_page(
            data_source_id,
            _note_title(note),
            note["source_id"],
        )
        if existing:
            page_id = existing["id"]
            page_url = existing.get("url")

    if page_id:
        page = _request_json(
            "PATCH",
            f"/pages/{page_id}",
            {"properties": properties},
            legacy=False,
        )
        operation = "updated"
    else:
        page = _request_json(
            "POST",
            "/pages",
            {
                "parent": {"data_source_id": data_source_id},
                "properties": properties,
            },
            legacy=False,
        )
        operation = "created"

    return {
        "operation": operation,
        "page_id": page["id"],
        "page_url": page.get("url") or page_url,
    }


def _build_task_properties(
    task: dict[str, Any],
    note: dict[str, Any],
    note_page_id: str,
) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "Action": {"title": _title(task["title"])},
        "Status": {
            "status": {"name": TASK_STATUS_NAMES.get(task["status"], "Inbox")}
        },
        "Source": {"rich_text": _rich_text(note["source_filename"])},
        "Confidence": {"number": float(task["confidence"])},
        "Recorded": {"date": {"start": note["created_at"]}},
        "Voice Note": {
            "relation": [{"id": note_page_id}],
        },
        "Project Name": {"rich_text": _rich_text(task.get("project_name") or "")},
    }
    return properties


def _upsert_task_page(
    task: dict[str, Any],
    note: dict[str, Any],
    note_page_id: str,
    tasks_data_source_id: str,
) -> dict[str, Any]:
    properties = _build_task_properties(task, note, note_page_id)
    page_id = task.get("notion_page_id")
    if page_id:
        page = _request_json(
            "PATCH",
            f"/pages/{page_id}",
            {"properties": properties},
            legacy=False,
        )
        operation = "updated"
    else:
        page = _request_json(
            "POST",
            "/pages",
            {
                "parent": {"data_source_id": tasks_data_source_id},
                "properties": properties,
            },
            legacy=False,
        )
        operation = "created"
    return {
        "operation": operation,
        "page_id": page["id"],
        "page_url": page.get("url"),
    }


def _sync_tasks(
    note: dict[str, Any],
    note_page_id: str,
    storage: Voice2NoteStorage,
) -> dict[str, Any]:
    tasks_data_source_id = _data_source_id("NOTION_TASKS_DATA_SOURCE_ID")
    if not tasks_data_source_id:
        return {
            "configured": False,
            "synced": 0,
            "skipped": len(note["tasks"]),
            "message": "Tasks data source is not configured or shared with the integration.",
        }

    try:
        _validate_schema(tasks_data_source_id, TASK_REQUIRED_PROPERTIES)
    except Exception as exc:
        return {
            "configured": False,
            "synced": 0,
            "skipped": len(note["tasks"]),
            "message": f"Tasks data source is unavailable: {exc}",
        }
    synced = 0
    failed = 0
    for task in note["tasks"]:
        storage.update_task_notion_sync(task["id"], status="syncing")
        try:
            result = _upsert_task_page(
                task,
                note,
                note_page_id,
                tasks_data_source_id,
            )
            storage.update_task_notion_sync(
                task["id"],
                status="synced",
                page_id=result["page_id"],
                page_url=result["page_url"],
            )
            synced += 1
        except Exception as exc:
            storage.update_task_notion_sync(
                task["id"],
                status="failed",
                error=str(exc),
            )
            failed += 1

    return {
        "configured": True,
        "synced": synced,
        "failed": failed,
    }


def sync_note_to_notion(
    note_id: int,
    *,
    storage: Optional[Voice2NoteStorage] = None,
) -> dict[str, Any]:
    storage = storage or Voice2NoteStorage()
    note = storage.get_note(note_id)
    if note is None:
        raise NotionSyncError("Local note not found.")
    if note["status"] != "approved":
        raise NotionSyncError("Approve the note before syncing it to Notion.")

    data_source_id = _data_source_id(
        "NOTION_VOICE_NOTES_DATA_SOURCE_ID",
        DEFAULT_VOICE_NOTES_DATA_SOURCE_ID,
    )
    storage.update_note_notion_sync(note_id, status="syncing")
    try:
        _validate_schema(data_source_id, NOTE_REQUIRED_PROPERTIES)
        note_result = _upsert_note_page(note, data_source_id)
        storage.update_note_notion_sync(
            note_id,
            status="synced",
            page_id=note_result["page_id"],
            page_url=note_result["page_url"],
        )
        task_result = _sync_tasks(
            storage.get_note(note_id) or note,
            note_result["page_id"],
            storage,
        )
        return {
            "success": True,
            "note": note_result,
            "tasks": task_result,
        }
    except Exception as exc:
        storage.update_note_notion_sync(
            note_id,
            status="failed",
            error=str(exc),
        )
        if isinstance(exc, NotionSyncError):
            raise
        raise NotionSyncError(str(exc)) from exc
