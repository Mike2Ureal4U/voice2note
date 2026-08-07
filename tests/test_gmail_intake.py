import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from gmail_intake import ingest_raw_gmail_message, parse_subject_directives
from intake_storage import IntakeStorage
from storage import Voice2NoteStorage


class GmailIntakeTests(unittest.TestCase):
    def test_parses_category_and_tags_from_subject(self):
        title, category, tags = parse_subject_directives(
            "Quarterly receipts [category: Finance] [tags: tax, 2026]"
        )
        self.assertEqual(title, "Quarterly receipts")
        self.assertEqual(category, "Finance")
        self.assertEqual(tags, ["gmail-intake", "tax", "2026"])

    def test_ingests_only_supplied_raw_message_and_deduplicates_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "voice2note.db"
            intake_files = root / "intake"
            structured_notes = root / "notes"
            intake_storage = IntakeStorage(database)
            message = EmailMessage()
            message["Subject"] = "Client notes [tags: client, follow-up]"
            message["From"] = "person@example.com"
            message["To"] = "intake@example.com"
            message.set_content(
                "These are detailed client notes with enough information for processing."
            )
            message.add_attachment(
                b"The attachment includes a useful project reference document.",
                maintype="text",
                subtype="plain",
                filename="reference.txt",
            )

            with (
                patch("intake_processor.INTAKE_STORAGE_DIR", intake_files),
                patch("gmail_intake.save_upload") as gmail_save,
                patch("intake_processor.STRUCTURED_NOTES_DIR", structured_notes),
                patch(
                    "intake_processor.Voice2NoteStorage",
                    side_effect=lambda: Voice2NoteStorage(database),
                ),
                patch.dict("os.environ", {"VOICE2NOTE_LOCAL_AI_ENABLED": "false"}),
            ):
                from intake_processor import save_upload as real_save_upload

                gmail_save.side_effect = real_save_upload
                first = ingest_raw_gmail_message(
                    "gmail-message-1", message.as_bytes(), storage=intake_storage
                )
                second = ingest_raw_gmail_message(
                    "gmail-message-1", message.as_bytes(), storage=intake_storage
                )

            self.assertEqual(first["id"], second["id"])
            self.assertEqual(first["source_channel"], "gmail")
            self.assertEqual(first["tags"], ["client", "follow-up", "gmail-intake"])
            self.assertEqual(len(first["sources"]), 2)
            self.assertTrue(all(source["status"] == "complete" for source in first["sources"]))
            self.assertEqual(len(intake_storage.list_packages()), 1)


if __name__ == "__main__":
    unittest.main()
