"""Refresh the managed dashboard without changing exported source notes."""
from __future__ import annotations

import logging
import os
import re
import tempfile
from collections import Counter
from datetime import datetime
from pathlib import Path

START = '<!-- voice2note-dashboard:start -->'
END = '<!-- voice2note-dashboard:end -->'


def plain(value):
    return re.sub(r'[\r\n]+', ' ', str(value)).replace('[', '\\[').replace(']', '\\]').replace('#', '\\#')


def source_link(note, vault):
    path = Path(note['obsidian_path'] or '')
    try:
        relative = path.resolve().relative_to(vault.resolve())
    except ValueError:
        return f"Note {note['id']} (source unavailable)"
    if not path.is_file():
        return f"Note {note['id']} (source moved or unavailable)"
    target = relative.with_suffix('').as_posix()
    if any(c in target for c in '[]|#'):
        from urllib.parse import quote
        return f"[Note {note['id']}]({quote(relative.as_posix())})"
    return f"[[{target}|Note {note['id']}]]"


def refresh_dashboard(storage):
    if storage.obsidian_directory is None:
        return {'success': True, 'status': 'not_configured'}
    temporary = None
    try:
        directory = Path(storage.obsidian_directory).expanduser().resolve()
        vault = next((p for p in [directory, *directory.parents] if (p / '.obsidian').is_dir()), None)
        if vault is None:
            raise ValueError('Obsidian vault is unavailable.')
        destination = vault / 'Master_Actions_Linked.md'
        # The same SQLite lock serializes dashboard writes across app and watchers.
        with storage.connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            before = destination.read_bytes() if destination.exists() else None
            old = before.decode('utf-8-sig') if before is not None else ''
            managed = START in old and END in old
            if (START in old or END in old) and not managed:
                raise ValueError('Dashboard markers are incomplete; file left untouched.')
            if managed and (old.count(START) != 1 or old.count(END) != 1 or old.index(START) > old.index(END)):
                raise ValueError('Dashboard markers are invalid; file left untouched.')
            if old and not managed and '> [!info] Exported action snapshot' not in old:
                raise ValueError('Unrecognized dashboard; file left untouched.')
            checked = set(re.findall(r'^- \[[xX]\].*?`ACT-(\d+)`', old, re.M))
            notes = [dict(row) for row in connection.execute("SELECT id, created_at, source_filename, status, obsidian_path FROM notes WHERE obsidian_export_status='exported' ORDER BY created_at DESC, id DESC")]
            by_id = {note['id']: note for note in notes}
            tasks = [dict(row) for row in connection.execute("SELECT t.*, p.name AS project_name FROM tasks t LEFT JOIN projects p ON p.id=t.project_id JOIN notes n ON n.id=t.note_id WHERE n.obsidian_export_status='exported' ORDER BY p.name COLLATE NOCASE,t.id")]
            groups = {'next': [], 'inbox': [], 'done': [], 'dismissed': [], 'waiting_on': [], 'suggested': []}
            for task in tasks:
                status = task['status']
                if status != 'dismissed' and str(task['id']) in checked:
                    status = 'done'
                if status not in {'done', 'dismissed'} and task.get('category', 'action') != 'action':
                    status = task['category']
                groups.setdefault(status, []).append(task)
            lines = [START, '## Overview', '',
                     f"**{len(tasks)} actions** · {len(groups['next'])} next · {len(groups['inbox'])} inbox · {len(groups['done'])} completed · {len(groups['dismissed'])} dismissed · {len(groups['waiting_on'])} waiting on · {len(groups['suggested'])} suggested", '',
                     '> Automatically refreshed after Voice to Notes exports and app edits. Project names and actions come from the local app database.',
                     '> Checkmarks made here are retained on refresh, but do not write back to the app or source notes. Edit action wording and project assignments in Voice to Notes.',
                     '> Source notes remain one-time snapshots. AI-generated actions need review. Put personal notes below the managed section.', '']
            for status, title in [('next','Next'), ('inbox','Inbox'), ('waiting_on','Waiting on'), ('suggested','Suggested follow-ups'), ('done','Completed'), ('dismissed','Dismissed')]:
                lines += [f'## {title}', '']
                if status == 'suggested':
                    lines += ['Optional ideas, not agreed commitments or deadlines.', '']
                project = None
                if not groups[status]:
                    lines += ['(None.)', '']
                for task in groups[status]:
                    name = task['project_name'] or 'Unassigned'
                    if name != project:
                        lines += ['', f'### {plain(name)}', '']
                        project = name
                    note = by_id[task['note_id']]
                    review = ' · unreviewed' if note['status'] == 'review' else ''
                    prefix = '- ' if status == 'dismissed' else f"- [{'x' if status == 'done' else ' '}] "
                    lines += [f"{prefix}{plain(task['title'])}{(' · Owner: ' + plain(task['owner'])) if task.get('owner') else ''} · `ACT-{task['id']}` · Source: {source_link(note, vault)}{review}"]
                lines += ['']
            counts = Counter(task['note_id'] for task in tasks)
            lines += ['## Latest exported notes', '']
            for note in notes[:10]:
                lines += [f"- {note['created_at'][:10]} · {source_link(note, vault)} · {counts[note['id']]} extracted action(s)"]
            lines += ['', END]
            block = '\n'.join(lines)
            if managed:
                content = old[:old.index(START)] + block + old[old.index(END) + len(END):]
            else:
                content = '---\naliases:\n  - Master Actions\ntags:\n  - actions\n  - planning\n---\n\n# Master Actions\n\n' + block + '\n\n## Personal notes\n\n'
            if before is not None and content.encode('utf-8') == before:
                return {'success': True, 'status': 'unchanged', 'actions': len(tasks)}
            if old and not managed:
                backup = vault / ('Master_Actions_Linked.before-auto-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.md')
                with backup.open('xb') as output:
                    output.write(before)
            fd, name = tempfile.mkstemp(prefix='.voice2note-dashboard-', suffix='.tmp', dir=vault)
            temporary = Path(name)
            with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as output:
                output.write(content)
                output.flush()
                os.fsync(output.fileno())
            # Do not overwrite edits made while this refresh was being prepared.
            current = destination.read_bytes() if destination.exists() else None
            if current != before:
                raise RuntimeError('Dashboard changed during refresh; retry on the next export.')
            os.replace(temporary, destination)
        return {'success': True, 'status': 'updated', 'actions': len(tasks), 'path': str(destination)}
    except Exception as exc:
        logging.getLogger(__name__).exception('Obsidian dashboard refresh failed')
        return {'success': False, 'status': 'failed', 'error': str(exc)}
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    from storage import Voice2NoteStorage
    result = refresh_dashboard(Voice2NoteStorage())
    print(result)
    raise SystemExit(0 if result['success'] else 1)
