from __future__ import annotations

import email
import hashlib
import html
import ipaddress
import json
import mimetypes
import re
import socket
import ssl
import uuid
from email import policy
from email.message import Message
from html.parser import HTMLParser
from pathlib import Path
from typing import BinaryIO, Optional
from urllib import error, parse, request

from config import INTAKE_STORAGE_DIR, STRUCTURED_NOTES_DIR, ensure_directories
from helpers import sha256_file
from image_intake import IMAGE_SUFFIXES, extract_image_text, process_image
from intake_storage import IntakeStorage
from local_ai import LocalAIError, extract_note_insights, local_ai_enabled
from models import ProcessingDecision, TranscriptBundle
from notes import cleanup_transcript, determine_note_type, determine_stream, structure_note
from pipeline import process_audio_file
from storage import Voice2NoteStorage

try:
    import truststore
except ImportError:
    truststore = None


MEDIA_SUFFIXES = {".mp3", ".wav", ".m4a", ".mp4", ".aac", ".mov", ".mpeg", ".mpg"}
TEXT_SUFFIXES = {".txt", ".md", ".csv", ".json", ".log", ".rtf"}
DOCUMENT_SUFFIXES = {".pdf", ".docx", ".html", ".htm", ".eml"} | TEXT_SUFFIXES
SUPPORTED_SUFFIXES = MEDIA_SUFFIXES | DOCUMENT_SUFFIXES | IMAGE_SUFFIXES
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
MAX_WEB_BYTES = 20 * 1024 * 1024


class IntakeProcessingError(RuntimeError):
    pass


def _web_ssl_context() -> ssl.SSLContext:
    if truststore is not None:
        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    return ssl.create_default_context()


class _HTMLTextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.ignored_depth = 0

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self.ignored_depth += 1
        elif not self.ignored_depth and tag in {"p", "div", "article", "section", "li", "br", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self.ignored_depth:
            self.ignored_depth -= 1

    def handle_data(self, data: str) -> None:
        if not self.ignored_depth:
            self.parts.append(data)

    def text(self) -> str:
        value = html.unescape(" ".join(self.parts))
        return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", value)).strip()


def _safe_filename(name: str) -> str:
    leaf = Path(name or "upload").name
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "_", leaf).strip(" .")
    return cleaned[:180] or "upload"


def _source_directory(package_id: int) -> Path:
    directory = INTAKE_STORAGE_DIR / f"package_{package_id:06d}"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def save_upload(package_id: int, filename: str, stream: BinaryIO) -> tuple[Path, int, str]:
    ensure_directories()
    safe_name = _safe_filename(filename)
    target = _source_directory(package_id) / f"{uuid.uuid4().hex[:12]}_{safe_name}"
    digest = hashlib.sha256()
    total = 0
    with target.open("xb") as handle:
        while chunk := stream.read(1024 * 1024):
            total += len(chunk)
            if total > MAX_UPLOAD_BYTES:
                handle.close()
                target.unlink(missing_ok=True)
                raise IntakeProcessingError("File exceeds the 500 MB local upload limit.")
            digest.update(chunk)
            handle.write(chunk)
    return target, total, digest.hexdigest()


def _html_to_text(value: str) -> str:
    parser = _HTMLTextExtractor()
    parser.feed(value)
    return parser.text()


def _decode_flattened_json(value: str):
    """Decode the reference-table JSON used by ChatGPT shared pages."""
    table = json.loads(value)
    if not isinstance(table, list):
        raise ValueError("Expected a flattened JSON array.")
    cache: dict[int, object] = {}

    def dereference(reference):
        if isinstance(reference, bool) or not isinstance(reference, int):
            return reference
        if reference < 0:
            return None
        if reference >= len(table):
            raise ValueError("Flattened JSON reference is out of range.")
        if reference in cache:
            return cache[reference]
        item = table[reference]
        if isinstance(item, dict):
            result: dict[str, object] = {}
            cache[reference] = result
            for raw_key, raw_value in item.items():
                key = dereference(int(raw_key[1:])) if raw_key.startswith("_") else raw_key
                result[str(key)] = dereference(raw_value)
            return result
        if isinstance(item, list):
            result_list: list[object] = []
            cache[reference] = result_list
            result_list.extend(dereference(child) for child in item)
            return result_list
        cache[reference] = item
        return item

    return dereference(0)


def _find_shared_conversation(value, visited: Optional[set[int]] = None):
    visited = visited if visited is not None else set()
    if isinstance(value, (dict, list)):
        identity = id(value)
        if identity in visited:
            return None
        visited.add(identity)
    if isinstance(value, dict):
        if isinstance(value.get("linear_conversation"), list):
            return value
        for child in value.values():
            found = _find_shared_conversation(child, visited)
            if found is not None:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_shared_conversation(child, visited)
            if found is not None:
                return found
    return None


def _message_text(content) -> str:
    if not isinstance(content, dict):
        return ""
    if content.get("content_type") in {
        "model_editable_context",
        "thoughts",
        "reasoning_recap",
    }:
        return ""
    parts = content.get("parts")
    if isinstance(parts, list):
        return "\n\n".join(part.strip() for part in parts if isinstance(part, str) and part.strip())
    value = content.get("text") or content.get("content")
    return value.strip() if isinstance(value, str) else ""


def _extract_chatgpt_shared_conversation(value: str) -> str:
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", value, flags=re.IGNORECASE | re.DOTALL)
    for script in scripts:
        if "linear_conversation" not in script or "streamController.enqueue" not in script:
            continue
        for match in re.finditer(
            r"streamController\.enqueue\((\"(?:\\.|[^\"\\])*\")\)", script, flags=re.DOTALL
        ):
            try:
                payload = json.loads(match.group(1)).strip()
                conversation = _find_shared_conversation(_decode_flattened_json(payload))
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
            if not conversation:
                continue
            transcript_parts: list[str] = []
            for item in conversation["linear_conversation"]:
                message = item.get("message") if isinstance(item, dict) else None
                if not isinstance(message, dict):
                    continue
                author = message.get("author")
                role = author.get("role") if isinstance(author, dict) else None
                if role not in {"user", "assistant"}:
                    continue
                message_text = _message_text(message.get("content"))
                if message_text:
                    transcript_parts.append(f"{role.title()}:\n{message_text}")
            if transcript_parts:
                return "\n\n".join(transcript_parts)
    return ""


def _extract_pdf(path: Path) -> str:
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise IntakeProcessingError("PDF support requires pypdf. Install project requirements.") from exc
    reader = PdfReader(str(path))
    if reader.is_encrypted:
        try:
            unlocked = reader.decrypt("")
        except Exception:
            unlocked = 0
        if not unlocked:
            raise IntakeProcessingError("Password-protected PDF requires manual review.")
    return "\n\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()


def _extract_docx(path: Path) -> str:
    try:
        from docx import Document
    except ImportError as exc:
        raise IntakeProcessingError("Word support requires python-docx. Install project requirements.") from exc
    document = Document(str(path))
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(parts).strip()


def _message_body(message: Message) -> str:
    plain: list[str] = []
    rich: list[str] = []
    for part in message.walk():
        if part.get_content_disposition() == "attachment":
            continue
        content_type = part.get_content_type()
        if content_type not in {"text/plain", "text/html"}:
            continue
        try:
            value = part.get_content()
        except (LookupError, UnicodeDecodeError):
            payload = part.get_payload(decode=True) or b""
            value = payload.decode(part.get_content_charset() or "utf-8", errors="replace")
        (plain if content_type == "text/plain" else rich).append(str(value))
    body = "\n".join(plain).strip() or _html_to_text("\n".join(rich))
    headers = [
        f"Subject: {message.get('subject', '')}",
        f"From: {message.get('from', '')}",
        f"To: {message.get('to', '')}",
        f"Date: {message.get('date', '')}",
    ]
    return "\n".join(headers) + "\n\n" + body


def extract_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return extract_image_text(path)
    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix in {".html", ".htm"}:
        return _html_to_text(path.read_text(encoding="utf-8", errors="replace"))
    if suffix == ".eml":
        with path.open("rb") as email_file:
            message = email.message_from_binary_file(email_file, policy=policy.default)
        return _message_body(message)
    if suffix == ".rtf":
        value = path.read_text(encoding="utf-8", errors="replace")
        value = re.sub(r"\\'[0-9a-fA-F]{2}", " ", value)
        return re.sub(r"\\[A-Za-z]+-?\d* ?|[{}]", " ", value).strip()
    if suffix in TEXT_SUFFIXES:
        return path.read_text(encoding="utf-8", errors="replace").strip()
    raise IntakeProcessingError(f"Unsupported file type: {suffix or 'unknown'}")


def _text_url_pointer(value: str) -> Optional[str]:
    """Return a URL only when the complete text file is a single web link."""
    candidate = value.strip()
    if not candidate or any(character.isspace() for character in candidate):
        return None
    parsed = parse.urlparse(candidate)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return None
    return candidate


def _markdown_name(name: str) -> str:
    path = Path(name)
    return f"{path.stem}.md"


def _materialize_linked_markdown(
    path: Path, display_name: str, source_url: str, text: str
) -> Path:
    title = Path(display_name).stem.strip() or "Linked source"
    # Keep the fetched text verbatim below a small provenance header. Plain text is
    # valid Markdown and retaining it avoids changing quoted or action language.
    markdown = f"# {title}\n\nSource URL: <{source_url}>\n\n{text.strip()}\n"
    markdown_path = path.with_suffix(".md")
    markdown_path.write_text(markdown, encoding="utf-8")
    return markdown_path


def _create_note_from_text(path: Path, display_name: str, text: str, source_id: int) -> int:
    cleaned = cleanup_transcript(text)
    if not cleaned or (len(cleaned) < 20 and path.suffix.lower() not in IMAGE_SUFFIXES):
        raise IntakeProcessingError("No usable text was found in this source.")
    stable_id = f"intake_{source_id:08d}"
    transcript = TranscriptBundle(
        raw_text=text,
        cleaned_text=cleaned,
        source_filename=display_name,
        source_id=stable_id,
    )
    decision = ProcessingDecision()
    if local_ai_enabled():
        try:
            transcript.enrichment = extract_note_insights(cleaned)
        except LocalAIError as exc:
            decision.issues.append(f"Local AI enrichment unavailable: {exc}")
    decision.note_type = determine_note_type(cleaned)
    transcript.structured_text = structure_note(
        cleaned,
        decision.note_type,
        source_filename=display_name,
        source_id=stable_id,
        enrichment=transcript.enrichment,
    )
    STRUCTURED_NOTES_DIR.mkdir(parents=True, exist_ok=True)
    structured_path = STRUCTURED_NOTES_DIR / f"{stable_id}_structured.md"
    structured_path.write_text(transcript.structured_text, encoding="utf-8")
    transcript.structured_note_path = structured_path
    decision.ready_for_db_update = True
    decision.stream_type = determine_stream(transcript.structured_text)
    decision.database_name = "local_sqlite"
    result = Voice2NoteStorage().save_note(transcript, decision, audio_path=path)
    return int(result["note_id"])


def process_file_source(
    source_id: int, *, storage: Optional[IntakeStorage] = None, describe_images: bool = False
) -> None:
    storage = storage or IntakeStorage()
    source = storage.get_source(source_id)
    if source is None or not source.get("stored_path"):
        raise IntakeProcessingError("Intake source file is missing.")
    path = Path(source["stored_path"])
    warning = None
    try:
        if path.suffix.lower() in MEDIA_SUFFIXES:
            result = process_audio_file(
                path,
                source_filename=source["display_name"],
                source_id=f"intake_{source_id:08d}",
            )
            text = result.transcript.cleaned_text
            if not result.completed:
                issue = "; ".join(result.decision.issues) or "Media processing failed."
                raise IntakeProcessingError(issue)
            note_id = int(result.storage_result["note_id"])
        else:
            if describe_images and path.suffix.lower() in IMAGE_SUFFIXES:
                text, warning = process_image(path, describe=True)
            else:
                text = extract_text(path)
            note_path = path
            note_display_name = source["display_name"]
            link_url = _text_url_pointer(text) if path.suffix.lower() == ".txt" else None
            if link_url:
                text, final_url = fetch_web_text(link_url)
                note_path = _materialize_linked_markdown(
                    path, source["display_name"], final_url, text
                )
                note_display_name = _markdown_name(source["display_name"])
                storage.replace_source_artifact(
                    source_id,
                    stored_path=note_path,
                    original_name=_markdown_name(source["original_name"]),
                    display_name=note_display_name,
                    mime_type="text/markdown",
                    checksum=sha256_file(note_path),
                    byte_size=note_path.stat().st_size,
                    source_url=final_url,
                )
            note_id = _create_note_from_text(
                note_path, note_display_name, text, source_id
            )
        storage.update_source(
            source_id, status="complete", extracted_text=text, note_id=note_id, error=warning
        )
    except Exception as exc:
        storage.update_source(source_id, status="failed", error=str(exc))


def _validate_public_url(url: str) -> str:
    parsed = parse.urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise IntakeProcessingError("Link must be a valid HTTP or HTTPS URL.")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or 443)}
    except socket.gaierror as exc:
        raise IntakeProcessingError("Link hostname could not be resolved.") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if not ip.is_global:
            raise IntakeProcessingError("Private or local network links are not allowed.")
    return parsed.geturl()


def fetch_web_text(url: str) -> tuple[str, str]:
    safe_url = _validate_public_url(url)
    req = request.Request(safe_url, headers={"User-Agent": "Voice2Note/1.0"})
    try:
        with request.urlopen(req, timeout=20, context=_web_ssl_context()) as response:
            content_length = int(response.headers.get("Content-Length") or 0)
            if content_length > MAX_WEB_BYTES:
                raise IntakeProcessingError("Web page exceeds the 20 MB capture limit.")
            payload = response.read(MAX_WEB_BYTES + 1)
            if len(payload) > MAX_WEB_BYTES:
                raise IntakeProcessingError("Web page exceeds the 20 MB capture limit.")
            content_type = response.headers.get_content_type()
            charset = response.headers.get_content_charset() or "utf-8"
            final_url = response.geturl()
    except (error.URLError, TimeoutError, ValueError) as exc:
        raise IntakeProcessingError(f"Unable to retrieve link: {exc}") from exc
    value = payload.decode(charset, errors="replace")
    if content_type in {"text/html", "application/xhtml+xml"}:
        parsed_final_url = parse.urlparse(final_url)
        if parsed_final_url.hostname in {"chatgpt.com", "www.chatgpt.com"} and parsed_final_url.path.startswith("/share/"):
            text = _extract_chatgpt_shared_conversation(value)
            if not text:
                raise IntakeProcessingError(
                    "Unable to extract the conversation from the ChatGPT share link."
                )
        else:
            text = _html_to_text(value)
    else:
        text = value
    return text.strip(), final_url


def process_url_source(source_id: int, *, storage: Optional[IntakeStorage] = None) -> None:
    storage = storage or IntakeStorage()
    source = storage.get_source(source_id)
    if source is None or not source.get("source_url"):
        raise IntakeProcessingError("Intake source URL is missing.")
    try:
        text, final_url = fetch_web_text(source["source_url"])
        placeholder = _source_directory(int(source["package_id"])) / f"url_{source_id}.txt"
        placeholder.write_text(f"Source URL: {final_url}\n\n{text}", encoding="utf-8")
        note_id = _create_note_from_text(
            placeholder, source["display_name"] or final_url, text, source_id
        )
        storage.update_source(source_id, status="complete", extracted_text=text, note_id=note_id)
    except Exception as exc:
        storage.update_source(source_id, status="failed", error=str(exc))


def import_email_attachments(
    package_id: int,
    email_source_id: int,
    path: Path,
    *,
    storage: Optional[IntakeStorage] = None,
    external_id_prefix: Optional[str] = None,
) -> list[int]:
    storage = storage or IntakeStorage()
    with path.open("rb") as email_file:
        message = email.message_from_binary_file(email_file, policy=policy.default)
    source_ids: list[int] = []
    for index, part in enumerate(message.iter_attachments(), start=1):
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        filename = _safe_filename(part.get_filename() or f"attachment_{index}")
        suffix = Path(filename).suffix.lower()
        if suffix not in SUPPORTED_SUFFIXES:
            continue
        attachment_external_id = (
            f"{external_id_prefix}:{index}" if external_id_prefix else None
        )
        if attachment_external_id:
            existing = storage.find_source_by_external_id(
                "email_attachment", attachment_external_id
            )
            if existing:
                source_ids.append(int(existing["id"]))
                continue
        target = _source_directory(package_id) / f"{uuid.uuid4().hex[:12]}_{filename}"
        target.write_bytes(payload)
        source_id = storage.add_source(
            package_id,
            source_kind="email_attachment",
            external_id=attachment_external_id,
            original_name=filename,
            display_name=filename,
            stored_path=target,
            mime_type=part.get_content_type() or mimetypes.guess_type(filename)[0] or "",
            checksum=sha256_file(target),
            byte_size=len(payload),
            metadata={"parent_email_source_id": email_source_id},
        )
        source_ids.append(source_id)
        process_file_source(source_id, storage=storage)
    return source_ids
