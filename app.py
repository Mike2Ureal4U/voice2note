from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import BASE_DIR, INTAKE_STORAGE_DIR
from intake_processor import (
    IntakeProcessingError,
    SUPPORTED_SUFFIXES,
    import_email_attachments,
    process_file_source,
    process_url_source,
    save_upload,
)
from intake_storage import IntakeStorage
from obsidian_export import export_note
from obsidian_dashboard import refresh_dashboard
from storage import Voice2NoteStorage


WEB_DIR = BASE_DIR / "web"
storage = Voice2NoteStorage()
intake_storage = IntakeStorage()

app = FastAPI(title="Voice2Note Local", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.on_event("startup")
def initialize_app() -> None:
    storage.initialize()
    intake_storage.initialize()
    refresh_dashboard(storage)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/api/stats")
def get_stats() -> dict[str, int]:
    return storage.get_stats()


@app.get("/api/notes")
def list_notes(limit: int = 100) -> list[dict[str, Any]]:
    return storage.list_notes(limit=min(max(limit, 1), 500))


@app.get("/api/notes/{note_id}")
def get_note(note_id: int) -> dict[str, Any]:
    note = storage.get_note(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    return note


@app.patch("/api/notes/{note_id}")
def update_note(note_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        updated = storage.update_note_status(note_id, str(payload.get("status", "")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Note not found.")
    return {"success": True, "dashboard": refresh_dashboard(storage)}


@app.patch("/api/notes/{note_id}/content")
def update_note_content(note_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        updated = storage.update_note_content(
            note_id,
            summary=str(payload.get("summary", "")),
            cleaned_transcript=str(payload.get("cleaned_transcript", "")),
            lessons=list(payload.get("lessons", [])),
            tasks=list(payload.get("tasks", [])),
        )
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Note not found.")
    return {"success": True, "dashboard": refresh_dashboard(storage)}


@app.post("/api/notes/{note_id}/export-obsidian")
def export_note_to_obsidian(note_id: int) -> dict[str, Any]:
    if storage.get_note(note_id) is None:
        raise HTTPException(status_code=404, detail="Note not found.")
    result = export_note(storage, note_id)
    if not result["success"]:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@app.get("/api/tasks")
def list_tasks(status: str | None = None) -> list[dict[str, Any]]:
    return storage.list_tasks(status=status)


@app.patch("/api/tasks/{task_id}")
def update_task(task_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        updated = storage.update_task(
            task_id,
            title=payload.get("title"),
            status=payload.get("status"),
            project_id=payload.get("project_id"),
            clear_project=bool(payload.get("clear_project", False)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Task not found or no changes supplied.")
    return {"success": True, "dashboard": refresh_dashboard(storage)}


@app.get("/api/projects")
def list_projects() -> list[dict[str, Any]]:
    return storage.list_projects()


@app.post("/api/projects")
def create_project(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return storage.create_project(str(payload.get("name", "")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/intake")
def list_intake(query: str = "", limit: int = 100) -> list[dict[str, Any]]:
    return intake_storage.list_packages(query=query, limit=limit)


@app.get("/api/intake/packages/{package_id}")
def get_intake(package_id: int) -> dict[str, Any]:
    package = intake_storage.get_package(package_id)
    if package is None:
        raise HTTPException(status_code=404, detail="Intake package not found.")
    return package


@app.post("/api/intake")
def create_intake(
    title: str = Form(""),
    category: str = Form(""),
    description: str = Form(""),
    tags: str = Form(""),
    links: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    x_describe_images: bool = Header(False),
) -> dict[str, Any]:
    urls = [value.strip() for value in links.splitlines() if value.strip()]
    usable_files = [item for item in files if item.filename]
    if not usable_files and not urls:
        raise HTTPException(status_code=400, detail="Add at least one file or web link.")
    package_id = intake_storage.create_package(
        title=title or (usable_files[0].filename if usable_files else urls[0]),
        category=category,
        description=description,
        tags=tags,
        source_channel="web",
    )
    try:
        for upload in usable_files:
            suffix = Path(upload.filename or "").suffix.lower()
            try:
                stored_path, byte_size, checksum = save_upload(
                    package_id, upload.filename or "upload", upload.file
                )
            except IntakeProcessingError as exc:
                source_id = intake_storage.add_source(
                    package_id,
                    source_kind="file",
                    original_name=upload.filename or "upload",
                    display_name=upload.filename or "upload",
                    mime_type=upload.content_type or "",
                )
                intake_storage.update_source(source_id, status="failed", error=str(exc))
                continue
            if suffix not in SUPPORTED_SUFFIXES:
                source_id = intake_storage.add_source(
                    package_id,
                    source_kind="file",
                    original_name=upload.filename or "upload",
                    display_name=upload.filename or "upload",
                    stored_path=stored_path,
                    mime_type=upload.content_type or "",
                    checksum=checksum,
                    byte_size=byte_size,
                )
                intake_storage.update_source(
                    source_id, status="failed", error=f"Unsupported file type: {suffix or 'unknown'}"
                )
                continue
            source_id = intake_storage.add_source(
                package_id,
                source_kind="email" if suffix == ".eml" else "file",
                original_name=upload.filename or "upload",
                display_name=upload.filename or "upload",
                stored_path=stored_path,
                mime_type=upload.content_type or "",
                checksum=checksum,
                byte_size=byte_size,
            )
            process_file_source(
                source_id, storage=intake_storage, describe_images=x_describe_images is True
            )
            if suffix == ".eml":
                import_email_attachments(
                    package_id, source_id, stored_path, storage=intake_storage
                )
        for url in urls:
            source_id = intake_storage.add_source(
                package_id,
                source_kind="url",
                original_name=url,
                display_name=url,
                source_url=url,
                mime_type="text/html",
            )
            process_url_source(source_id, storage=intake_storage)
    finally:
        for upload in usable_files:
            upload.file.close()
    return intake_storage.get_package(package_id) or {"id": package_id}


@app.patch("/api/intake/packages/{package_id}")
def update_intake(package_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    package = intake_storage.get_package(package_id)
    if package is None:
        raise HTTPException(status_code=404, detail="Intake package not found.")
    updated = intake_storage.update_package(
        package_id,
        title=str(payload.get("title", package["title"])),
        category=str(payload.get("category", package["category"])),
        description=str(payload.get("description", package["description"])),
        tags=payload.get("tags", package["tags"]),
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Intake package not found.")
    return intake_storage.get_package(package_id) or {}


@app.patch("/api/intake/sources/{source_id}")
def rename_intake_source(source_id: int, payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        updated = intake_storage.rename_source(source_id, str(payload.get("display_name", "")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not updated:
        raise HTTPException(status_code=404, detail="Intake source not found.")
    return intake_storage.get_source(source_id) or {}


@app.get("/api/intake/sources/{source_id}/download")
def download_intake_source(source_id: int) -> FileResponse:
    source = intake_storage.get_source(source_id)
    if source is None or not source.get("stored_path"):
        raise HTTPException(status_code=404, detail="Stored source file not found.")
    path = Path(source["stored_path"]).resolve()
    root = INTAKE_STORAGE_DIR.resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Stored source file not found.")
    return FileResponse(path, filename=source["original_name"] or path.name)
