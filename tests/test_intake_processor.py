import tempfile
import unittest
import json
from email.message import EmailMessage
from pathlib import Path
from unittest.mock import patch

from intake_processor import (
    _extract_chatgpt_shared_conversation,
    _html_to_text,
    _text_url_pointer,
    extract_text,
    process_file_source,
)
from intake_storage import IntakeStorage


class IntakeProcessorTests(unittest.TestCase):
    def test_extracts_html_without_script_content(self):
        text = _html_to_text("<h1>Title</h1><script>ignore me</script><p>Useful body</p>")
        self.assertIn("Title", text)
        self.assertIn("Useful body", text)
        self.assertNotIn("ignore me", text)

    def test_extracts_saved_email_body_and_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "message.eml"
            message = EmailMessage()
            message["Subject"] = "Project update"
            message["From"] = "sender@example.com"
            message["To"] = "receiver@example.com"
            message.set_content("The proposal is attached for review.")
            path.write_bytes(message.as_bytes())

            text = extract_text(path)

        self.assertIn("Subject: Project update", text)
        self.assertIn("sender@example.com", text)
        self.assertIn("proposal is attached", text)

    def test_recognizes_only_single_url_text_files_as_link_pointers(self):
        self.assertEqual(
            _text_url_pointer("  https://example.com/shared-note  \n"),
            "https://example.com/shared-note",
        )
        self.assertIsNone(_text_url_pointer("See https://example.com/shared-note"))
        self.assertIsNone(_text_url_pointer("https://example.com/one\nhttps://example.com/two"))

    def test_extracts_messages_from_chatgpt_share_payload(self):
        flattened = [
            {"_1": 2},
            "linear_conversation",
            [3, 16],
            {"_4": 5},
            "message",
            {"_6": 7, "_10": 11},
            "author",
            {"_8": 9},
            "role",
            "user",
            "content",
            {"_12": 13},
            "parts",
            [14],
            "I learned to test the actual linked content.",
            None,
            {"_4": 17},
            {"_6": 18, "_10": 19},
            {"_8": 20},
            {"_12": 21},
            "assistant",
            [22],
            "Please update the intake parser.",
        ]
        payload = json.dumps(flattened)
        html = (
            "<script>window.__reactRouterContext.streamController.enqueue("
            + json.dumps(payload)
            + ")</script>"
        )

        text = _extract_chatgpt_shared_conversation(html)

        self.assertEqual(
            text,
            "User:\nI learned to test the actual linked content.\n\n"
            "Assistant:\nPlease update the intake parser.",
        )

    def test_text_url_pointer_is_materialized_as_markdown_before_analysis(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            database = root / "voice2note.db"
            storage = IntakeStorage(database)
            package_id = storage.create_package(title="Shared conversation")
            pointer_path = root / "abc_https chatgpt.txt"
            pointer_path.write_text("https://example.com/shared-note\n", encoding="utf-8")
            source_id = storage.add_source(
                package_id,
                source_kind="file",
                original_name="https chatgpt.txt",
                display_name="https chatgpt.txt",
                stored_path=pointer_path,
                mime_type="text/plain",
                byte_size=pointer_path.stat().st_size,
            )

            linked_text = "I learned to verify the scope. I will send the revised plan tomorrow."
            with (
                patch(
                    "intake_processor.fetch_web_text",
                    return_value=(linked_text, "https://example.com/final"),
                ),
                patch("intake_processor._create_note_from_text", return_value=42) as create_note,
            ):
                process_file_source(source_id, storage=storage)

            source = storage.get_source(source_id)
            self.assertIsNotNone(source)
            markdown_path = Path(source["stored_path"])
            self.assertEqual(source["status"], "complete")
            self.assertEqual(source["original_name"], "https chatgpt.md")
            self.assertEqual(source["display_name"], "https chatgpt.md")
            self.assertEqual(source["mime_type"], "text/markdown")
            self.assertEqual(source["source_url"], "https://example.com/final")
            self.assertEqual(source["extracted_text"], linked_text)
            self.assertTrue(markdown_path.is_file())
            self.assertEqual(markdown_path.suffix, ".md")
            markdown = markdown_path.read_text(encoding="utf-8")
            self.assertIn("Source URL: <https://example.com/final>", markdown)
            self.assertIn(linked_text, markdown)
            create_note.assert_called_once_with(
                markdown_path, "https chatgpt.md", linked_text, source_id
            )


if __name__ == "__main__":
    unittest.main()
