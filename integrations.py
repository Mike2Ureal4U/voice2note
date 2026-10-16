from __future__ import annotations

import json
import os
import ssl
import time
from typing import Any, Optional
from urllib import error, request

from config import load_env_file

try:
    import certifi
except ImportError:
    certifi = None

try:
    import truststore
except ImportError:
    truststore = None


load_env_file()


NOTION_API_BASE = "https://api.notion.com/v1"
DEFAULT_NOTION_VERSION = "2025-09-03"
LEGACY_NOTION_VERSION = "2022-06-28"
NOTION_TIMEOUT_SECONDS = 30
NOTION_TITLE_LIMIT = 200
NOTION_RICH_TEXT_LIMIT = 2000
NOTION_BLOCK_APPEND_LIMIT = 100

DATABASE_ENV_MAP = {
    "work_meeting_notes": "NOTION_WORK_MEETING_DATA_SOURCE_ID",
    "work_general_notes": "NOTION_WORK_GENERAL_DATA_SOURCE_ID",
    "private_study_notes": "NOTION_PRIVATE_STUDY_DATA_SOURCE_ID",
    "private_general_notes": "NOTION_PRIVATE_GENERAL_DATA_SOURCE_ID",
    "private_meeting_notes": "NOTION_PRIVATE_MEETING_DATA_SOURCE_ID",
}


def _normalize_notion_id(raw_id: str) -> str:
    return raw_id.removeprefix("collection://").strip()


def _is_legacy_database_id(raw_id: str) -> bool:
    api_version = os.getenv("NOTION_API_VERSION", "").strip()
    return raw_id.startswith("collection://") or api_version == LEGACY_NOTION_VERSION


def _notion_version(legacy: bool) -> str:
    env_override = os.getenv("NOTION_API_VERSION", "").strip()
    if env_override:
        return env_override
    return LEGACY_NOTION_VERSION if legacy else DEFAULT_NOTION_VERSION


def _notion_headers(*, legacy: bool) -> dict[str, str]:
    token = os.getenv("NOTION_API_TOKEN", "").strip()
    if not token:
        raise RuntimeError("Missing NOTION_API_TOKEN.")
    return {
        "Authorization": f"Bearer {token}",
        "Notion-Version": _notion_version(legacy),
        "Content-Type": "application/json",
    }


def _ssl_context() -> Optional[ssl.SSLContext]:
    if os.getenv("VOICE2NOTE_NOTION_INSECURE_SSL", "").strip().lower() in {"1", "true", "yes"}:
        return ssl._create_unverified_context()

    if truststore is not None:
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    cafile = certifi.where() if certifi is not None else None
    context = ssl.create_default_context(cafile=cafile)

    if hasattr(ssl, "enum_certificates"):
        pem_certs: list[str] = []
        for store_name in ("ROOT", "CA"):
            try:
                certificates = ssl.enum_certificates(store_name)
            except Exception:
                continue
            for cert_bytes, encoding, _trust in certificates:
                if encoding == "x509_asn":
                    pem_certs.append(ssl.DER_cert_to_PEM_cert(cert_bytes))
        if pem_certs:
            context.load_verify_locations(cadata="\n".join(pem_certs))

    return context


def _request_json(
    method: str,
    path: str,
    payload: Optional[dict[str, Any]] = None,
    *,
    legacy: bool,
) -> dict[str, Any]:
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    req = request.Request(
        f"{NOTION_API_BASE}{path}",
        data=body,
        headers=_notion_headers(legacy=legacy),
        method=method,
    )
    for attempt in range(5):
        try:
            with request.urlopen(
                req, timeout=NOTION_TIMEOUT_SECONDS, context=_ssl_context()
            ) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            response_text = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(response_text)
            except json.JSONDecodeError:
                parsed = {"message": response_text}
            if exc.code == 429 and attempt < 4:
                retry_after = float(exc.headers.get("Retry-After", "1"))
                time.sleep(max(0.5, retry_after))
                continue
            message = parsed.get("message") or parsed.get("code") or response_text
            raise RuntimeError(f"Notion API error {exc.code}: {message}") from exc
    raise RuntimeError("Notion API request exhausted all retries.")


def _resolve_data_source_id(database_name: str) -> Optional[str]:
    env_name = DATABASE_ENV_MAP.get(database_name)
    if not env_name:
        return None
    return os.getenv(env_name, "").strip() or None


def _get_title_property_name(data_source: dict[str, Any]) -> str:
    properties = data_source.get("properties", {})
    for name, definition in properties.items():
        if definition.get("type") == "title":
            return name
    raise RuntimeError("No title property found on target Notion data source.")


def _extract_title(structured_text: str) -> str:
    for line in structured_text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            stripped = stripped.lstrip("#").strip()
        return stripped[:NOTION_TITLE_LIMIT] or "Voice2Note Entry"
    return "Voice2Note Entry"


def _extract_summary(structured_text: str) -> str:
    body_lines = [
        line.strip()
        for line in structured_text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not body_lines:
        return "Voice2Note summary"
    return " ".join(body_lines)[:NOTION_RICH_TEXT_LIMIT]


def _paragraph_blocks_from_text(text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    paragraphs = [segment.strip() for segment in text.split("\n\n") if segment.strip()]
    for paragraph in paragraphs:
        remaining = paragraph
        while remaining:
            chunk = remaining[:NOTION_RICH_TEXT_LIMIT]
            remaining = remaining[NOTION_RICH_TEXT_LIMIT:]
            blocks.append(
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [
                            {
                                "type": "text",
                                "text": {
                                    "content": chunk,
                                },
                            }
                        ]
                    },
                }
            )
    return blocks


def _append_page_children(page_id: str, blocks: list[dict[str, Any]]) -> None:
    for start in range(0, len(blocks), NOTION_BLOCK_APPEND_LIMIT):
        chunk = blocks[start : start + NOTION_BLOCK_APPEND_LIMIT]
        _request_json(
            "PATCH",
            f"/blocks/{page_id}/children",
            {"children": chunk},
            legacy=False,
        )


def _build_legacy_properties(database_name: str, structured_text: str) -> dict[str, Any]:
    title = _extract_title(structured_text)
    summary = _extract_summary(structured_text)
    transcript_chunk = structured_text[:NOTION_RICH_TEXT_LIMIT]
    source_name = os.getenv("NOTION_SOURCE_NAME", "").strip()
    status_name = os.getenv("NOTION_STATUS_NAME", "").strip()
    tags_raw = os.getenv("NOTION_TAGS", "").strip()

    properties: dict[str, Any] = {
        "Note": {
            "title": [
                {
                    "type": "text",
                    "text": {"content": title},
                }
            ]
        },
        "Transcript": {
            "rich_text": [
                {
                    "type": "text",
                    "text": {"content": transcript_chunk},
                }
            ]
        },
        "Summary": {
            "rich_text": [
                {
                    "type": "text",
                    "text": {"content": summary},
                }
            ]
        },
        "Recorded": {
            "date": {
                "start": _request_timestamp(),
            }
        },
    }

    if source_name:
        properties["Source"] = {"select": {"name": source_name}}
    if status_name:
        properties["Status"] = {"status": {"name": status_name}}
    if tags_raw:
        properties["Tags"] = {
            "multi_select": [{"name": tag.strip()} for tag in tags_raw.split(",") if tag.strip()]
        }
    elif database_name.startswith("private_"):
        properties["Tags"] = {"multi_select": [{"name": "Private"}]}
    elif database_name.startswith("work_"):
        properties["Tags"] = {"multi_select": [{"name": "Work"}]}

    return properties


def _request_timestamp() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def _create_legacy_page(database_name: str, raw_database_id: str, structured_text: str) -> dict[str, Any]:
    database_id = _normalize_notion_id(raw_database_id)
    payload = {
        "parent": {
            "database_id": database_id,
        },
        "properties": _build_legacy_properties(database_name, structured_text),
    }
    page = _request_json("POST", "/pages", payload, legacy=True)
    return {
        "success": True,
        "database": database_name,
        "database_id": database_id,
        "page_id": page["id"],
        "page_url": page.get("url"),
        "title": _extract_title(structured_text),
        "characters_sent": len(structured_text),
    }


def update_notion_database(database_name: Optional[str], structured_text: str) -> dict[str, Any]:
    if not database_name:
        return {"success": False, "error": "No target database selected."}

    raw_target_id = _resolve_data_source_id(database_name)
    if not raw_target_id:
        return {
            "success": False,
            "error": f"Missing Notion data source ID for {database_name}.",
        }

    normalized_target_id = _normalize_notion_id(raw_target_id)
    try:
        if _is_legacy_database_id(raw_target_id):
            return _create_legacy_page(database_name, raw_target_id, structured_text)

        data_source_id = normalized_target_id
        data_source = _request_json("GET", f"/data_sources/{data_source_id}", legacy=False)
        title_property_name = _get_title_property_name(data_source)
        title = _extract_title(structured_text)
        create_payload = {
            "parent": {
                "data_source_id": data_source_id,
            },
            "properties": {
                title_property_name: {
                    "title": [
                        {
                            "type": "text",
                            "text": {
                                "content": title,
                            },
                        }
                    ]
                }
            },
        }
        page = _request_json("POST", "/pages", create_payload, legacy=False)
        page_id = page["id"]
        blocks = _paragraph_blocks_from_text(structured_text)
        if blocks:
            _append_page_children(page_id, blocks)
        return {
            "success": True,
            "database": database_name,
            "data_source_id": data_source_id,
            "page_id": page_id,
            "page_url": page.get("url"),
            "title": title,
            "characters_sent": len(structured_text),
        }
    except Exception as exc:
        return {
            "success": False,
            "database": database_name,
            "data_source_id": normalized_target_id,
            "error": str(exc),
        }
