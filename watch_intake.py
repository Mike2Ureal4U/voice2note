from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from config import (
    INBOX_DIR,
    INTAKE_DIR,
    INTAKE_FAILED_DIR,
    INTAKE_PROCESSED_DIR,
    STATE_DIR,
    ensure_directories,
)
from helpers import logger, sha256_file
from intake_processor import (
    SUPPORTED_SUFFIXES,
    import_email_attachments,
    process_file_source,
    save_upload,
)
from intake_storage import IntakeStorage


POLL_SECONDS = 10
SETTLE_SECONDS = 5
COPY_RETRY_COUNT = 5
COPY_RETRY_SECONDS = 5
COPY_BUFFER_SIZE = 1024 * 1024
LOCK_DIR = STATE_DIR / "intake_locks"
WATCHER_LOCK_PATH = STATE_DIR / "watch_intake.pid"


def iter_intake_files() -> list[Path]:
    if not INTAKE_DIR.exists():
        return []

    files: list[Path] = []
    for path in INTAKE_DIR.iterdir():
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        files.append(path)
    return sorted(files)


def wait_until_file_is_ready(path: Path) -> None:
    previous_size = -1
    stable_passes = 0

    while stable_passes < 2:
        if not path.exists():
            raise FileNotFoundError(f"Intake file disappeared before it was ready: {path}")
        current_size = path.stat().st_size
        if current_size == previous_size and current_size > 0:
            stable_passes += 1
        else:
            stable_passes = 0
            previous_size = current_size
        time.sleep(SETTLE_SECONDS)


def make_inbox_path(source_path: Path) -> Path:
    target_path = INBOX_DIR / source_path.name
    if not target_path.exists():
        return target_path

    source_checksum = sha256_file(source_path)
    if target_path.exists() and sha256_file(target_path) == source_checksum:
        return target_path

    index = 1
    while True:
        candidate = INBOX_DIR / f"{source_path.stem}_{index}{source_path.suffix}"
        if not candidate.exists():
            return candidate
        if candidate.exists() and sha256_file(candidate) == source_checksum:
            return candidate
        index += 1


def make_archive_path(base_dir: Path, source_path: Path) -> Path:
    target_path = base_dir / source_path.name
    if not target_path.exists():
        return target_path

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    return base_dir / f"{source_path.stem}_{timestamp}{source_path.suffix}"


def get_lock_path(source_path: Path) -> Path:
    return LOCK_DIR / f"{source_path.name}.lock"


def claim_intake_file(source_path: Path) -> Path | None:
    lock_path = get_lock_path(source_path)
    try:
        fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return None

    with os.fdopen(fd, "w", encoding="utf-8") as lock_file:
        lock_file.write(str(source_path))
    return lock_path


def release_intake_file(lock_path: Path) -> None:
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return


def _pid_is_running(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def acquire_watcher_lock() -> Path | None:
    try:
        fd = os.open(WATCHER_LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            existing_pid = int(WATCHER_LOCK_PATH.read_text(encoding="utf-8").strip())
        except (FileNotFoundError, ValueError):
            existing_pid = 0

        if _pid_is_running(existing_pid):
            logger.warning(
                "Another watch_intake.py process is already running (pid=%s). Exiting.",
                existing_pid,
            )
            return None

        logger.warning("Removing stale watcher lock file: %s", WATCHER_LOCK_PATH)
        try:
            WATCHER_LOCK_PATH.unlink()
        except FileNotFoundError:
            pass
        return acquire_watcher_lock()

    with os.fdopen(fd, "w", encoding="utf-8") as lock_file:
        lock_file.write(str(os.getpid()))
    return WATCHER_LOCK_PATH


def release_watcher_lock(lock_path: Path) -> None:
    try:
        if lock_path.exists():
            contents = lock_path.read_text(encoding="utf-8").strip()
            if contents and contents != str(os.getpid()):
                return
        lock_path.unlink()
    except FileNotFoundError:
        return


def copy_file_resiliently(source_path: Path, target_path: Path) -> None:
    try:
        shutil.copy2(source_path, target_path)
        return
    except OSError as exc:
        logger.warning(
            "copy2 failed for %s -> %s, falling back to streaming copy: %s",
            source_path,
            target_path,
            exc,
        )

    with source_path.open("rb") as source_handle, target_path.open("wb") as target_handle:
        shutil.copyfileobj(source_handle, target_handle, length=COPY_BUFFER_SIZE)

    try:
        shutil.copystat(source_path, target_path)
    except OSError as exc:
        logger.warning("Unable to preserve metadata for %s: %s", source_path, exc)


def import_audio_file(source_path: Path) -> Path:
    wait_until_file_is_ready(source_path)
    target_path = make_inbox_path(source_path)
    if not target_path.exists():
        last_error: OSError | None = None
        for attempt in range(1, COPY_RETRY_COUNT + 1):
            try:
                if not source_path.exists():
                    raise FileNotFoundError(f"Intake file is no longer available: {source_path}")
                copy_file_resiliently(source_path, target_path)
                logger.info(
                    "Imported intake file %s -> %s",
                    source_path,
                    target_path,
                )
                break
            except OSError as exc:
                last_error = exc
                logger.warning(
                    "Copy attempt %s/%s failed for %s: %s",
                    attempt,
                    COPY_RETRY_COUNT,
                    source_path,
                    exc,
                )
                if target_path.exists():
                    target_path.unlink()
                if attempt < COPY_RETRY_COUNT:
                    time.sleep(COPY_RETRY_SECONDS)
        else:
            raise RuntimeError(
                f"Unable to import intake file after {COPY_RETRY_COUNT} attempts: {source_path}"
            ) from last_error
    else:
        logger.info("Intake file already exists in inbox: %s", target_path)
    return target_path


def archive_source_file(source_path: Path, success: bool) -> Path:
    archive_dir = INTAKE_PROCESSED_DIR if success else INTAKE_FAILED_DIR
    archive_path = make_archive_path(archive_dir, source_path)
    if not source_path.exists():
        raise FileNotFoundError(f"Intake file is no longer available for archiving: {source_path}")
    shutil.move(str(source_path), str(archive_path))
    logger.info("Archived intake file %s -> %s", source_path, archive_path)
    return archive_path


def process_intake_file(source_path: Path) -> bool:
    lock_path = claim_intake_file(source_path)
    if lock_path is None:
        logger.debug("Skipping already-claimed intake file: %s", source_path)
        return False

    logger.info("Processing intake file: %s", source_path)
    try:
        wait_until_file_is_ready(source_path)
        storage = IntakeStorage()
        package_id = storage.create_package(
            title=source_path.stem,
            category="Drive intake",
            tags=["drive-intake"],
            source_channel="google_drive",
        )
        with source_path.open("rb") as source_handle:
            stored_path, byte_size, checksum = save_upload(
                package_id, source_path.name, source_handle
            )
        source_id = storage.add_source(
            package_id,
            source_kind="email" if source_path.suffix.lower() == ".eml" else "file",
            original_name=source_path.name,
            display_name=source_path.name,
            stored_path=stored_path,
            mime_type="",
            checksum=checksum,
            byte_size=byte_size,
        )
        process_file_source(source_id, storage=storage)
        if stored_path.suffix.lower() == ".eml":
            import_email_attachments(package_id, source_id, stored_path, storage=storage)
        processed_source = storage.get_source(source_id)
        archive_source_file(
            source_path,
            success=bool(processed_source and processed_source["status"] == "complete"),
        )
    except FileNotFoundError:
        logger.warning("Intake file disappeared during processing: %s", source_path)
    except Exception:
        logger.exception("Intake processing failed for %s", source_path)
        if source_path.exists():
            archive_source_file(source_path, success=False)
    finally:
        release_intake_file(lock_path)
    return True


def watch_intake_folder() -> None:
    ensure_directories()
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    watcher_lock = acquire_watcher_lock()
    if watcher_lock is None:
        return

    logger.info("Watching intake folder: %s", INTAKE_DIR)
    try:
        while True:
            if INTAKE_DIR.exists():
                INTAKE_PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
                INTAKE_FAILED_DIR.mkdir(parents=True, exist_ok=True)
            intake_files = iter_intake_files()
            if not intake_files:
                time.sleep(POLL_SECONDS)
                continue

            processed_any = False
            for source_path in intake_files:
                if process_intake_file(source_path):
                    processed_any = True

            if not processed_any:
                time.sleep(POLL_SECONDS)
    finally:
        release_watcher_lock(watcher_lock)


if __name__ == "__main__":
    watch_intake_folder()
