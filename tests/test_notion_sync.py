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
    LESSON_REQUIRED_PROPERTIES,
    NOTE_REQUIRED_PROPERTIES,
    PROJECT_REQUIRED_PROPERTIES,
    TASK_REQUIRED_PROPERTIES,
    NotionSyncError,
    _rich_text,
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
                        project="Example Project",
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
        with self.storage.connect() as connection:
            connection.execute(
                """
                UPDATE projects
                SET notion_page_id = NULL, notion_page_url = NULL,
                    notion_sync_status = 'not_synced'
                """
            )

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def _schema(properties):
        return {
            "properties": {
                name: {"type": property_type}
                for name, property_type in properties.items()
            }
        }

    @staticmethod
    def _environment():
        return {
            "NOTION_MEETINGS_NOTES_DATA_SOURCE_ID": "notes-data-source",
            "NOTION_TASKS_DATA_SOURCE_ID": "tasks-data-source",
            "NOTION_LESSONS_DATA_SOURCE_ID": "lessons-data-source",
            "NOTION_PROJECTS_DATA_SOURCE_ID": "projects-data-source",
        }

    def _full_sync_fake(self, requests):
        schemas = {
            "notes-data-source": self._schema(NOTE_REQUIRED_PROPERTIES),
            "tasks-data-source": self._schema(TASK_REQUIRED_PROPERTIES),
            "lessons-data-source": self._schema(LESSON_REQUIRED_PROPERTIES),
            "projects-data-source": self._schema(PROJECT_REQUIRED_PROPERTIES),
        }
        page_ids = {
            "notes-data-source": "notion-note-id",
            "tasks-data-source": "notion-task-id",
            "lessons-data-source": "notion-lesson-id",
            "projects-data-source": "notion-project-id",
        }

        def fake_request(method, path, payload=None, *, legacy):
            requests.append((method, path, payload, legacy))
            if method == "GET" and path.startswith("/data_sources/"):
                return schemas[path.rsplit("/", 1)[-1]]
            if method == "GET" and path.startswith("/pages/"):
                return {"id": path.rsplit("/", 1)[-1], "archived": False}
            if path.endswith("/query"):
                return {"results": []}
            if method == "POST" and path == "/pages":
                parent_id = payload["parent"]["data_source_id"]
                page_id = page_ids[parent_id]
                return {"id": page_id, "url": f"https://notion.so/{page_id}"}
            if method == "PATCH" and path.startswith("/pages/"):
                page_id = path.rsplit("/", 1)[-1]
                return {"id": page_id, "url": f"https://notion.so/{page_id}"}
            raise AssertionError(f"Unexpected request: {method} {path}")

        return fake_request

    def test_requires_approved_note(self):
        with self.assertRaises(NotionSyncError):
            sync_note_to_notion(self.note_id, storage=self.storage)

    def test_rich_text_chunks_use_notion_utf16_limit(self):
        chunks = _rich_text("a" * 1999 + "😀" + "b")

        self.assertEqual(len(chunks), 2)
        self.assertLessEqual(
            len(chunks[0]["text"]["content"].encode("utf-16-le")) // 2,
            2000,
        )

    def test_missing_child_databases_records_partial_sync(self):
        self.storage.update_note_status(self.note_id, "approved")

        def fake_request(method, path, payload=None, *, legacy):
            if method == "GET":
                return self._schema(NOTE_REQUIRED_PROPERTIES)
            if path.endswith("/query"):
                return {"results": []}
            if method == "POST" and path == "/pages":
                return {"id": "notion-note-id", "url": "https://notion.so/note"}
            raise AssertionError(f"Unexpected request: {method} {path}")

        with (
            patch("notion_sync._request_json", side_effect=fake_request),
            patch.dict(
                "os.environ",
                {
                    "NOTION_MEETINGS_NOTES_DATA_SOURCE_ID": "notes-data-source",
                    "NOTION_TASKS_DATA_SOURCE_ID": "",
                    "NOTION_LESSONS_DATA_SOURCE_ID": "",
                    "NOTION_PROJECTS_DATA_SOURCE_ID": "",
                },
            ),
        ):
            result = sync_note_to_notion(self.note_id, storage=self.storage)

        self.assertTrue(result["partial"])
        self.assertFalse(result["success"])
        note = self.storage.get_note(self.note_id)
        self.assertEqual(note["notion_sync_status"], "partial")

    def test_syncs_note_action_lesson_and_project_relations(self):
        self.storage.update_note_status(self.note_id, "approved")
        requests = []
        with (
            patch(
                "notion_sync._request_json",
                side_effect=self._full_sync_fake(requests),
            ),
            patch.dict("os.environ", self._environment()),
        ):
            result = sync_note_to_notion(self.note_id, storage=self.storage)

        self.assertTrue(result["success"])
        self.assertFalse(result["partial"])
        self.assertEqual(result["tasks"]["synced"], 1)
        self.assertEqual(result["lessons"]["synced"], 1)
        self.assertEqual(result["projects"]["synced"], 1)

        created = {
            payload["parent"]["data_source_id"]: payload["properties"]
            for method, path, payload, _legacy in requests
            if method == "POST" and path == "/pages"
        }
        note_properties = created["notes-data-source"]
        self.assertEqual(
            note_properties["Meeting or Note"]["title"][0]["text"]["content"],
            "General Note - 260703_123",
        )
        self.assertEqual(
            note_properties["Record Type"]["select"]["name"], "Note"
        )
        self.assertEqual(
            note_properties["Source Format"]["select"]["name"], "Audio"
        )

        task_properties = created["tasks-data-source"]
        self.assertEqual(
            task_properties["Meeting or Note"]["relation"],
            [{"id": "notion-note-id"}],
        )
        self.assertEqual(
            task_properties["Project"]["relation"],
            [{"id": "notion-project-id"}],
        )
        self.assertEqual(task_properties["Status"]["select"]["name"], "Inbox")

        lesson_properties = created["lessons-data-source"]
        self.assertEqual(
            lesson_properties["Meeting or Note"]["relation"],
            [{"id": "notion-note-id"}],
        )
        self.assertEqual(lesson_properties["Project"]["relation"], [])

    def test_updates_previously_synced_note(self):
        self.storage.update_note_status(self.note_id, "approved")
        self.storage.update_note_notion_sync(
            self.note_id,
            status="synced",
            page_id="notion-note-id",
            page_url="https://notion.so/notion-note-id",
        )
        requests = []
        with (
            patch(
                "notion_sync._request_json",
                side_effect=self._full_sync_fake(requests),
            ),
            patch.dict("os.environ", self._environment()),
        ):
            result = sync_note_to_notion(self.note_id, storage=self.storage)

        self.assertEqual(result["note"]["operation"], "updated")
        self.assertTrue(
            any(
                method == "PATCH" and path == "/pages/notion-note-id"
                for method, path, _payload, _legacy in requests
            )
        )


if __name__ == "__main__":
    unittest.main()
