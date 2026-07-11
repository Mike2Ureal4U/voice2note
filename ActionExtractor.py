import json
import re

from integrations import _is_legacy_database_id, _normalize_notion_id, _request_json

# ---------------------------------------------------------------------------
# 1. SETUP & MAPPING LOGIC
# ---------------------------------------------------------------------------

TASKS_PRIVATE_DATA_SOURCE_ID = "collection://example-id"
PROJECTS_PRIVATE_DATA_SOURCE_ID = "collection://example-id"

# Active Projects (Private) rows + alias map.
# Relation properties need Notion page IDs. URLs are accepted here for convenience
# and normalized before being added to the task payload.
PROJECT_PAGE_LOOKUP = {
    "Sample 1": "https://www.notion.so/example-id",
    "Sample 2": "https://www.notion.so/example-id",
    "Sample 3": "https://www.notion.so/example-id",
    "Sample 4": "https://www.notion.so/example-id",  # Alias
    "Sample 5": "https://www.notion.so/example-id",
    "Sample 6": "https://www.notion.so/example-id",
    "Sample 7": "https://www.notion.so/example-id",
    "Sample 8": "https://www.notion.so/example-id",
    "Sample 9": "https://www.notion.so/example-id",
    "Sample 10": "https://www.notion.so/example-id",
}

NORMALIZED_PROJECT_LOOKUP = {
    name.casefold(): page_ref
    for name, page_ref in PROJECT_PAGE_LOOKUP.items()
}


def normalize_notion_page_id(page_ref):
    if not page_ref:
        return None

    page_ref = page_ref.strip().split("?")[0].rstrip("/")
    page_ref = page_ref.rsplit("/", 1)[-1]
    compact_id_match = re.search(r"([0-9a-fA-F]{32})$", page_ref.replace("-", ""))
    if compact_id_match:
        return compact_id_match.group(1)
    return page_ref or None


def resolve_project_page_id(project_tag):
    if not project_tag:
        return None
    return normalize_notion_page_id(NORMALIZED_PROJECT_LOOKUP.get(project_tag.strip().casefold()))


def build_task_properties(task_title, voice_note_page_id, project_page_id=None):
    properties = {
        "Task Title": {
            "title": [
                {
                    "type": "text",
                    "text": {"content": task_title},
                }
            ]
        },
        "Source": {
            "select": {"name": "Voice note"}
        },
        "Voice Note (Inbox)": {
            "relation": [
                {"id": voice_note_page_id}
            ]
        },
    }

    if project_page_id:
        properties["Project"] = {
            "relation": [
                {"id": project_page_id}
            ]
        }

    return properties


def build_create_task_payload(tasks_database_id, task_title, voice_note_page_id, project_page_id=None):
    return {
        "parent": {
            "data_source_id": tasks_database_id,
        },
        "properties": build_task_properties(
            task_title,
            voice_note_page_id,
            project_page_id=project_page_id,
        ),
    }


def build_existing_tasks_query_payload(voice_note_page_id):
    return {
        "filter": {
            "property": "Voice Note (Inbox)",
            "relation": {"contains": voice_note_page_id},
        }
    }


def query_existing_tasks_for_voice_note(voice_note_page_id, tasks_database_id=TASKS_PRIVATE_DATA_SOURCE_ID):
    target_id = _normalize_notion_id(tasks_database_id)
    legacy = _is_legacy_database_id(tasks_database_id)
    query_path = (
        f"/databases/{target_id}/query"
        if legacy
        else f"/data_sources/{target_id}/query"
    )
    payload = build_existing_tasks_query_payload(voice_note_page_id)
    try:
        response = _request_json(
            "POST",
            query_path,
            payload,
            legacy=legacy,
        )
    except Exception as exc:
        return {
            "success": False,
            "target_id": target_id,
            "legacy": legacy,
            "voice_note_page_id": voice_note_page_id,
            "count": 0,
            "has_existing_tasks": False,
            "results": [],
            "error": str(exc),
        }

    results = response.get("results", [])
    return {
        "success": True,
        "target_id": target_id,
        "legacy": legacy,
        "voice_note_page_id": voice_note_page_id,
        "count": len(results),
        "has_existing_tasks": bool(results),
        "results": results,
    }


# ---------------------------------------------------------------------------
# 2. PARSING ENGINE
# ---------------------------------------------------------------------------
def parse_actions_text(raw_text):
    """
    Normalizes the text, extracts checklist items, separates project tags,
    and returns a list of structured action dicts.
    """
    if not raw_text:
        return []

    # Normalize line breaks from direct text and escaped text copied from APIs.
    normalized_text = (
        raw_text
        .replace("\\r\\n", "\n")
        .replace("\\n", "\n")
        .replace("\\r", "\n")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
    )
    lines = normalized_text.split("\n")

    parsed_actions = []

    # Regex Breakdown:
    # ^\s*(?:[-*+]\s*)?\[\s*\]\s* -> Matches optional list marker + '[ ]'
    # (?:\((.*?)\))? -> Optionally matches a project name inside parentheses '(Project)'
    # \s*(.*)$       -> Captures the rest of the line as the actual task title
    pattern = re.compile(r"^\s*(?:[-*+]\s*)?\[\s*\]\s*(?:\((.*?)\))?\s*(.*)$")

    for line in lines:
        line = line.strip()
        if not line:
            continue

        match = pattern.match(line)
        if match:
            project_tag = match.group(1)  # Can be None if omitted
            task_title = match.group(2).strip()

            # Clean up the project tag if it exists
            if project_tag:
                project_tag = project_tag.strip()

            if not task_title:
                continue

            parsed_actions.append({
                "project_tag": project_tag,
                "task_title": task_title,
            })

    return parsed_actions


# ---------------------------------------------------------------------------
# 3. EXECUTION FLOW
# ---------------------------------------------------------------------------
def process_voice_note(voice_note_page_id, raw_actions_text, tasks_database_id, check_existing=False):
    print(f"Processing Voice Note: {voice_note_page_id}\n" + "-" * 40)

    # Step 1: Parse the text
    actions = parse_actions_text(raw_actions_text)

    print("Existing task check payload:")
    print(json.dumps(build_existing_tasks_query_payload(voice_note_page_id), indent=2))
    print()

    if check_existing:
        existing_tasks = query_existing_tasks_for_voice_note(
            voice_note_page_id,
            tasks_database_id=tasks_database_id,
        )
        print("Existing task check result:")
        summary = {
            "success": existing_tasks["success"],
            "target_id": existing_tasks["target_id"],
            "legacy": existing_tasks["legacy"],
            "voice_note_page_id": existing_tasks["voice_note_page_id"],
            "count": existing_tasks["count"],
            "has_existing_tasks": existing_tasks["has_existing_tasks"],
        }
        if not existing_tasks["success"]:
            summary["error"] = existing_tasks.get("error", "Unknown Notion query error.")
        print(json.dumps(summary, indent=2))
        print()

        if not existing_tasks["success"]:
            return False

        if existing_tasks["has_existing_tasks"]:
            print("Existing tasks found. Skipping create payload generation.")
            return True

    # Step 2: Loop through and prepare data for Notion DB insertion
    for action in actions:
        title = action["task_title"]
        tag = action["project_tag"]

        project_page_id = resolve_project_page_id(tag)
        create_task_payload = build_create_task_payload(
            tasks_database_id,
            title,
            voice_note_page_id,
            project_page_id=project_page_id,
        )

        # Simulation of database insertion
        print("Create Task payload:")
        print(json.dumps(create_task_payload, indent=2))
        print()

    # Step 3: Optional success flag to mark the note as processed
    return True


# ---------------------------------------------------------------------------
# TEST DRIVE
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    # Simulating a messy block of text retrieved from Notion AI
    sample_notion_ai_text = (
        "[ ] (Sample 3) Set up OBS stream overlays\r\n"
        "- [ ] (Sample 6) Follow up on recruiter email\n"
        "- [ ] (Sample 10) Finish pathlib exercises\n"
        "[ ] Buy milk and groceries\n"  # No project tag test
        "[ ]\n"  # Empty task title test
        "This line should be ignored entirely because it has no checkbox.\n"
        "  [ ]   (Sample 9) Download brokerage forms"
    )

    tasks_private_database_id = TASKS_PRIVATE_DATA_SOURCE_ID
    voice_note_page_id = "voice-note-inbox-page-id"

    # Run it!
    success = process_voice_note(
        voice_note_page_id,
        sample_notion_ai_text,
        tasks_private_database_id,
    )
    if success:
        print("Note processed successfully. Ready to mark note as processed in Notion!")
