import tempfile
import unittest
from email.message import EmailMessage
from pathlib import Path

from intake_processor import _html_to_text, extract_text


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


if __name__ == "__main__":
    unittest.main()
