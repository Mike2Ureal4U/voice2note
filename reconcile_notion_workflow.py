from __future__ import annotations

import json
import os
from typing import Any

from config import load_env_file
from integrations import _request_json
from storage import Voice2NoteStorage


DATA_SOURCES = {
    "notes": ("NOTION_MEETINGS_NOTES_DATA_SOURCE_ID", "Local Note ID"),
    "actions": ("NOTION_TASKS_DATA_SOURCE_ID", "Local Task ID"),
    "lessons": ("NOTION_LESSONS_DATA_SOURCE_ID", "Local Lesson ID"),
    "projects": ("NOTION_PROJECTS_DATA_SOURCE_ID", "Local Project ID"),
}


def _all_pages(data_source_id: str) -> list[dict[str, Any]]:
    pages: list[dict[str, Any]] = []
    cursor = None
    while True:
        payload: dict[str, Any] = {"page_size": 100}
        if cursor:
            payload["start_cursor"] = cursor
        result = _request_json(
            "POST",
            f"/data_sources/{data_source_id}/query",
            payload,
            legacy=False,
        )
        pages.extend(result.get("results", []))
        if not result.get("has_more"):
            return pages
        cursor = result.get("next_cursor")


def _rich_text_value(page: dict[str, Any], property_name: str) -> str:
    rich_text = page.get("properties", {}).get(property_name, {}).get("rich_text", [])
    return "".join(
        item.get("plain_text") or item.get("text", {}).get("content", "")
        for item in rich_text
    )


def reconcile() -> dict[str, Any]:
    load_env_file()
    storage = Voice2NoteStorage()
    storage.initialize()
    approved = [
        storage.get_note(int(row["id"]))
        for row in storage.list_notes(limit=500)
        if row["status"] == "approved"
    ]
    approved = [note for note in approved if note is not None]
    expected = {
        "notes": {f"NOTE-{note['id']}" for note in approved},
        "actions": {
            f"TASK-{task['id']}" for note in approved for task in note["tasks"]
        },
        "lessons": {
            f"LESSON-{lesson['id']}"
            for note in approved
            for lesson in note["lessons"]
        },
        "projects": {
            f"PROJECT-{row['project_id']}"
            for note in approved
            for row in [*note["tasks"], *note["lessons"]]
            if row.get("project_id") is not None
        },
    }

    comparisons: dict[str, Any] = {}
    relation_errors: list[str] = []
    for kind, (environment_name, local_id_property) in DATA_SOURCES.items():
        data_source_id = os.getenv(environment_name, "").strip()
        pages = _all_pages(data_source_id)
        remote_ids = {
            value
            for page in pages
            if (value := _rich_text_value(page, local_id_property))
        }
        comparisons[kind] = {
            "expected": len(expected[kind]),
            "found": len(remote_ids & expected[kind]),
            "missing": sorted(expected[kind] - remote_ids),
            "extra_local_ids": sorted(remote_ids - expected[kind]),
        }
        for page in pages:
            local_id = _rich_text_value(page, local_id_property)
            properties = page.get("properties", {})
            if kind == "actions" and local_id.startswith("TASK-"):
                has_note = len(properties["Meeting or Note"].get("relation", [])) == 1
                has_project = len(properties["Project"].get("relation", [])) == 1
                if not has_note or not has_project:
                    relation_errors.append(local_id)
            if kind == "lessons" and local_id.startswith("LESSON-"):
                has_note = len(properties["Meeting or Note"].get("relation", [])) == 1
                if not has_note:
                    relation_errors.append(local_id)

    local_status: dict[str, dict[str, int]] = {}
    with storage.connect() as connection:
        for table in ("notes", "tasks", "lessons", "projects"):
            rows = connection.execute(
                f"""
                SELECT notion_sync_status, COUNT(*) AS count
                FROM {table}
                GROUP BY notion_sync_status
                """
            ).fetchall()
            local_status[table] = {
                row["notion_sync_status"]: int(row["count"]) for row in rows
            }

    return {
        "success": all(not result["missing"] for result in comparisons.values())
        and not relation_errors,
        "remote": comparisons,
        "relation_errors": sorted(relation_errors),
        "local_status": local_status,
    }


if __name__ == "__main__":
    print(json.dumps(reconcile(), indent=2))
