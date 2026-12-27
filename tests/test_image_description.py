import base64
from io import BytesIO
import json
import os
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from image_description import DescriptionError, describe_image


def response(data, status=200):
    return Mock(status=status, read=Mock(return_value=json.dumps(data).encode()))


@patch.dict(os.environ, {"OLLAMA_BASE_URL": "http://127.0.0.1:11434", "OLLAMA_VISION_MODEL": "test:4b"})
@patch("image_description.HTTPConnection")
class VisionTests(unittest.TestCase):
    def test_local_preview_and_description(self, connect):
        client = connect.return_value
        client.getresponse.side_effect = [
            response({"capabilities": ["vision"]}),
            response({"message": {"content": " A blue sky. "}}),
        ]
        photo = Image.new("RGBA", (3000, 1500), "blue")
        photo.getexif()[270] = "private metadata"
        self.assertEqual(describe_image(photo), "A blue sky.")
        path, body = client.request.call_args.args[1:3]
        self.assertEqual(path, "/api/chat")
        payload = json.loads(body)
        self.assertEqual(payload["model"], "test:4b")
        with Image.open(BytesIO(base64.b64decode(payload["messages"][0]["images"][0]))) as jpeg:
            self.assertEqual(jpeg.size, (2048, 1024))
            self.assertFalse(jpeg.getexif())

    def test_refuse_remote_endpoint(self, connect):
        with patch.dict(os.environ, {"OLLAMA_BASE_URL": "https://example.org"}):
            with self.assertRaises(DescriptionError):
                describe_image(None)
        connect.assert_not_called()

    def test_no_picture_sent_to_missing_cloud_or_text_model(self, connect):
        client = connect.return_value
        for reply in [
            response({}, 404),
            response({"capabilities": ["vision"], "remote_host": "https://example.org"}),
            response({"capabilities": ["completion"]}),
        ]:
            client.reset_mock()
            client.getresponse.return_value = reply
            with self.assertRaises(DescriptionError):
                describe_image(None)
            client.request.assert_called_once()
            self.assertEqual(client.request.call_args.args[1], "/api/show")
