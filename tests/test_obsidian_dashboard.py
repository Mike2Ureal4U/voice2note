import unittest
from pathlib import Path
from unittest.mock import patch

from tests.test_obsidian_export import ObsidianExportTests
from obsidian_dashboard import refresh_dashboard, START, END


class DashboardTests(ObsidianExportTests):
    def test_backfill_checkmarks_personal_notes_and_idempotence(self):
        page = self.vault / 'Master_Actions_Linked.md'
        original = '# Master Actions\n> [!info] Exported action snapshot\n- [x] Old text · `ACT-1`\n'
        page.write_text(original, encoding='utf-8')
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertTrue(result['obsidian_export']['dashboard']['success'])
        self.assertEqual(next(self.vault.glob('*.before-auto-*.md')).read_text(encoding='utf-8'), original)
        text = page.read_text(encoding='utf-8')
        self.assertIn('- [x] Call tomorrow', text)
        self.assertIn('### Example Project', text)
        self.assertIn('[[Voice to Notes/Notes/', text)
        page.write_text(text + 'My personal reminder\n', encoding='utf-8')
        self.transcript.source_id = 'second'
        self.storage.save_note(self.transcript, ProcessingDecision())
        updated = page.read_text(encoding='utf-8')
        self.assertIn('**2 actions**', updated)
        self.assertIn('My personal reminder', updated)
        self.assertEqual(updated.count('`ACT-1`'), 1)
        self.assertEqual(updated.count('`ACT-2`'), 1)
        self.assertEqual(refresh_dashboard(self.storage)['status'], 'unchanged')

    def test_refresh_failure_does_not_fail_export(self):
        page = self.vault / 'Master_Actions_Linked.md'
        page.write_text('Personal page: do not overwrite')
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        self.assertTrue(result['obsidian_export']['success'])
        self.assertFalse(result['obsidian_export']['dashboard']['success'])
        self.assertEqual(page.read_text(), 'Personal page: do not overwrite')

    def test_dismissed_and_done_and_missing_source(self):
        result = self.storage.save_note(self.transcript, ProcessingDecision())
        Path(result['obsidian_export']['path']).unlink()
        with self.storage.connect() as connection:
            connection.execute("UPDATE tasks SET status='dismissed'")
        self.assertTrue(refresh_dashboard(self.storage)['success'])
        text = (self.vault / 'Master_Actions_Linked.md').read_text(encoding='utf-8')
        self.assertIn('1 dismissed', text)
        self.assertIn('source moved or unavailable', text)
        self.assertNotIn('- [ ] Call tomorrow', text)

    def test_concurrent_manual_edit_is_not_overwritten(self):
        self.storage.save_note(self.transcript, ProcessingDecision())
        page = self.vault / 'Master_Actions_Linked.md'
        with self.storage.connect() as connection:
            connection.execute("UPDATE tasks SET title='Changed'")
        import obsidian_dashboard
        real_fsync = obsidian_dashboard.os.fsync
        def edit_during_write(fd):
            page.write_text(page.read_text(encoding='utf-8') + 'Concurrent edit\n', encoding='utf-8')
            return real_fsync(fd)
        with patch('obsidian_dashboard.os.fsync', side_effect=edit_during_write):
            self.assertFalse(refresh_dashboard(self.storage)['success'])
        self.assertIn('Concurrent edit', page.read_text(encoding='utf-8'))


from models import ProcessingDecision
