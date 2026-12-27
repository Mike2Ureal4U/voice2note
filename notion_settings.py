"""Optional local configuration for the legacy Notion tools."""
import json
import os

from config import BASE_DIR


def read_settings():
    path = BASE_DIR / "notion.local.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def notion_id(key):
    return os.getenv("NOTION_" + key, "").strip() or read_settings().get(key, "")
