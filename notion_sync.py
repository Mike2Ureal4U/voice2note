from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from integrations import NOTION_RICH_TEXT_LIMIT, _normalize_notion_id, _request_json
from storage import Voice2NoteStorage


DEFAULT_MEETINGS_NOTES_DATA_SOURCE_ID = "f317fe9e-5f71-4dcb-bc90-72f47cf11b55"

NOTE_REQUIRED_PROPERTIES = {
    "Meeting or Note": "title",
    "Local Note ID": "rich_text",
    "Source ID": "rich_text",
    "Record Type": "select",
    "Source Format": "select",
    "Source Filename": "rich_text",
    "Transcript": "rich_text",
    "Summary": "rich_text",
    "Action Summary": "rich_text",
    "Lesson Summary": "rich_text",
    "Recorded": "date",
    "Source": "select",
    "Status": "status",
}

TASK_REQUIRED_PROPERTIES = {
    "Action": "title",
    "Local Task ID": "rich_text",
    "Status": "select",
    "Source": "rich_text",
    "Confidence": "number",
    "Recorded": "date",
    "Meeting or Note": "relation",
    "Project": "relation",
}

LESSON_REQUIRED_PROPERTIES = {
    "Lesson": "title",
    "Local Lesson ID": "rich_text",
    "Status": "select",
    "Type": "select",
    "Confidence": "number",
    "Recorded": "date",
    "Meeting or Note": "relation",
    "Project": "relation",
}

PROJECT_REQUIRED_PROPERTIES = {
    "Project": "title",
    "Local Project ID": "rich_text",
    "Status": "select",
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
    content = str(content or "").strip()
    if not content:
        return []
    chunks: list[str] = []
    current: list[str] = []
    current_units = 0
    for character in content:
        units = len(character.encode("utf-16-le")) // 2
        if current and current_units + units > NOTION_RICH_TEXT_LIMIT:
            chunks.append("".join(current))
            if len(chunks) == 100:
                break
            current = []
            current_units = 0
        current.append(character)
        current_units += units
    if current and len(chunks) < 100:
        chunks.append("".join(current))
    return [{"type": "text", "text": {"content": chunk}} for chunk in chunks]


def _title(content: str) -> list[dict[str, Any]]:
    return [
        {
            "type": "text",
            "text": {"content": str(content or "").strip()[:200] or "Voice2Note Entry"},
        }
    ]


def _validate_schema(
    data_source_id: str,
    required_properties: dict[str, str],
) -> dict[str, Any]:
    data_source = _request_json("GET", f"/data_sources/{data_source_id}", legacy=False)
    properties = data_source.get("properties", {})
    problems = []
    for name, expected_type in required_properties.items():
        actual_type = properties.get(name, {}).get("type")
        if actual_type != expected_type:
            problems.append(f"{name!r}: expected {expected_type}, found {actual_type or 'missing'}")
    if problems:
        raise NotionSyncError("Notion schema mismatch: " + "; ".join(problems))
    return data_source


def _local_id(prefix: str, row_id: int) -> str:
    return f"{prefix}-{int(row_id)}"


def _note_title(note: dict[str, Any]) -> str:
    return f"{note['note_type'].title()} Note - {note['source_id']}"


def _record_type(note: dict[str, Any]) -> str:
    return "Meeting" if note.get("note_type") == "meeting" else "Note"


def _source_format(note: dict[str, Any]) -> str:
    suffix = Path(note.get("source_filename") or "").suffix.lower()
    if suffix in {".wav", ".mp3", ".m4a", ".mp4", ".aac", ".mov", ".mpeg", ".mpg"}:
        return "Audio"
    if suffix == ".eml":
        return "Email"
    if suffix in {".pdf", ".docx"}:
        return "Document"
    if suffix in {".html", ".htm"}:
        return "Web"
    if suffix in {".txt", ".md", ".csv", ".json", ".log", ".rtf"}:
        return "Text"
    return "Other"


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
    return {
        "Meeting or Note": {"title": _title(_note_title(note))},
        "Local Note ID": {"rich_text": _rich_text(_local_id("NOTE", note["id"]))},
        "Source ID": {"rich_text": _rich_text(note["source_id"])},
        "Record Type": {"select": {"name": _record_type(note)}},
        "Source Format": {"select": {"name": _source_format(note)}},
        "Source Filename": {"rich_text": _rich_text(note["source_filename"])},
        "Transcript": {"rich_text": _rich_text(note["cleaned_transcript"])},
        "Summary": {"rich_text": _rich_text(note["summary"])},
        "Action Summary": {"rich_text": _rich_text(_actions_text(note["tasks"]))},
        "Lesson Summary": {"rich_text": _rich_text(_lessons_text(note["lessons"]))},
        "Recorded": {"date": {"start": note["created_at"]}},
        "Source": {
            "select": {
                "name": os.getenv("NOTION_SOURCE_NAME", "").strip() or "Home computer"
            }
        },
        "Status": {"status": {"name": _note_status(note)}},
        "Allocation": {
            "status": {"name": "Allocated" if note["tasks"] else "Unallocated"}
        },
        "Tags": {
            "multi_select": [
                {"name": "Work" if note["stream_type"] == "work" else "Private"}
            ]
        },
    }


def _query_pages(
    data_source_id: str,
    property_name: str,
    property_type: str,
    condition: dict[str, str],
    *,
    page_size: int = 2,
) -> list[dict[str, Any]]:
    result = _request_json(
        "POST",
        f"/data_sources/{data_source_id}/query",
        {
            "filter": {"property": property_name, property_type: condition},
            "page_size": page_size,
        },
        legacy=False,
    )
    return result.get("results", [])


def _find_by_local_id(
    data_source_id: str,
    property_name: str,
    value: str,
) -> Optional[dict[str, Any]]:
    matches = _query_pages(
        data_source_id,
        property_name,
        "rich_text",
        {"equals": value},
    )
    return matches[0] if matches else None


def _active_page(page_id: Optional[str]) -> Optional[dict[str, Any]]:
    if not page_id:
        return None
    try:
        page = _request_json("GET", f"/pages/{page_id}", legacy=False)
    except Exception as exc:
        if "404" in str(exc):
            return None
        raise
    if page.get("archived") or page.get("in_trash"):
        return None
    return page


def _create_or_update_page(
    *,
    data_source_id: str,
    properties: dict[str, Any],
    existing_page_id: Optional[str],
    local_id_property: str,
    local_id_value: str,
) -> dict[str, Any]:
    page = _active_page(existing_page_id)
    if page is None:
        page = _find_by_local_id(data_source_id, local_id_property, local_id_value)

    if page:
        updated = _request_json(
            "PATCH",
            f"/pages/{page['id']}",
            {"properties": properties},
            legacy=False,
        )
        operation = "updated"
    else:
        updated = _request_json(
            "POST",
            "/pages",
            {"parent": {"data_source_id": data_source_id}, "properties": properties},
            legacy=False,
        )
        operation = "created"

    return {
        "operation": operation,
        "page_id": updated["id"],
        "page_url": updated.get("url"),
    }


def _upsert_note_page(note: dict[str, Any], data_source_id: str) -> dict[str, Any]:
    existing_page_id = note.get("notion_page_id")
    if not existing_page_id:
        legacy_matches = _query_pages(
            data_source_id,
            "Meeting or Note",
            "title",
            {"equals": _note_title(note)},
        )
        if legacy_matches:
            existing_page_id = legacy_matches[0]["id"]
    return _create_or_update_page(
        data_source_id=data_source_id,
        properties=_build_note_properties(note),
        existing_page_id=existing_page_id,
        local_id_property="Local Note ID",
        local_id_value=_local_id("NOTE", note["id"]),
    )


def _build_project_properties(project: dict[str, Any]) -> dict[str, Any]:
    return {
        "Project": {"title": _title(project["name"])},
        "Local Project ID": {
            "rich_text": _rich_text(_local_id("PROJECT", project["id"]))
        },
        "Status": {"select": {"name": "Active" if project["active"] else "Inactive"}},
    }


def _upsert_project_page(
    project: dict[str, Any],
    data_source_id: str,
    storage: Voice2NoteStorage,
) -> dict[str, Any]:
    storage.update_project_notion_sync(project["id"], status="syncing")
    try:
        result = _create_or_update_page(
            data_source_id=data_source_id,
            properties=_build_project_properties(project),
            existing_page_id=project.get("notion_page_id"),
            local_id_property="Local Project ID",
            local_id_value=_local_id("PROJECT", project["id"]),
        )
        storage.update_project_notion_sync(
            project["id"],
            status="synced",
            page_id=result["page_id"],
            page_url=result["page_url"],
        )
        return result
    except Exception as exc:
        storage.update_project_notion_sync(project["id"], status="failed", error=str(exc))
        raise


def _build_task_properties(
    task: dict[str, Any],
    note: dict[str, Any],
    note_page_id: str,
    project_page_id: str,
) -> dict[str, Any]:
    return {
        "Action": {"title": _title(task["title"])},
        "Local Task ID": {"rich_text": _rich_text(_local_id("TASK", task["id"]))},
        "Status": {"select": {"name": TASK_STATUS_NAMES.get(task["status"], "Inbox")}},
        "Source": {"rich_text": _rich_text(note["source_filename"])},
        "Confidence": {"number": float(task["confidence"])},
        "Recorded": {"date": {"start": note["created_at"]}},
        "Meeting or Note": {"relation": [{"id": note_page_id}]},
        "Project": {"relation": [{"id": project_page_id}]},
    }


def _build_lesson_properties(
    lesson: dict[str, Any],
    note: dict[str, Any],
    note_page_id: str,
    project_page_id: Optional[str],
) -> dict[str, Any]:
    properties: dict[str, Any] = {
        "Lesson": {"title": _title(lesson["text"])},
        "Local Lesson ID": {
            "rich_text": _rich_text(_local_id("LESSON", lesson["id"]))
        },
        "Status": {"select": {"name": "Reviewed"}},
        "Type": {"select": {"name": lesson.get("lesson_type") or "Lesson"}},
        "Confidence": {"number": float(lesson.get("confidence") or 1.0)},
        "Recorded": {"date": {"start": note["created_at"]}},
        "Meeting or Note": {"relation": [{"id": note_page_id}]},
        "Project": {"relation": []},
    }
    if project_page_id:
        properties["Project"] = {"relation": [{"id": project_page_id}]}
    return properties


def _sync_children(
    note: dict[str, Any],
    note_page_id: str,
    storage: Voice2NoteStorage,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    tasks_data_source_id = _data_source_id("NOTION_TASKS_DATA_SOURCE_ID")
    lessons_data_source_id = _data_source_id("NOTION_LESSONS_DATA_SOURCE_ID")
    projects_data_source_id = _data_source_id("NOTION_PROJECTS_DATA_SOURCE_ID")

    tasks_result = {"configured": bool(tasks_data_source_id), "synced": 0, "failed": 0}
    lessons_result = {"configured": bool(lessons_data_source_id), "synced": 0, "failed": 0}
    projects_result = {"configured": bool(projects_data_source_id), "synced": 0, "failed": 0}

    if not tasks_data_source_id:
        tasks_result.update({"skipped": len(note["tasks"]), "message": "Actions data source is not configured."})
    if not lessons_data_source_id:
        lessons_result.update({"skipped": len(note["lessons"]), "message": "Lessons data source is not configured."})
    if not projects_data_source_id:
        projects_result.update({"message": "Projects data source is not configured."})

    try:
        if tasks_data_source_id:
            _validate_schema(tasks_data_source_id, TASK_REQUIRED_PROPERTIES)
        if lessons_data_source_id:
            _validate_schema(lessons_data_source_id, LESSON_REQUIRED_PROPERTIES)
        if projects_data_source_id:
            _validate_schema(projects_data_source_id, PROJECT_REQUIRED_PROPERTIES)
    except Exception as exc:
        message = f"Child data source is unavailable: {exc}"
        tasks_result.update({"configured": False, "skipped": len(note["tasks"]), "message": message})
        lessons_result.update({"configured": False, "skipped": len(note["lessons"]), "message": message})
        projects_result.update({"configured": False, "message": message})
        return tasks_result, lessons_result, projects_result

    projects_by_id = {int(p["id"]): p for p in storage.list_projects()}
    project_pages: dict[int, str] = {}
    needed_project_ids = {
        int(row["project_id"])
        for row in [*note["tasks"], *note["lessons"]]
        if row.get("project_id") is not None
    }
    for project_id in sorted(needed_project_ids):
        project = projects_by_id.get(project_id)
        if project is None or not projects_data_source_id:
            projects_result["failed"] += 1
            continue
        try:
            result = _upsert_project_page(project, projects_data_source_id, storage)
            project_pages[project_id] = result["page_id"]
            projects_result["synced"] += 1
        except Exception:
            projects_result["failed"] += 1

    if tasks_data_source_id:
        for task in note["tasks"]:
            storage.update_task_notion_sync(task["id"], status="syncing")
            try:
                project_id = int(task["project_id"])
                project_page_id = project_pages.get(project_id)
                if not project_page_id:
                    raise NotionSyncError("Every action requires a synchronized project.")
                result = _create_or_update_page(
                    data_source_id=tasks_data_source_id,
                    properties=_build_task_properties(task, note, note_page_id, project_page_id),
                    existing_page_id=task.get("notion_page_id"),
                    local_id_property="Local Task ID",
                    local_id_value=_local_id("TASK", task["id"]),
                )
                storage.update_task_notion_sync(
                    task["id"], status="synced", page_id=result["page_id"], page_url=result["page_url"]
                )
                tasks_result["synced"] += 1
            except Exception as exc:
                storage.update_task_notion_sync(task["id"], status="failed", error=str(exc))
                tasks_result["failed"] += 1

    if lessons_data_source_id:
        for lesson in note["lessons"]:
            storage.update_lesson_notion_sync(lesson["id"], status="syncing")
            try:
                project_page_id = None
                if lesson.get("project_id") is not None:
                    project_page_id = project_pages.get(int(lesson["project_id"]))
                result = _create_or_update_page(
                    data_source_id=lessons_data_source_id,
                    properties=_build_lesson_properties(lesson, note, note_page_id, project_page_id),
                    existing_page_id=lesson.get("notion_page_id"),
                    local_id_property="Local Lesson ID",
                    local_id_value=_local_id("LESSON", lesson["id"]),
                )
                storage.update_lesson_notion_sync(
                    lesson["id"], status="synced", page_id=result["page_id"], page_url=result["page_url"]
                )
                lessons_result["synced"] += 1
            except Exception as exc:
                storage.update_lesson_notion_sync(lesson["id"], status="failed", error=str(exc))
                lessons_result["failed"] += 1

    return tasks_result, lessons_result, projects_result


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
        "NOTION_MEETINGS_NOTES_DATA_SOURCE_ID",
        _data_source_id(
            "NOTION_VOICE_NOTES_DATA_SOURCE_ID",
            DEFAULT_MEETINGS_NOTES_DATA_SOURCE_ID,
        ),
    )
    storage.update_note_notion_sync(note_id, status="syncing")
    try:
        _validate_schema(data_source_id, NOTE_REQUIRED_PROPERTIES)
        note_result = _upsert_note_page(note, data_source_id)
        storage.update_note_notion_sync(
            note_id,
            status="syncing",
            page_id=note_result["page_id"],
            page_url=note_result["page_url"],
        )
        refreshed = storage.get_note(note_id) or note
        tasks_result, lessons_result, projects_result = _sync_children(
            refreshed, note_result["page_id"], storage
        )

        incomplete = (
            not tasks_result.get("configured")
            or not lessons_result.get("configured")
            or not projects_result.get("configured")
            or tasks_result.get("failed", 0) > 0
            or lessons_result.get("failed", 0) > 0
            or projects_result.get("failed", 0) > 0
        )
        if incomplete:
            message = "Meeting or Note synced, but one or more Actions, Lessons, or Projects did not sync."
            storage.update_note_notion_sync(note_id, status="partial", error=message)
        else:
            storage.update_note_notion_sync(note_id, status="synced")

        return {
            "success": not incomplete,
            "partial": incomplete,
            "note": note_result,
            "tasks": tasks_result,
            "lessons": lessons_result,
            "projects": projects_result,
        }
    except Exception as exc:
        storage.update_note_notion_sync(note_id, status="failed", error=str(exc))
        if isinstance(exc, NotionSyncError):
            raise
        raise NotionSyncError(str(exc)) from exc
