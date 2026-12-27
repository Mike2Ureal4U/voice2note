import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from image_intake import IMAGE_SUFFIXES
from intake_processor import SUPPORTED_SUFFIXES, extract_text, process_file_source
from intake_storage import IntakeStorage
from storage import Voice2NoteStorage


class ImageIntakeTests(unittest.TestCase):
    def test_formats_match_file_picker(self):
        html = (Path(__file__).parents[1] / "web/index.html").read_text(encoding="utf-8")
        formats = html.split('accept="')[1].split('"')[0].split(",")
        self.assertTrue(IMAGE_SUFFIXES <= set(formats))
        self.assertTrue(IMAGE_SUFFIXES <= SUPPORTED_SUFFIXES)


@unittest.skipUnless(sys.platform == "win32", "Requires Windows OCR")
class WindowsImageTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image, ImageDraw, ImageFont
        from pillow_heif import register_heif_opener

        register_heif_opener()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.page = Image.new("RGB", (650, 100), "white")
        self.second = self.page.copy()
        font = ImageFont.truetype("arial.ttf", 48)
        ImageDraw.Draw(self.page).text((10, 10), "Call the office", fill="black", font=font)
        ImageDraw.Draw(self.second).text((10, 10), "Send report", fill="black", font=font)

    def test_common_formats(self):
        for suffix in sorted(IMAGE_SUFFIXES):
            with self.subTest(suffix=suffix):
                path = self.root / ("image" + suffix)
                self.page.save(path, format={".apng": "PNG", ".jpe": "JPEG"}.get(suffix))
                self.assertIn("office", extract_text(path).lower())

    def test_tiff_page_order(self):
        path = self.root / "pages.tiff"
        self.page.save(path, save_all=True, append_images=[self.second])
        text = extract_text(path).lower()
        self.assertLess(text.index("office"), text.index("report"))

    def test_blank_and_corrupt_files(self):
        path = self.root / "blank.png"
        self.page.crop((0, 0, 8, 80)).save(path)
        with self.assertRaisesRegex(ValueError, "No readable text"):
            extract_text(path)
        path.write_bytes(b"invalid image")
        with self.assertRaisesRegex(RuntimeError, "Could not read"):
            extract_text(path)

    def test_short_note_is_saved_and_searchable(self):
        path = self.root / "photo.JPG"
        self.page.save(path)
        original = path.read_bytes()
        storage = IntakeStorage(self.root / "test.db")
        notes = Voice2NoteStorage(self.root / "test.db")
        package = storage.create_package(title="Photo")
        source_id = storage.add_source(
            package, source_kind="file", original_name=path.name, stored_path=path
        )
        with (
            patch("intake_processor.STRUCTURED_NOTES_DIR", self.root),
            patch("intake_processor.local_ai_enabled", return_value=False),
            patch("intake_processor.Voice2NoteStorage", return_value=notes),
        ):
            process_file_source(source_id, storage=storage)
        source = storage.get_source(source_id)
        self.assertEqual(source["status"], "complete", source)
        self.assertEqual(notes.get_note(source["note_id"])["raw_transcript"], "Call the office")
        self.assertEqual(storage.list_packages(query="office")[0]["id"], package)
        self.assertEqual(path.read_bytes(), original)
    def test_descriptions_are_optional_and_work_without_text(self):
        from image_intake import process_image

        path = self.root / "scene.heic"
        self.page.crop((0, 0, 300, 10)).resize((300, 150)).save(path)
        with patch("image_intake.describe_image", return_value="Snowy mountain") as describe:
            with self.assertRaisesRegex(ValueError, "No readable text"):
                extract_text(path)
            describe.assert_not_called()
            text, warning = process_image(path, describe=True)
            self.assertEqual(text, "Image description: Snowy mountain")
            self.assertIsNone(warning)
            describe.assert_called_once()

    def test_description_with_text_and_failure_fallback(self):
        from image_description import DescriptionError
        from image_intake import process_image

        path = self.root / "sign.png"
        self.page.save(path)
        with patch("image_intake.describe_image", return_value="A printed reminder"):
            text, warning = process_image(path, describe=True)
            self.assertIn("A printed reminder", text)
            self.assertIn("Call the office", text)
            self.assertIsNone(warning)
        with patch("image_intake.describe_image", side_effect=DescriptionError("Offline")):
            self.assertEqual(process_image(path, describe=True), ("Call the office", "Offline"))
