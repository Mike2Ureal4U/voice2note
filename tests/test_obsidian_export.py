import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from models import TranscriptBundle, ProcessingDecision, NoteEnrichment, ActionItem
from storage import Voice2NoteStorage
from obsidian_export import export_note

class ObsidianExportTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.vault = self.root / 'vault'
        (self.vault / '.obsidian').mkdir(parents=True)
        self.destination = self.vault / 'Voice to Notes' / 'Notes'
        self.storage = Voice2NoteStorage(self.root / 'test.db', obsidian_directory=self.destination)
        self.transcript = TranscriptBundle(source_id='../../unsafe:source', source_filename='Test voice.wav',
            raw_text='Original text', cleaned_text='Clean transcript', structured_text='# Note',
            enrichment=NoteEnrichment(summary='A useful summary', lessons_learned=['A lesson'],
                actions=[ActionItem(title='Call tomorrow', project='Example Project', confidence=0.9)]))
    def tearDown(self):
        self.temp.cleanup()
    def test_export_unreviewed_and_preserve_edits_and_moves(self):
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        path = Path(result['obsidian_export']['path'])
        self.assertEqual(path.parent, self.destination)
        for expected in ['review_status: "unreviewed"', 'A useful summary', 'A lesson', '- [ ] Call tomorrow', 'Clean transcript']:
            self.assertIn(expected, path.read_text(encoding='utf-8'))
        path.write_text('My edits')
        self.transcript.enrichment.summary = 'Changed summary'
        self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertEqual(path.read_text(), 'My edits')
        path.rename(path.with_name('Renamed.md'))
        self.assertTrue(export_note(self.storage, result['note_id'])['already_exported'])
        self.assertFalse(path.exists())
        self.assertEqual(len(list(self.destination.glob('*.md'))), 1)
    def test_failure_retains_sqlite_and_retry_succeeds(self):
        with patch('obsidian_export.os.link', side_effect=PermissionError('Unavailable')):
            result = self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertTrue(result['success'])
        self.assertEqual(self.storage.get_note(result['note_id'])['obsidian_export_status'], 'failed')
        self.assertEqual(list(self.destination.glob('*.tmp')), [])
        self.assertTrue(export_note(self.storage, result['note_id'])['success'])
    def test_existing_file_never_overwritten(self):
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        path = Path(result['obsidian_export']['path'])
        path.write_text('Protected content')
        with self.storage.connect() as c:
            c.execute("UPDATE notes SET obsidian_export_status='failed'")
        self.assertFalse(export_note(self.storage, result['note_id'])['success'])
        self.assertEqual(path.read_text(), 'Protected content')
    def test_missing_vault_not_created(self):
        self.storage.obsidian_directory = self.root / 'missing' / 'Notes'
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertTrue(result['success'])
        self.assertFalse(result['obsidian_export']['success'])
        self.assertFalse((self.root / 'missing').exists())
    def test_migration(self):
        self.storage.initialize()
        with self.storage.connect() as c:
            for name in ['topic_label', 'obsidian_export_status', 'obsidian_path', 'obsidian_exported_at', 'obsidian_export_error']:
                c.execute('ALTER TABLE notes DROP COLUMN '+name)
        self.storage.initialize()
        self.assertTrue(self.storage.save_note(self.transcript, ProcessingDecision())['obsidian_export']['success'])

    def test_topic_label_persisted_and_same_topic_does_not_collide(self):
        self.transcript.enrichment.topic_label = 'circle visuals'
        first = self.storage.save_note(self.transcript, ProcessingDecision())
        first_path = Path(first['obsidian_export']['path'])
        self.assertIn(' circle visuals - ', first_path.name)
        self.assertEqual(self.storage.get_note(first['note_id'])['topic_label'], 'circle visuals')
        self.transcript.source_id = 'another-recording'
        second = self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertNotEqual(first_path, Path(second['obsidian_export']['path']))
        self.assertTrue(first_path.exists())

    def test_unsafe_label_stays_inside_vault(self):
        self.transcript.enrichment.topic_label = '../circle: visuals/extra?'
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        path = Path(result['obsidian_export']['path'])
        self.assertEqual(path.parent, self.destination)
        self.assertIn(' circle visuals - ', path.name)

    def test_no_ai_uses_content_keywords(self):
        self.transcript.enrichment = NoteEnrichment()
        self.transcript.cleaned_text = 'Python environments keep Python packages separate.'
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertIn(' python environments - ', Path(result['obsidian_export']['path']).name)
