import tempfile
import unittest
from pathlib import Path

from intake_storage import IntakeStorage


class IntakeStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage = IntakeStorage(Path(self.temp_dir.name) / "voice2note.db")

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_packages_keep_sources_tags_and_editable_names(self):
        package_id = self.storage.create_package(
            title="Tax research",
            category="Finance",
            tags="tax, 2026, Tax",
            description="Receipts and supporting notes",
        )
        source_id = self.storage.add_source(
            package_id,
            source_kind="file",
            original_name="scan001.pdf",
            display_name="March equipment receipt",
            checksum="abc123",
            byte_size=42,
        )
        self.storage.update_source(
            source_id,
            status="complete",
            extracted_text="Purchased a camera for the gallery project.",
            note_id=None,
        )

        package = self.storage.get_package(package_id)
        self.assertEqual(package["tags"], ["2026", "tax"])
        self.assertEqual(package["sources"][0]["original_name"], "scan001.pdf")
        self.assertEqual(package["sources"][0]["display_name"], "March equipment receipt")
        self.assertEqual(package["status"], "complete")
        self.assertEqual(self.storage.list_packages(query="camera")[0]["id"], package_id)

        self.assertTrue(self.storage.rename_source(source_id, "Camera purchase receipt"))
        self.assertEqual(
            self.storage.get_source(source_id)["display_name"], "Camera purchase receipt"
        )

    def test_mixed_results_mark_package_for_review(self):
        package_id = self.storage.create_package(title="Mixed package")
        first = self.storage.add_source(package_id, source_kind="file", original_name="a.txt")
        second = self.storage.add_source(package_id, source_kind="file", original_name="b.xyz")
        self.storage.update_source(first, status="complete", extracted_text="Useful content")
        self.storage.update_source(second, status="failed", error="Unsupported")

        self.assertEqual(self.storage.get_package(package_id)["status"], "needs_review")


if __name__ == "__main__":
    unittest.main()
