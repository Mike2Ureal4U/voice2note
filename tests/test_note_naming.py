import unittest
from local_ai import parse_enrichment_response
from note_naming import topic_label


class NoteNamingTests(unittest.TestCase):
    def test_model_label_and_older_responses(self):
        for field in ['"topic_label": "circle visuals",', '']:
            result = parse_enrichment_response(
                '{' + field + '"summary":"Circle visuals illustrate circles.",'
                '"lessons_learned":[],"actions":[]}', model='test')
            self.assertEqual(result.topic_label, 'circle visuals')

    def test_limits_and_empty_input(self):
        self.assertEqual(topic_label('Python environments explained'), 'python environments')
        self.assertEqual(topic_label(None, ''), 'untitled')
        self.assertLessEqual(len(topic_label('x' * 300)), 30)
