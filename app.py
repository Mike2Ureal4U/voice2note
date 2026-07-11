from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from config import BASE_DIR
from notion_sync import NotionSyncError, sync_note_to_notion
from storage import Voice2NoteStorage


WEB_DIR = BASE_DIR / "web"
storage = Voice2NoteStorage()

app = FastAPI(title="Voice2Note Local", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.on_event("startup")
def initialize_app() -> None:
    storage.initialize()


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
    return {"success": True}


@app.post("/api/notes/{note_id}/sync-notion")
def sync_note(note_id: int) -> dict[str, Any]:
    try:
        return sync_note_to_notion(note_id, storage=storage)
    except NotionSyncError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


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
    return {"success": True}


@app.get("/api/projects")
def list_projects() -> list[dict[str, Any]]:
    return storage.list_projects()


@app.post("/api/projects")
def create_project(payload: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return storage.create_project(str(payload.get("name", "")))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
