"""Local Windows OCR for photos, screenshots and scanned pages."""
from pathlib import Path

from image_description import DescriptionError, describe_image

IMAGE_SUFFIXES = {
    ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".apng", ".webp", ".gif",
    ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif",
}
MAX_IMAGE_PIXELS = 64_000_000
MAX_TOTAL_PIXELS = 160_000_000
MAX_PAGES = 50


def _read_page(image, engine):
    from PIL import Image, ImageOps
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    image.draft("RGB", (4000, 4000))
    ImageOps.exif_transpose(image, in_place=True)
    image.thumbnail((5000, 5000))
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        gray = Image.new("L", image.size, 255)
        gray.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
    else:
        gray = image.convert("L")
    if max(gray.size) < 1200:
        gray = gray.resize((gray.width * 2, gray.height * 2))
    with DataWriter() as writer, SoftwareBitmap(
        BitmapPixelFormat.GRAY8, gray.width, gray.height
    ) as bitmap:
        writer.write_bytes(gray.tobytes())
        bitmap.copy_from_buffer(writer.detach_buffer())
        result = engine.recognize_async(bitmap).get()
        return "\n".join(line.text for line in result.lines).strip()


def extract_image_text(path: Path) -> str:
    return process_image(path, describe=False)[0]


def process_image(path: Path, *, describe: bool) -> tuple[str, str | None]:
    try:
        from PIL import Image, ImageSequence
        from pillow_heif import register_heif_opener
        from winrt.windows.media.ocr import OcrEngine
    except ImportError as exc:
        raise RuntimeError("Image reading requires Windows and the dependencies in setup.ps1.") from exc

    register_heif_opener()
    engine = OcrEngine.try_create_from_user_profile_languages()
    if engine is None:
        raise RuntimeError("Install Windows OCR language support for your preferred language.")
    pages = []
    preview = None
    total = 0
    try:
        with Image.open(path, formats=["JPEG", "PNG", "WEBP", "GIF", "BMP", "TIFF", "HEIF", "AVIF"]) as source:
            frames = ImageSequence.Iterator(source) if source.format == "TIFF" else [source]
            for index, frame in enumerate(frames):
                pixels = frame.width * frame.height
                total += pixels
                if index >= MAX_PAGES or pixels > MAX_IMAGE_PIXELS or total > MAX_TOTAL_PIXELS:
                    raise ValueError("Image too large for OCR. Resize it or split the scan into smaller files.")
                text = _read_page(frame, engine)
                if describe and index == 0:
                    preview = frame.copy()
                if text:
                    pages.append(text)
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise RuntimeError("Could not read this image. Try exporting it as PNG or JPEG.") from exc
    recognized = "\n\n".join(pages)
    if preview is not None:
        try:
            description = describe_image(preview)
        except DescriptionError as exc:
            if not recognized:
                raise
            return recognized, str(exc)
        combined = "Image description: " + description
        if recognized:
            combined += "\n\nVisible text:\n" + recognized
        return combined, None
    if not pages:
        raise ValueError("No readable text found. Try a sharper image or crop around the text.")
    return recognized, None
