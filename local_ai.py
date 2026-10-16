from __future__ import annotations

import json
import os
from typing import Any
from urllib import error, request

from models import ActionItem, NoteEnrichment
from note_naming import topic_label


DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"
DEFAULT_OLLAMA_TIMEOUT_SECONDS = 180

ENRICHMENT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "topic_label": {"type": "string"},
        "summary": {"type": "string"},
        "lessons_learned": {
            "type": "array",
            "items": {"type": "string"},
        },
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "project": {
                        "anyOf": [
                            {"type": "string"},
                            {"type": "null"},
                        ]
                    },
                    "confidence": {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 1,
                    },
                },
                "required": ["title", "project", "confidence"],
            },
        },
    },
    "required": ["topic_label", "summary", "lessons_learned", "actions"],
}

SYSTEM_PROMPT = """You extract useful information from voice-note transcripts.
Return only data supported by the transcript.

Summary:
- Write a concise factual summary.

Topic label:
- Set topic_label to one or two descriptive words identifying the main subject.
- This labels the filename: use specific content, not "voice note" or "summary".
- Examples: "circle visuals", "interview preparation", "Python environments".
- Use only words supported by the transcript.

Lessons learned:
- Include durable insights, conclusions, or useful realizations.
- Always capture an explicit statement such as "I learned", "the lesson is", or "I realized".
- Do not turn ordinary facts into lessons.

Actions:
- Include only explicit commitments, requests, reminders, or clearly intended next steps.
- Use a short imperative title.
- Preserve important specifics such as people, quantities, durations, and timing.
- Set project to the project name only when the transcript supports it; otherwise use null.
- Confidence is 0 to 1 and reflects how explicitly the transcript supports the action.

Do not invent names, dates, projects, lessons, or actions."""


class LocalAIError(RuntimeError):
    pass


def local_ai_enabled() -> bool:
    value = os.getenv("VOICE2NOTE_LOCAL_AI_ENABLED", "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def _clean_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise LocalAIError("Expected a list of strings.")
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def parse_enrichment_response(raw_content: str, *, model: str) -> NoteEnrichment:
    try:
        parsed = json.loads(raw_content)
    except json.JSONDecodeError as exc:
        raise LocalAIError(f"Local model returned invalid JSON: {exc}") from exc

    if not isinstance(parsed, dict):
        raise LocalAIError("Local model response must be a JSON object.")

    summary = parsed.get("summary")
    if not isinstance(summary, str):
        raise LocalAIError("Local model response is missing a string summary.")

    lessons = _clean_string_list(parsed.get("lessons_learned"))
    raw_actions = parsed.get("actions")
    if not isinstance(raw_actions, list):
        raise LocalAIError("Local model response is missing an actions list.")

    actions: list[ActionItem] = []
    for raw_action in raw_actions:
        if not isinstance(raw_action, dict):
            continue
        title = raw_action.get("title")
        if not isinstance(title, str) or not title.strip():
            continue

        project = raw_action.get("project")
        if not isinstance(project, str) or not project.strip():
            project = None
        else:
            project = project.strip()

        confidence = raw_action.get("confidence", 0.0)
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            confidence = 0.0
        confidence = min(1.0, max(0.0, float(confidence)))

        actions.append(
            ActionItem(
                title=title.strip(),
                project=project,
                confidence=confidence,
            )
        )

    return NoteEnrichment(
        topic_label=topic_label(parsed.get("topic_label", ""), summary),
        summary=summary.strip(),
        lessons_learned=lessons,
        actions=actions,
        provider="ollama",
        model=model,
    )


def extract_note_insights(
    transcript: str,
    *,
    base_url: str | None = None,
    model: str | None = None,
    timeout_seconds: int | None = None,
) -> NoteEnrichment:
    if not transcript.strip():
        return NoteEnrichment(provider="ollama", model=model or DEFAULT_OLLAMA_MODEL)

    base_url = (
        base_url
        or os.getenv("OLLAMA_BASE_URL", "").strip()
        or DEFAULT_OLLAMA_BASE_URL
    ).rstrip("/")
    model = model or os.getenv("OLLAMA_MODEL", "").strip() or DEFAULT_OLLAMA_MODEL
    timeout_seconds = timeout_seconds or int(
        os.getenv("OLLAMA_TIMEOUT_SECONDS", str(DEFAULT_OLLAMA_TIMEOUT_SECONDS))
    )

    payload = {
        "model": model,
        "stream": False,
        "format": ENRICHMENT_SCHEMA,
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": transcript.strip()},
        ],
    }
    req = request.Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with request.urlopen(req, timeout=timeout_seconds) as response:
            result = json.loads(response.read().decode("utf-8"))
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise LocalAIError(f"Ollama request failed with HTTP {exc.code}: {detail}") from exc
    except error.URLError as exc:
        raise LocalAIError(
            f"Cannot reach Ollama at {base_url}. Start Ollama and ensure model {model!r} is installed."
        ) from exc
    except json.JSONDecodeError as exc:
        raise LocalAIError(f"Ollama returned an invalid response: {exc}") from exc

    message = result.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise LocalAIError("Ollama response did not contain message.content.")

    return parse_enrichment_response(content, model=model)
