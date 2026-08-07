import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from models import (
    ActionItem,
    NoteEnrichment,
    NoteType,
    ProcessingDecision,
    StreamType,
    TranscriptBundle,
)
from notion_sync import (
    NOTE_REQUIRED_PROPERTIES,
    TASK_REQUIRED_PROPERTIES,
    NotionSyncError,
    sync_note_to_notion,
)
from storage import Voice2NoteStorage


class NotionSyncTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage = Voice2NoteStorage(Path(self.temp_dir.name) / "voice2note.db")
        transcript = TranscriptBundle(
            raw_text="Raw transcript",
            cleaned_text="Clean transcript",
            structured_text="# General Note\n",
            source_filename="Recording 123.wav",
            source_id="260703_123",
            enrichment=NoteEnrichment(
                summary="Summary",
                lessons_learned=["Lesson one"],
                actions=[
                    ActionItem(
                        title="Email recruiter",
                        project="Job Search",
                        confidence=0.9,
                    )
                ],
            ),
        )
        decision = ProcessingDecision(
            note_type=NoteType.GENERAL,
            stream_type=StreamType.PRIVATE,
        )
        self.note_id = self.storage.save_note(transcript, decision)["note_id"]

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def _schema():
        return {
            "properties": {
                name: {"type": property_type}
                for name, property_type in NOTE_REQUIRED_PROPERTIES.items()
            }
        }

    def test_requires_approved_note(self):
        with self.assertRaises(NotionSyncError):
            sync_note_to_notion(self.note_id, storage=self.storage)

    def test_creates_note_and_records_sync_metadata(self):
        self.storage.update_note_status(self.note_id, "approved")
        requests = []

        def fake_request(method, path, payload=None, *, legacy):
            requests.append((method, path, payload, legacy))
            if method == "GET":
                return self._schema()
            if path.endswith("/query"):
                return {"results": []}
            if method == "POST" and path == "/pages":
                return {
                    "id": "notion-note-id",
                    "url": "https://notion.so/notion-note-id",
                }
            raise AssertionError(f"Unexpected request: {method} {path}")

        with (
            patch("notion_sync._request_json", side_effect=fake_request),
            patch.dict("os.environ", {"NOTION_TASKS_DATA_SOURCE_ID": ""}),
        ):
            result = sync_note_to_notion(self.note_id, storage=self.storage)

        self.assertTrue(result["success"])
        self.assertEqual(result["note"]["operation"], "created")
        self.assertFalse(result["tasks"]["configured"])
        note = self.storage.get_note(self.note_id)
        self.assertEqual(note["notion_sync_status"], "synced")
        self.assertEqual(note["notion_page_id"], "notion-note-id")

        create_payload = next(
            payload
            for method, path, payload, _legacy in requests
            if method == "POST" and path == "/pages"
        )
        properties = create_payload["properties"]
        self.assertIn("Lesson one", properties["Lessons learned"]["rich_text"][0]["text"]["content"])
        self.assertIn("Email recruiter", properties["Actions"]["rich_text"][0]["text"]["content"])

    def test_updates_previously_synced_note(self):
        self.storage.update_note_status(self.note_id, "approved")
        self.storage.update_note_notion_sync(
            self.note_id,
            status="synced",
            page_id="notion-note-id",
            page_url="https://notion.so/notion-note-id",
        )

        def fake_request(method, path, payload=None, *, legacy):
            if method == "GET":
                return self._schema()
            if method == "PATCH" and path == "/pages/notion-note-id":
                return {
                    "id": "notion-note-id",
                    "url": "https://notion.so/notion-note-id",
                }
            raise AssertionError(f"Unexpected request: {method} {path}")

        with (
            patch("notion_sync._request_json", side_effect=fake_request),
            patch.dict("os.environ", {"NOTION_TASKS_DATA_SOURCE_ID": ""}),
        ):
            result = sync_note_to_notion(self.note_id, storage=self.storage)

        self.assertEqual(result["note"]["operation"], "updated")

    def test_syncs_action_fields_and_voice_note_relation(self):
        self.storage.update_note_status(self.note_id, "approved")
        requests = []

        def fake_request(method, path, payload=None, *, legacy):
            requests.append((method, path, payload, legacy))
            if method == "GET" and path.endswith("/tasks-data-source"):
                return {
                    "properties": {
                        name: {"type": property_type}
                        for name, property_type in TASK_REQUIRED_PROPERTIES.items()
                    }
                }
            if method == "GET":
                return self._schema()
            if path.endswith("/query"):
                return {"results": []}
            if method == "POST" and path == "/pages":
                parent_id = payload["parent"]["data_source_id"]
                if parent_id == "tasks-data-source":
                    return {"id": "notion-task-id", "url": "https://notion.so/task"}
                return {"id": "notion-note-id", "url": "https://notion.so/note"}
            raise AssertionError(f"Unexpected request: {method} {path}")

        with (
            patch("notion_sync._request_json", side_effect=fake_request),
            patch.dict(
                "os.environ",
                {"NOTION_TASKS_DATA_SOURCE_ID": "tasks-data-source"},
            ),
        ):
            result = sync_note_to_notion(self.note_id, storage=self.storage)

        self.assertTrue(result["tasks"]["configured"])
        self.assertEqual(result["tasks"]["synced"], 1)
        task_payload = next(
            payload
            for method, path, payload, _legacy in requests
            if method == "POST"
            and path == "/pages"
            and payload["parent"]["data_source_id"] == "tasks-data-source"
        )
        properties = task_payload["properties"]
        self.assertEqual(properties["Action"]["title"][0]["text"]["content"], "Email recruiter")
        self.assertEqual(properties["Status"]["status"]["name"], "Inbox")
        self.assertEqual(properties["Source"]["rich_text"][0]["text"]["content"], "Recording 123.wav")
        self.assertEqual(properties["Confidence"]["number"], 0.9)
        self.assertIn("start", properties["Recorded"]["date"])
        self.assertEqual(properties["Voice Note"]["relation"], [{"id": "notion-note-id"}])
        self.assertEqual(properties["Project Name"]["rich_text"][0]["text"]["content"], "Job Search")


if __name__ == "__main__":
    unittest.main()
