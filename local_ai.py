from __future__ import annotations

import json
import logging
import re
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
                    "category": {"type": "string", "enum": ["action", "waiting_on", "suggested"]},
                    "owner": {"type": "string"},
                    "evidence": {"type": "string"},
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
                "required": ["title", "project", "confidence", "category", "owner", "evidence"],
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
- Classify every item with category: action, waiting_on, or suggested.
- action: an explicit commitment or request for the note author/candidate to do now.
- waiting_on: another person's commitment or expected response. Name that person in owner and title when known; never assign their work to the author.
- suggested: an optional follow-up supported by a specific unresolved point, but NOT agreed in the conversation. At most two per excerpt; no generic advice.
- In interviews, capture recruiter next steps and hiring manager/HR compensation reviews as waiting_on. Optional further questions or chasing a reply are suggested.
- Exclude descriptions of past work, hypothetical examples, and duties conditional on being hired from current actions.
- Set owner to the supported person/role, or an empty string if unclear.
- Set evidence to a short exact quote from this transcript supporting the item.
- Do not invent deadlines; a suggestion is not a commitment.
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

        if raw_action.get("category", "action") not in {"action", "waiting_on", "suggested"}:
            raise LocalAIError("Invalid follow-up category.")
        actions.append(
            ActionItem(
                title=title.strip(),
                project=project,
                confidence=confidence,
                category=raw_action.get("category", "action"),
                owner=str(raw_action.get("owner", "")).strip(),
                evidence=str(raw_action.get("evidence", "")).strip(),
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


def _extract_chunk(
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
        "options": {"temperature": 0, "num_ctx": 32768, "num_predict": 4096},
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

    if result.get("done_reason") == "length":
        raise LocalAIError("Local model output was cut off; extraction is incomplete.")
    logging.getLogger(__name__).info("Enrichment input: %s UTF-8 bytes, prompt tokens=%s, output tokens=%s", len(transcript.encode("utf-8")), result.get("prompt_eval_count"), result.get("eval_count"))
    message = result.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise LocalAIError("Ollama response did not contain message.content.")

    return parse_enrichment_response(content, model=model)


def transcript_chunks(text: str, max_bytes: int = 12000) -> list[str]:
    """Byte-bounded input: even byte-per-token text fits with prompt/output headroom.

    Preserve every character, preferring sentence boundaries. Each request explicitly
    sets 32768 context / 4096 output instead of relying on the server default.
    """
    if max_bytes < 4:
        raise ValueError("Chunk budget must allow a Unicode character.")
    chunks = []
    remaining = text
    while remaining:
        raw = remaining.encode('utf-8')
        if len(raw) <= max_bytes:
            chunks.append(remaining)
            break
        piece = raw[:max_bytes].decode('utf-8', errors='ignore')
        boundary = max(piece.rfind('. '), piece.rfind('? '), piece.rfind('! '), piece.rfind('\n'))
        if boundary >= len(piece) // 2:
            piece = piece[:boundary + 1]
        chunks.append(piece)
        remaining = remaining[len(piece):]
    return chunks


def extract_note_insights(transcript: str, **kwargs) -> NoteEnrichment:
    if not transcript.strip():
        return NoteEnrichment(provider='ollama', model=kwargs.get('model') or DEFAULT_OLLAMA_MODEL)
    chunks = transcript_chunks(transcript)
    results = []
    warnings = []
    context = transcript.encode('utf-8')[:1800].decode('utf-8', errors='ignore')
    if re.search(r'\binterview\w*\b', transcript, re.I):
        context = 'This is a job interview. The note author is the candidate; other speakers are interviewers. Past examples and hypothetical job duties are not current tasks.'
    for chunk in chunks:
        part = _extract_chunk(chunk, **kwargs)
        part.actions = _extract_followups(chunk, context=context, warnings=warnings, **kwargs)
        results.append(part)
    merged = NoteEnrichment(provider='ollama', model=results[0].model,
                           topic_label=results[0].topic_label)
    merged.summary = '\n\n'.join(part.summary for part in results if part.summary)
    merged.warnings = warnings
    seen = set()
    for part in results:
        for lesson in part.lessons_learned:
            if lesson not in merged.lessons_learned:
                merged.lessons_learned.append(lesson)
        for item in part.actions:
            key = (item.category, re.sub(r'\W+', ' ', item.title).strip().casefold())
            if key not in seen:
                seen.add(key)
                merged.actions.append(item)
    logging.getLogger(__name__).info('Enrichment completed: %s/%s chunks, %s characters', len(results), len(chunks), len(transcript))
    return merged


FOLLOWUP_PROMPT = """Extract the CURRENT follow-ups from a conversation, not general advice.
You will receive an opening excerpt for context and one section to analyze.
Only extract from the section. The context identifies the situation and speakers.
In a job interview, descriptions of prior work and answers about how the candidate
WOULD do the job are NOT current tasks. Do not turn them into suggestions.

Return three lists:
actions: explicit tasks the note author/candidate has agreed to do now.
waiting_on: something another person will do, or a promised contact/decision.
For example 'Alex will reach out about next steps' is waiting_on owned by Alex.
'We will discuss the senior role and salary with HR' is waiting_on owned by the hiring manager/HR.
suggested: at most TWO optional follow-ups to an unresolved point or explicit invitation,
such as sending further questions through a recruiter or following up if no reply.
These are suggestions, not commitments. No invented dates or deadlines.

Each item must have a specific short title, owner (a supported name/role or empty),
project (null unless a real project name is explicit), confidence, and evidence.
Evidence MUST be a short exact verbatim substring copied from the SECTION,
not a paraphrase. Empty lists are appropriate. Keep different owners distinct.
Do not generate project delivery tasks from an interview about a possible job."""


def _extract_followups(transcript, *, context='', warnings=None, base_url=None, model=None, timeout_seconds=None):
    base_url = (base_url or os.getenv('OLLAMA_BASE_URL', '').strip() or DEFAULT_OLLAMA_BASE_URL).rstrip('/')
    model = model or os.getenv('OLLAMA_MODEL', '').strip() or DEFAULT_OLLAMA_MODEL
    original = ENRICHMENT_SCHEMA['properties']['actions']['items']['properties']
    properties = {key: original[key] for key in ('evidence','owner','title','project','confidence')}
    item_schema = {'type': 'array', 'items': {'type': 'object', 'properties': properties, 'required': list(properties)}}
    schema = {'type': 'object', 'properties': {k: item_schema for k in ('actions', 'waiting_on', 'suggested')}, 'required': ['actions','waiting_on','suggested']}
    payload = {'model': model, 'stream': False, 'format': 'json',
               'options': {'temperature': 0, 'num_ctx': 32768, 'num_predict': 4096},
               'messages': [{'role':'system','content':FOLLOWUP_PROMPT},
                            {'role':'user','content': 'OPENING CONTEXT:\n' + context + '\n\nSECTION:\n' + transcript + '\n\nExtract only CURRENT follow-ups from the SECTION above. Past work and hypothetical job duties are NOT tasks. Copy a short exact evidence quote FIRST, then identify its owner and follow-up. Do not invent work just to fill the lists. Return actions, waiting_on, suggested.'}]}
    # First identify future commitments without a JSON grammar. Small models can
    # fill schema fields with plausible but irrelevant tasks when forced straight
    # into structured output. Then structure only those identified candidates.
    analysis_payload = {'model': model, 'stream': False,
                        'options': {'temperature': 0, 'num_ctx': 32768, 'num_predict': 2048},
                        'messages': [{'role':'user','content':
                            'Read this conversation section. List only what will happen AFTER the conversation and who will do it. '
                            'Who will contact whom? What decisions or responses are pending? What optional further contact is invited? '
                            'Exclude past events, hypothetical examples of job duties, already answered questions, and generic advice. '
                            'Say NONE if no follow-ups appear.\nCONTEXT:\n' + context + '\nSECTION:\n' + transcript}]}
    analysis_req = request.Request(base_url + '/api/chat',data=json.dumps(analysis_payload).encode(),headers={'Content-Type':'application/json'},method='POST')
    with request.urlopen(analysis_req,timeout=timeout_seconds or DEFAULT_OLLAMA_TIMEOUT_SECONDS) as response:
        analysis = json.loads(response.read())
    if analysis.get('done_reason') == 'length':
        raise LocalAIError('Follow-up analysis was truncated.')
    payload['messages'][1]['content'] += '\n\nCANDIDATE FOLLOW-UPS (verify against the section; do not add any others):\n' + analysis['message']['content']
    payload['messages'][1]['content'] += '\nReturn JSON with keys actions, waiting_on, suggested (lists). Item fields: title, owner, evidence (short exact quote from SECTION), project (null if unknown), confidence (0 to 1). Empty lists are valid.'
    if sum(len(m['content'].encode('utf-8')) for m in payload['messages']) + 4096 + 512 > 32768:
        raise LocalAIError('Follow-up prompt exceeds the safe context budget.')
    req = request.Request(base_url + '/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'},method='POST')
    with request.urlopen(req, timeout=timeout_seconds or DEFAULT_OLLAMA_TIMEOUT_SECONDS) as response:
        result = json.loads(response.read())
    if result.get('done_reason') == 'length':
        raise LocalAIError('Follow-up extraction output was truncated.')
    parsed = json.loads(result['message']['content'])
    actions = []
    normalize = lambda value: ' '.join(value.split()).casefold()
    for name, category in [('actions','action'),('waiting_on','waiting_on'),('suggested','suggested')]:
        items = parsed.get(name)
        if not isinstance(items, list):
            raise LocalAIError('Missing follow-up list: ' + name)
        for item in items:
            item['category'] = category
            evidence = item.get('evidence', '')
            if not evidence or normalize(evidence) not in normalize(transcript):
                warning = 'Excluded an unsupported AI follow-up (evidence was not a transcript quote): ' + str(item.get('title'))
                logging.getLogger(__name__).warning(warning)
                if warnings is not None:
                    warnings.append(warning)
                continue
            actions.append(item)
    logging.getLogger(__name__).info('Follow-up pass: prompt tokens=%s; %s quote-validated items',result.get('prompt_eval_count'),len(actions))
    return parse_enrichment_response(json.dumps({'summary':'','lessons_learned':[],'actions':actions}),model=model).actions
