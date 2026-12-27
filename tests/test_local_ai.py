import unittest

from local_ai import LocalAIError, parse_enrichment_response
from models import ActionItem, NoteEnrichment, NoteType
from notes import structure_note


class ParseEnrichmentResponseTests(unittest.TestCase):
    def test_parses_and_normalizes_structured_response(self):
        result = parse_enrichment_response(
            """
            {
              "summary": "Discussed the example project.",
              "lessons_learned": ["Follow up promptly.", ""],
              "actions": [
                {
                  "title": "Email the recruiter",
                  "project": " Example Project ",
                  "confidence": 1.4
                },
                {
                  "title": "  ",
                  "project": null,
                  "confidence": 0.5
                }
              ]
            }
            """,
            model="test-model",
        )

        self.assertEqual(result.summary, "Discussed the example project.")
        self.assertEqual(result.lessons_learned, ["Follow up promptly."])
        self.assertEqual(len(result.actions), 1)
        self.assertEqual(result.actions[0].title, "Email the recruiter")
        self.assertEqual(result.actions[0].project, "Example Project")
        self.assertEqual(result.actions[0].confidence, 1.0)
        self.assertEqual(result.provider, "ollama")
        self.assertEqual(result.model, "test-model")

    def test_rejects_invalid_json(self):
        with self.assertRaises(LocalAIError):
            parse_enrichment_response("not json", model="test-model")


class StructuredNoteTests(unittest.TestCase):
    def test_includes_enrichment_sections_and_parseable_actions(self):
        enrichment = NoteEnrichment(
            summary="A short summary.",
            lessons_learned=["A useful lesson."],
            actions=[
                ActionItem(
                    title="Email the recruiter",
                    project="Example Project",
                    confidence=0.95,
                ),
                ActionItem(
                    title="Buy milk",
                    confidence=0.8,
                ),
            ],
            provider="ollama",
            model="test-model",
        )

        note = structure_note(
            "Original transcript.",
            NoteType.GENERAL,
            source_filename="Recording 123.wav",
            source_id="260628_123",
            enrichment=enrichment,
        )

        self.assertIn("## Summary\n\nA short summary.", note)
        self.assertIn("## Lessons Learned\n\n- A useful lesson.", note)
        self.assertIn("[ ] (Example Project) Email the recruiter", note)
        self.assertIn("[ ] Buy milk", note)


if __name__ == "__main__":
    unittest.main()
