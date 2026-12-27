import json
import unittest
from unittest.mock import patch, MagicMock
from local_ai import transcript_chunks, extract_note_insights, LocalAIError, SYSTEM_PROMPT
from models import ActionItem, NoteEnrichment, ProcessingDecision
from tests.test_obsidian_export import ObsidianExportTests


class LengthTests(unittest.TestCase):
    def test_every_character_covered_including_unicode_and_long_sentences(self):
        text = ('Start. ' + '\U0001f600' * 10000 + ' End. ') * 3
        chunks = transcript_chunks(text)
        self.assertEqual(''.join(chunks), text)
        self.assertTrue(all(len(c.encode('utf-8')) <= 12000 for c in chunks))
        self.assertLess(len(SYSTEM_PROMPT.encode('utf-8')) + 12000 + 4096 + 512, 32768)

    def test_explicit_context_and_merged_chunks(self):
        response = {'message': {'content': json.dumps({'summary':'Summary', 'lessons_learned':[], 'actions':[{'title':'Await recruiter reply','category':'waiting_on','owner':'Recruiter','evidence':'I will call','project':None,'confidence':.9}]})}, 'done_reason':'stop'}
        mock = MagicMock(); mock.__enter__.return_value.read.return_value=json.dumps(response).encode()
        with patch('local_ai.request.urlopen', return_value=mock) as urlopen, patch('local_ai._extract_followups', return_value=[ActionItem(title='Await recruiter reply',category='waiting_on')]):
            result=extract_note_insights('a' * 45000)
        self.assertEqual(urlopen.call_count, 4)
        self.assertEqual(len(result.actions), 1)
        self.assertEqual(result.actions[0].category, 'waiting_on')
        for call in urlopen.call_args_list:
            options=json.loads(call.args[0].data)['options']
            self.assertEqual(options['num_ctx'], 32768)
            self.assertEqual(options['num_predict'], 4096)

    def test_truncated_generation_fails(self):
        mock=MagicMock(); mock.__enter__.return_value.read.return_value=b'{"done_reason":"length"}'
        with patch('local_ai.request.urlopen', return_value=mock), self.assertRaises(LocalAIError):
            extract_note_insights('Interview')

    def test_followup_lists_and_invalid_evidence(self):
        from local_ai import _extract_followups
        raw={'actions':[], 'waiting_on':[{'title':'Await call','owner':'Alex','evidence':'Alex will call','project':None,'confidence':.9}], 'suggested':[{'title':'Invented task','owner':'','evidence':'Not in transcript','project':None,'confidence':.5}]}
        analysis=MagicMock(); analysis.__enter__.return_value.read.return_value=json.dumps({'message':{'content':'Alex will call'}}).encode()
        structured=MagicMock(); structured.__enter__.return_value.read.return_value=json.dumps({'message':{'content':json.dumps(raw)}}).encode()
        warnings=[]
        with patch('local_ai.request.urlopen', side_effect=[analysis,structured]):
            items=_extract_followups('Alex will call',warnings=warnings)
        self.assertEqual(len(items),1)
        self.assertEqual(items[0].category,'waiting_on')
        self.assertEqual(len(warnings),1)


class FollowupStorageTests(ObsidianExportTests):
    def test_categories_survive_database_export_and_dashboard(self):
        self.transcript.enrichment.actions = [ActionItem(title='Send CV',category='action'),ActionItem(title='Await Alex',category='waiting_on',owner='Alex',evidence='I will call'),ActionItem(title='Consider a follow-up',category='suggested')]
        result=self.storage.save_note(self.transcript,ProcessingDecision())
        note=self.storage.get_note(result['note_id'])
        self.assertEqual([t['category'] for t in note['tasks']],['action','waiting_on','suggested'])
        from obsidian_export import render_note
        text=render_note(note,'test')
        self.assertIn('## Waiting on',text)
        self.assertIn('## Suggested follow-ups',text)
        page=(self.vault/'Master_Actions_Linked.md').read_text(encoding='utf-8')
        self.assertIn('1 waiting on',page)
        self.assertIn('1 suggested',page)
        self.assertIn('Owner: Alex',page)
