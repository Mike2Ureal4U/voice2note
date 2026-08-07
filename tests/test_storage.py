import tempfile
import unittest
from pathlib import Path

from models import (
    ActionItem,
    NoteEnrichment,
    NoteType,
    ProcessingDecision,
    StreamType,
    TranscriptBundle,
)
from storage import Voice2NoteStorage


class Voice2NoteStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage = Voice2NoteStorage(Path(self.temp_dir.name) / "voice2note.db")
        self.transcript = TranscriptBundle(
            raw_text="Raw transcript",
            cleaned_text="Clean transcript",
            structured_text="# General Note\n",
            source_filename="Recording 123.wav",
            source_id="260628_123",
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
                provider="ollama",
                model="qwen2.5:3b",
            ),
        )
        self.decision = ProcessingDecision(
            note_type=NoteType.GENERAL,
            stream_type=StreamType.PRIVATE,
        )

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_saves_note_lessons_tasks_and_project(self):
        result = self.storage.save_note(self.transcript, self.decision)

        self.assertTrue(result["success"])
        note = self.storage.get_note(result["note_id"])
        self.assertIsNotNone(note)
        self.assertEqual(note["summary"], "Summary")
        self.assertEqual(note["lessons"][0]["text"], "Lesson one")
        self.assertEqual(note["tasks"][0]["title"], "Email recruiter")
        self.assertEqual(note["tasks"][0]["project_name"], "Job Search")
        self.assertEqual(note["notion_sync_status"], "not_synced")
        self.assertEqual(
            note["tasks"][0]["project_notion_page_id"],
            "579a242aaf3e4462894b608539d2f3dd",
        )

    def test_reprocessing_updates_note_without_duplicate_children(self):
        first = self.storage.save_note(self.transcript, self.decision)
        self.transcript.enrichment.actions[0].title = "Email recruiter tomorrow"
        second = self.storage.save_note(self.transcript, self.decision)

        self.assertEqual(first["note_id"], second["note_id"])
        self.assertEqual(len(self.storage.list_notes()), 1)
        note = self.storage.get_note(second["note_id"])
        self.assertEqual(len(note["tasks"]), 1)
        self.assertEqual(note["tasks"][0]["title"], "Email recruiter tomorrow")

    def test_updates_task_status_and_note_status(self):
        result = self.storage.save_note(self.transcript, self.decision)
        task_id = result["task_ids"][0]

        self.assertTrue(self.storage.update_task(task_id, status="done"))
        self.assertTrue(self.storage.update_note_status(result["note_id"], "approved"))

        self.assertEqual(self.storage.list_tasks()[0]["status"], "done")
        self.assertEqual(self.storage.list_tasks()[0]["note_summary"], "Summary")
        self.assertEqual(self.storage.list_tasks()[0]["note_id"], result["note_id"])
        self.assertEqual(self.storage.get_note(result["note_id"])["status"], "approved")

    def test_records_notion_sync_metadata(self):
        result = self.storage.save_note(self.transcript, self.decision)

        self.storage.update_note_notion_sync(
            result["note_id"],
            status="synced",
            page_id="notion-note-id",
            page_url="https://notion.so/notion-note-id",
        )
        self.storage.update_task_notion_sync(
            result["task_ids"][0],
            status="synced",
            page_id="notion-task-id",
            page_url="https://notion.so/notion-task-id",
        )

        note = self.storage.get_note(result["note_id"])
        self.assertEqual(note["notion_sync_status"], "synced")
        self.assertEqual(note["notion_page_id"], "notion-note-id")
        self.assertEqual(note["tasks"][0]["notion_sync_status"], "synced")
        self.assertEqual(note["tasks"][0]["notion_page_id"], "notion-task-id")

    def test_edits_note_content_and_reconciles_lessons_and_tasks(self):
        result = self.storage.save_note(self.transcript, self.decision)
        note = self.storage.get_note(result["note_id"])
        original_task_id = note["tasks"][0]["id"]

        updated = self.storage.update_note_content(
            result["note_id"],
            summary="Updated summary",
            cleaned_transcript="Corrected transcript",
            lessons=[{"text": "Replacement lesson"}],
            tasks=[
                {
                    "title": "New manual task",
                    "status": "next",
                    "project_id": note["tasks"][0]["project_id"],
                }
            ],
        )

        self.assertTrue(updated)
        note = self.storage.get_note(result["note_id"])
        self.assertEqual(note["summary"], "Updated summary")
        self.assertEqual(note["cleaned_transcript"], "Corrected transcript")
        self.assertEqual([lesson["text"] for lesson in note["lessons"]], ["Replacement lesson"])
        active_tasks = [task for task in note["tasks"] if task["status"] != "dismissed"]
        self.assertEqual(len(active_tasks), 1)
        self.assertEqual(active_tasks[0]["title"], "New manual task")
        self.assertEqual(active_tasks[0]["confidence"], 1.0)
        dismissed_task = next(task for task in note["tasks"] if task["id"] == original_task_id)
        self.assertEqual(dismissed_task["status"], "dismissed")
        self.assertEqual(self.storage.list_notes()[0]["task_count"], 1)


if __name__ == "__main__":
    unittest.main()
