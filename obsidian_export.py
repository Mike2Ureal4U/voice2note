from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from note_naming import topic_label


def configured_directory() -> Path | None:
    from config import BASE_DIR
    setting = os.getenv('VOICE2NOTE_OBSIDIAN_DIR', '').strip()
    if setting:
        return Path(setting)
    config = BASE_DIR / 'obsidian_export.json'
    if config.exists():
        return Path(json.loads(config.read_text(encoding='utf-8'))['directory'])
    return None


def render_note(note: dict, key: str) -> str:
    quote = lambda value: json.dumps(value, ensure_ascii=False)
    projects = sorted({item['project_name'] for item in note['tasks'] + note['lessons'] if item.get('project_name')})
    status = 'reviewed' if note['status'] == 'approved' else 'unreviewed' if note['status'] == 'review' else note['status']
    properties = {
        'type': 'voice-note', 'voice2note_id': key, 'source_id': note['source_id'],
        'created': note['created_at'], 'review_status': status,
        'projects': projects, 'tags': ['voice2note'],
        'source_filename': note['source_filename'],
    }
    frontmatter = '\n'.join(f'{name}: {quote(value)}' for name, value in properties.items())
    lines = ['---', frontmatter, '---', '', '# ' + note['source_filename'].replace('\n', ' '), '',
             '## Summary', '', note['summary'] or '(No summary generated.)', '', '## Lessons Learned', '']
    lines += ['- ' + item['text'] for item in note['lessons']] or ['(None extracted.)']
    for category, heading in [('action', 'Actions'), ('waiting_on', 'Waiting on'), ('suggested', 'Suggested follow-ups')]:
        lines += ['', '## ' + heading, '']
        if category == 'suggested':
            lines += ['Optional ideas, not agreed commitments or deadlines.', '']
        items = [item for item in note['tasks'] if item['status'] != 'dismissed' and item.get('category', 'action') == category]
        for item in items:
            lines += [f"- [{'x' if item['status'] == 'done' else ' '}] {item['title']}" +
                      (f" — {item['project_name']}" if item.get('project_name') else '') +
                      (f" · Owner: {item['owner']}" if item.get('owner') else '')]
            if item.get('evidence'):
                lines += ['  - Evidence: ' + item['evidence'].replace('\n', ' ')]
        if not items:
            lines += ['(None extracted.)']
    lines += ['', '## Transcript', '', note['cleaned_transcript']]
    if note['issues']:
        lines += ['', '## Processing Notes', ''] + ['- ' + issue for issue in note['issues']]
    lines += ['', '> Exported once from Voice to Notes. Review status reflects the time of export; later app changes do not update this file.', '']
    return '\n'.join(lines)


def _export_note(storage, note_id: int) -> dict:
    note = storage.get_note(note_id)
    if note is None:
        return {'success': False, 'status': 'failed', 'error': 'Note not found.'}
    directory = storage.obsidian_directory
    if directory is None:
        return {'success': False, 'status': 'not_exported', 'error': 'Obsidian export directory is not configured.'}
    temp_path = None
    try:
        # Serialize exports, including requests from separate app/watcher processes.
        with storage.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            current = connection.execute('SELECT obsidian_export_status, obsidian_path FROM notes WHERE id=?', (note_id,)).fetchone()
            if current['obsidian_export_status'] == 'exported':
                return {'success': True, 'status': 'exported', 'path': current['obsidian_path'], 'already_exported': True}
            directory = Path(directory).expanduser()
            if not directory.is_absolute():
                raise ValueError('Obsidian export directory must be an absolute path.')
            # Never silently recreate a missing/unmounted vault.
            if not any((parent / '.obsidian').is_dir() for parent in [directory, *directory.parents]):
                raise ValueError('Obsidian vault is unavailable: no .obsidian folder found.')
            directory.mkdir(parents=True, exist_ok=True)
            key = hashlib.sha256(note['source_id'].encode('utf-8')).hexdigest()
            label = topic_label(note.get('topic_label', ''), note['summary'] or note['cleaned_transcript'])
            destination = directory / f"{note['created_at'][:10]} {label} - {key[:20]}.md"
            content = render_note(note, key)
            fd, temp_name = tempfile.mkstemp(prefix='.voice2note-', suffix='.tmp', dir=directory)
            temp_path = Path(temp_name)
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            # Atomic publish without replacement. Existing Markdown is never opened for writing.
            os.link(temp_path, destination)
            connection.execute('UPDATE notes SET obsidian_export_status=?, obsidian_path=?, obsidian_exported_at=?, obsidian_export_error=NULL WHERE id=?',
                               ('exported', str(destination), datetime.now(timezone.utc).isoformat(), note_id))
        return {'success': True, 'status': 'exported', 'path': str(destination), 'already_exported': False}
    except Exception as exc:
        message = 'A file already exists at the export destination; it was left untouched.' if isinstance(exc, FileExistsError) else str(exc)
        with storage.connect() as connection:
            connection.execute("UPDATE notes SET obsidian_export_status='failed', obsidian_export_error=? WHERE id=? AND obsidian_export_status != 'exported'", (message, note_id))
        return {'success': False, 'status': 'failed', 'error': message}
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


def export_note(storage, note_id: int) -> dict:
    result = _export_note(storage, note_id)
    from obsidian_dashboard import refresh_dashboard
    result['dashboard'] = refresh_dashboard(storage)
    return result
