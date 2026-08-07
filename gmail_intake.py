from __future__ import annotations

import argparse
import base64
import io
import os
import re
import time
from email import policy
from email.parser import BytesParser
from pathlib import Path
from typing import Any, Optional

from config import GMAIL_CREDENTIALS_PATH, GMAIL_TOKEN_PATH, ensure_directories
from helpers import logger
from intake_processor import import_email_attachments, process_file_source, save_upload
from intake_storage import IntakeStorage, normalize_tags


GMAIL_SCOPES = ["https://www.googleapis.com/auth/gmail.modify"]
DEFAULT_INTAKE_QUERY = "label:Voice2Note -label:Voice2Note/Processed"
DEFAULT_PROCESSED_LABEL = "Voice2Note/Processed"
DIRECTIVE_PATTERN = re.compile(r"\[(tags?|category)\s*:\s*([^\]]+)\]", re.IGNORECASE)


class GmailIntakeError(RuntimeError):
    pass


def _load_google_dependencies():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise GmailIntakeError(
            "Gmail support is not installed. Install the project requirements."
        ) from exc
    return Request, Credentials, InstalledAppFlow, build


def gmail_credentials(*, interactive: bool) -> Any:
    Request, Credentials, InstalledAppFlow, _build = _load_google_dependencies()
    credentials = None
    if GMAIL_TOKEN_PATH.exists():
        credentials = Credentials.from_authorized_user_file(
            str(GMAIL_TOKEN_PATH), GMAIL_SCOPES
        )
    if credentials and credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
    if not credentials or not credentials.valid:
        if not interactive:
            raise GmailIntakeError(
                "Gmail is not authorized. Run: python gmail_intake.py --authorize"
            )
        if not GMAIL_CREDENTIALS_PATH.exists():
            raise GmailIntakeError(
                f"Gmail OAuth credentials not found: {GMAIL_CREDENTIALS_PATH}"
            )
        flow = InstalledAppFlow.from_client_secrets_file(
            str(GMAIL_CREDENTIALS_PATH), GMAIL_SCOPES
        )
        credentials = flow.run_local_server(port=0)
    ensure_directories()
    GMAIL_TOKEN_PATH.write_text(credentials.to_json(), encoding="utf-8")
    return credentials


def gmail_service(*, interactive: bool = False) -> Any:
    _Request, _Credentials, _InstalledAppFlow, build = _load_google_dependencies()
    return build("gmail", "v1", credentials=gmail_credentials(interactive=interactive))


def ensure_label(service: Any, name: str) -> str:
    labels = service.users().labels().list(userId="me").execute().get("labels", [])
    for label in labels:
        if label.get("name", "").casefold() == name.casefold():
            return str(label["id"])
    created = (
        service.users()
        .labels()
        .create(
            userId="me",
            body={
                "name": name,
                "messageListVisibility": "show",
                "labelListVisibility": "labelShow",
            },
        )
        .execute()
    )
    return str(created["id"])


def parse_subject_directives(subject: str) -> tuple[str, str, list[str]]:
    category = "Email"
    tags = ["gmail-intake"]
    for directive, raw_value in DIRECTIVE_PATTERN.findall(subject):
        if directive.casefold().startswith("tag"):
            tags.extend(raw_value.split(","))
        else:
            category = raw_value.strip() or category
    clean_subject = DIRECTIVE_PATTERN.sub("", subject)
    clean_subject = " ".join(clean_subject.split()).strip(" -") or "Email intake"
    return clean_subject, category, normalize_tags(tags)


def _message_metadata(raw_message: bytes) -> dict[str, str]:
    message = BytesParser(policy=policy.default).parsebytes(raw_message)
    return {
        "subject": str(message.get("subject", "")),
        "from": str(message.get("from", "")),
        "to": str(message.get("to", "")),
        "date": str(message.get("date", "")),
        "message_id": str(message.get("message-id", "")),
    }


def ingest_raw_gmail_message(
    gmail_message_id: str,
    raw_message: bytes,
    *,
    storage: Optional[IntakeStorage] = None,
) -> dict[str, Any]:
    storage = storage or IntakeStorage()
    existing = storage.find_source_by_external_id("gmail", gmail_message_id)
    if existing:
        package = storage.get_package(int(existing["package_id"]))
        if package is None:
            raise GmailIntakeError("Existing Gmail source has no intake package.")
        return package

    metadata = _message_metadata(raw_message)
    title, category, tags = parse_subject_directives(metadata["subject"])
    package_id = storage.create_package(
        title=title,
        category=category,
        description=f"From: {metadata['from']}\nDate: {metadata['date']}",
        tags=tags,
        source_channel="gmail",
    )
    filename = re.sub(r"[^A-Za-z0-9._ -]+", "_", title).strip(" .")[:150]
    stored_path, byte_size, checksum = save_upload(
        package_id, f"{filename or 'email'}.eml", io.BytesIO(raw_message)
    )
    source_id = storage.add_source(
        package_id,
        source_kind="gmail",
        original_name=f"{filename or 'email'}.eml",
        display_name=title,
        stored_path=stored_path,
        external_id=gmail_message_id,
        mime_type="message/rfc822",
        checksum=checksum,
        byte_size=byte_size,
        metadata=metadata,
    )
    process_file_source(source_id, storage=storage)
    import_email_attachments(
        package_id,
        source_id,
        stored_path,
        storage=storage,
        external_id_prefix=gmail_message_id,
    )
    return storage.get_package(package_id) or {"id": package_id}


def _decode_raw_message(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def collect_once(
    *, service: Any = None, storage: Optional[IntakeStorage] = None, max_messages: int = 25
) -> dict[str, int]:
    service = service or gmail_service()
    storage = storage or IntakeStorage()
    query = os.getenv("GMAIL_INTAKE_QUERY", DEFAULT_INTAKE_QUERY).strip()
    processed_label_name = os.getenv(
        "GMAIL_PROCESSED_LABEL", DEFAULT_PROCESSED_LABEL
    ).strip()
    processed_label_id = ensure_label(service, processed_label_name)
    response = (
        service.users()
        .messages()
        .list(userId="me", q=query, maxResults=min(max(max_messages, 1), 100))
        .execute()
    )
    message_refs = response.get("messages", [])
    counts = {"found": len(message_refs), "processed": 0, "skipped": 0, "failed": 0}
    for message_ref in message_refs:
        message_id = str(message_ref["id"])
        try:
            if storage.find_source_by_external_id("gmail", message_id):
                counts["skipped"] += 1
            else:
                payload = (
                    service.users()
                    .messages()
                    .get(userId="me", id=message_id, format="raw")
                    .execute()
                )
                ingest_raw_gmail_message(
                    message_id, _decode_raw_message(str(payload["raw"])), storage=storage
                )
                counts["processed"] += 1
            service.users().messages().modify(
                userId="me",
                id=message_id,
                body={"addLabelIds": [processed_label_id]},
            ).execute()
        except Exception:
            counts["failed"] += 1
            logger.exception("Gmail intake failed for one message; it will remain retryable.")
    return counts


def watch_gmail() -> None:
    poll_seconds = max(int(os.getenv("GMAIL_POLL_SECONDS", "60")), 15)
    service = gmail_service()
    logger.info(
        "Watching Gmail with query: %s",
        os.getenv("GMAIL_INTAKE_QUERY", DEFAULT_INTAKE_QUERY),
    )
    while True:
        counts = collect_once(service=service)
        if counts["found"]:
            logger.info("Gmail intake result: %s", counts)
        time.sleep(poll_seconds)


def main() -> None:
    parser = argparse.ArgumentParser(description="Ad-hoc Gmail intake for Voice2Note")
    parser.add_argument("--authorize", action="store_true", help="Authorize Gmail access")
    parser.add_argument("--once", action="store_true", help="Collect matching messages once")
    args = parser.parse_args()
    if args.authorize:
        service = gmail_service(interactive=True)
        ensure_label(service, os.getenv("GMAIL_PROCESSED_LABEL", DEFAULT_PROCESSED_LABEL))
        ensure_label(service, "Voice2Note")
        print("Gmail authorization complete. Labels are ready.")
    elif args.once:
        print(collect_once())
    else:
        watch_gmail()


if __name__ == "__main__":
    main()
