"""Extended chat-agent capabilities beyond the read-only workspace text tools.

Every capability stays inside explicitly authorized virtual namespaces:
work/... is the session-scoped writable copy under project runs/, outputs/... is
this turn's artifacts, artifacts/<turn>/... are immutable committed results.
No host shell is implied by this module; command execution lives behind a
separately validated isolation backend.
"""
import difflib
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path, PureWindowsPath

from .tools import ToolFailure, check_no_links, MAX_WRITE_BYTES, spec, STR

MAX_PATCH_CHARS = 24000
MAX_PATCH_FILES = 10
MAX_PATCH_HUNKS = 50
TRASH_LIMIT_BYTES = 64 * 1024 * 1024
WORK_ENTRY_LIMIT = 500
DELETION_ID = re.compile(r'\d{8}T\d{6}Z-[0-9a-f]{8}\Z')
META_NAME = '__meta.json'


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def valid_segments(virtual, prefix):
    """Shared work/ path validation; mirrors workspace rules, no OS paths."""
    if not isinstance(virtual, str) or not virtual.startswith(prefix) or any(
            c in virtual for c in ('\\', ':', '\x00')):
        raise ToolFailure('path_denied', f'Use {prefix}relative paths')
    relative = virtual[len(prefix):]
    parts = relative.split('/') if relative else []
    if any(not p or p in {'.', '..'} or p.endswith((' ', '.')) or PureWindowsPath(p).is_reserved() for p in parts):
        raise ToolFailure('path_denied', 'Invalid work path segment')
    return relative, parts


def resolve_work(tools, virtual, *, write=False):
    if not tools.work_root:
        raise ToolFailure('feature_unavailable', 'No session work copy is authorized for this run')
    if not tools.policy.allows_path(virtual.rstrip('/'), write=write):
        raise ToolFailure('path_denied', 'Work path is not authorized by run policy')
    relative, parts = valid_segments('work/' if virtual=='work' else virtual, 'work/')
    if relative and tools.hidden(relative):
        raise ToolFailure('path_denied', 'Private/generated/ignored names are not available in work copy')
    target = tools.work_root.joinpath(*parts) if parts else tools.work_root
    check_no_links(target)  # walks the target and every existing parent, rejecting reparse points
    if not os.path.abspath(target).casefold().startswith(os.path.abspath(tools.work_root).casefold() + os.sep) \
            and os.path.abspath(target) != os.path.abspath(tools.work_root):
        raise ToolFailure('path_denied', 'Resolved path escaped the work copy')
    if write:
        if tools.control and tools.control.requested():
            raise ToolFailure('cancelled', 'Not started: cancellation requested')
        for parent in target.parents:
            if parent == tools.work_root:
                break
            if parent.exists() and not parent.is_dir():
                raise ToolFailure('path_denied', 'Parent path is a file')
    return target


def unified_diff(before_text, after_text, from_label, to_label):
    """Bounded real diff; identical shape to artifact edits so the frontend can reuse it."""
    lines, chars, truncated = [], 0, False
    for line in difflib.unified_diff(before_text.splitlines(keepends=True), after_text.splitlines(keepends=True),
                                     fromfile=from_label, tofile=to_label, n=3, lineterm='\n'):
        value = line if line.endswith(('\n', '\r')) else line + '\n\\ No newline at end of file\n'
        if len(lines) >= 500 or chars + len(value) > 24000:
            truncated = True
            break
        lines.append(value)
        chars += len(value)
    added = removed = 0
    for tag, a, b, c, d in difflib.SequenceMatcher(None, before_text.splitlines(), after_text.splitlines(), autojunk=True).get_opcodes():
        if tag in {'replace', 'insert'}:
            added += d - c
        if tag in {'replace', 'delete'}:
            removed += b - a
    return {'unified': ''.join(lines), 'truncated': truncated, 'additions': added, 'deletions': removed}


def atomic_write(target: Path, raw: bytes):
    """Temp file in the same directory, then replace; never a partial in-place write."""
    pending = target.with_name(target.name + f'.partial-{uuid.uuid4().hex[:8]}')
    try:
        with pending.open('xb') as stream:
            stream.write(raw)
        os.replace(pending, target)
    finally:
        if pending.exists():
            try:
                pending.unlink()
            except OSError:
                pass


# ---------------------------------------------------------------- Group A: file management

def make_directory(tools, path):
    target = resolve_work(tools, path, write=True)
    if target.exists():
        raise ToolFailure('already_exists', 'Path already exists in work copy')
    if len(list(tools.work_root.rglob('*'))) >= 2000:
        raise ToolFailure('output_limit', 'Work copy has too many entries; clean up first')
    target.mkdir(parents=True)
    return {'path': path, 'created': True}


def move_path(tools, source, destination):
    if source == destination:
        raise ToolFailure('no_change', 'Source and destination are identical')
    origin = resolve_work(tools, source, write=True)
    if not origin.exists():
        raise ToolFailure('not_found', 'Source does not exist in work copy')
    target = resolve_work(tools, destination, write=True)
    if target.exists():
        raise ToolFailure('already_exists', 'Destination exists; moves never overwrite')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(origin), str(target))
    return {'source': source, 'destination': destination, 'moved': True}


def _trash_root(tools):
    if not tools.work_root or not tools.policy.allows_path('work', write=True):
        raise ToolFailure('path_denied', 'Work trash is not authorized for writing')
    folder = tools.work_root / '.trash'
    check_no_links(folder)
    folder.mkdir(exist_ok=True)
    return folder


def delete_path(tools, path):
    if path == 'work' or path == 'work/':
        raise ToolFailure('path_denied', 'The work copy root cannot be deleted')
    target = resolve_work(tools, path, write=True)
    if not target.exists():
        raise ToolFailure('not_found', 'Path does not exist in work copy')
    trash = _trash_root(tools)
    total = sum(item.stat().st_size for item in trash.rglob('*') if item.is_file())
    if total > TRASH_LIMIT_BYTES:
        raise ToolFailure('trash_full', 'Recoverable trash is full; ask the user to clean runs/chat/work trash')
    deletion_id = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()) + '-' + uuid.uuid4().hex[:8]
    keeper = trash / deletion_id
    relative = str(Path(path[len('work/'):]).as_posix()) if len(path) > len('work/') else ''
    keeper.mkdir()
    (keeper / META_NAME).write_text(json.dumps({'original': 'work/' + relative}), encoding='utf-8')
    shutil.move(str(target), str(keeper / 'payload'))
    return {'path': path, 'deletion_id': deletion_id, 'recoverable': True,
            'note': 'Moved to recoverable trash; use restore_path with this deletion_id'}


def restore_path(tools, deletion_id):
    if not isinstance(deletion_id, str) or not DELETION_ID.fullmatch(deletion_id):
        raise ToolFailure('invalid_arguments', 'Use the deletion_id returned by delete_path')
    keeper = _trash_root(tools) / deletion_id
    if not keeper.is_dir():
        raise ToolFailure('not_found', 'No such deletion in trash')
    try:
        meta = json.loads((keeper / META_NAME).read_text(encoding='utf-8'))
        original = meta['original']
    except (ValueError, KeyError, OSError):
        raise ToolFailure('file_error', 'Trash record is damaged; manual cleanup required') from None
    target = resolve_work(tools, original, write=True)
    if target.exists():
        raise ToolFailure('already_exists', 'Original location is occupied; move it aside first')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(keeper / 'payload'), str(target))
    shutil.rmtree(keeper)
    return {'path': original, 'restored': True}


def purge_trash(tools):
    trash = _trash_root(tools)
    count = sum(1 for item in trash.iterdir())
    shutil.rmtree(trash)
    trash.mkdir()
    return {'purged': count, 'note': 'Deleted items are no longer recoverable'}


# ---------------------------------------------------------------- Group A: apply_patch

HUNK_HEADER = re.compile(r'^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@')


def _parse_patch_target(line, marker):
    value = line[len(marker):].strip().rstrip('\r')
    if value == '/dev/null':
        return None
    for prefix in ('a/', 'b/'):
        if value.startswith(prefix):
            value = value[len(prefix):]
    if not value.startswith('work/'):
        raise ToolFailure('path_denied', 'apply_patch only accepts work/... targets')
    return value


def _parse_patch(patch):
    """Strict git-style unified diff; every file section must target work/."""
    if not isinstance(patch, str) or not patch.strip():
        raise ToolFailure('invalid_arguments', 'Patch text is required')
    if len(patch) > MAX_PATCH_CHARS:
        raise ToolFailure('input_limit', 'Patch exceeds bounded size')
    lines = patch.splitlines()
    files, index, hunks_total = [], 0, 0
    while index < len(lines):
        while index < len(lines) and not lines[index].startswith('--- '):
            index += 1
        if index >= len(lines):
            break
        old_label = lines[index]
        if index + 1 >= len(lines) or not lines[index + 1].startswith('+++ '):
            raise ToolFailure('invalid_arguments', '--- line must be followed by +++ line')
        new_label = lines[index + 1]
        old_path = _parse_patch_target(old_label, '--- ')
        new_path = _parse_patch_target(new_label, '+++ ')
        if old_path is None and new_path is None:
            raise ToolFailure('invalid_arguments', 'Patch deletes /dev/null')
        if new_path is None:
            raise ToolFailure('invalid_arguments', 'apply_patch does not delete files; use delete_path so the removal stays recoverable')
        path = new_path
        action = 'created' if old_path is None else 'modified'
        index += 2
        hunks = []
        while index < len(lines) and lines[index].startswith('@@'):
            match = HUNK_HEADER.match(lines[index])
            if not match:
                raise ToolFailure('invalid_arguments', 'Malformed hunk header')
            old_start = int(match.group(1))
            old_count = int(match.group(2)) if match.group(2) is not None else None
            new_count = int(match.group(4)) if match.group(4) is not None else 1
            body = []
            index += 1
            seen_old = seen_new = 0
            while index < len(lines):
                line = lines[index]
                if line.startswith('\\ No newline'):
                    body.append(line)
                    index += 1
                    continue
                # Standard diffs carry exact line counts; countless headers fall back to
                # stopping at the next file header, accepting its documented ambiguity.
                if line[:1] not in (' ', '+', '-') or (line.startswith('--- ') and old_count is None):
                    break
                if line.startswith('--- ') and old_count is not None and seen_old >= old_count and seen_new >= new_count:
                    break
                body.append(line)
                index += 1
                if line[0] == ' ':
                    seen_old += 1; seen_new += 1
                elif line[0] == '-':
                    seen_old += 1
                else:
                    seen_new += 1
                if old_count is not None and seen_old >= old_count and seen_new >= new_count:
                    break
            if len(body) > 800:
                raise ToolFailure('input_limit', 'Hunk too large')
            if old_count is not None and (seen_old < old_count or seen_new < new_count):
                raise ToolFailure('invalid_arguments', 'Hunk body is shorter than its header declares')
            hunks.append({'old_start': old_start, 'body': body})
            hunks_total += 1
            if hunks_total > MAX_PATCH_HUNKS:
                raise ToolFailure('input_limit', 'Too many hunks in one patch')
        if not hunks:
            raise ToolFailure('invalid_arguments', 'File section has no hunks')
        files.append({'path': path, 'action': action, 'hunks': hunks})
        if len(files) > MAX_PATCH_FILES:
            raise ToolFailure('input_limit', 'Patch touches too many files; split it')
    if not files:
        raise ToolFailure('invalid_arguments', 'No usable file section found; use standard unified diff with ---/+++/@@')
    return files


def _apply_hunks(current_text, file_section):
    """Apply hunks of one file; each old block must match exactly once, in order."""
    keepends = current_text.splitlines(keepends=True) if current_text is not None else []
    plain = [line.rstrip('\r\n') for line in keepends]
    suffix_start = 0
    for hunk in file_section['hunks']:
        old_block, new_block = [], []
        for raw in hunk['body']:
            if raw.startswith('\\ No newline'):
                continue
            tag, text = raw[0], raw[1:].rstrip('\r')
            if tag in (' ', '-'):
                old_block.append(text)
            if tag in (' ', '+'):
                new_block.append(text)
        if file_section['action'] == 'created':
            if old_block:
                raise ToolFailure('invalid_arguments', 'Creation hunks must contain only + lines')
            position = 0
        else:
            matches = [i for i in range(suffix_start, len(plain) - len(old_block) + 1)
                       if plain[i:i + len(old_block)] == old_block] if old_block else [min(hunk['old_start'] - 1, len(plain))]
            if len(matches) != 1:
                raise ToolFailure('patch_no_match' if not matches else 'patch_ambiguous',
                                  f"Hunk for {file_section['path']} matched {len(matches)} locations; "
                                  'read the current file and regenerate the patch with exact context')
            position = matches[0]
        plain = plain[:position] + new_block + plain[position + len(old_block):]
        suffix_start = position + len(new_block)
    newline = '\r\n' if current_text and '\r\n' in current_text and '\n' not in current_text.replace('\r\n', '') else '\n'
    if not plain:
        return ''
    return newline.join(plain) + newline


def prepare_patch(tools, patch):
    """Pure computation: parse, apply in memory, return writes + display data. No disk changes."""
    sections = _parse_patch(patch)
    writes, results = [], []
    for section in sections:
        target = resolve_work(tools, section['path'], write=True)
        created = section['action'] == 'created'
        if created and target.exists():
            raise ToolFailure('already_exists', f"{section['path']} exists; patches never overwrite for creations")
        if not created and not target.is_file():
            raise ToolFailure('not_found', f"{section['path']} is not an existing work file")
        if not created and target.suffix.lower() not in tools.work_write_suffixes:
            raise ToolFailure('output_limit', 'Only bounded UTF-8 text files can be patched')
        before_raw = b'' if created else target.read_bytes()
        if len(before_raw) > 262144:
            raise ToolFailure('input_limit', 'Patched file exceeds read limit')
        before_text = before_raw.decode('utf-8-sig')
        after_text = _apply_hunks(before_text, section)
        raw = (b'\xef\xbb\xbf' if before_raw.startswith(b'\xef\xbb\xbf') else b'') + after_text.encode('utf-8')
        if len(raw) > MAX_WRITE_BYTES:
            raise ToolFailure('output_limit', 'Patched result exceeds write limit')
        data = {'path': section['path'], 'action': 'created' if created else 'modified',
                'before_sha256': None if created else digest(before_raw),
                'bytes': len(raw), 'sha256': digest(raw),
                'diff': unified_diff(before_text, after_text, section['path'], section['path'])}
        writes.append({'target': target, 'raw': raw, 'before_raw': before_raw, 'exists_before': target.exists(),
                       'before_sha256': None if created else digest(before_raw)})
        results.append(data)
    return writes, {'files': results, 'applied': len(results)}


def apply_patch(tools, patch, *, authorize=None):
    """Prevalidate all files; an optional host gate runs before the first write."""
    writes, data = prepare_patch(tools, patch)
    if authorize is not None:
        authorize(data['files'])
    if tools.control and tools.control.requested():
        raise ToolFailure('cancelled', 'Patch not started: cancellation requested')
    attempted, created_dirs = [], []
    try:
        for write in writes:
            target = write['target']
            check_no_links(target)
            if target.exists() != write['exists_before'] or (target.exists() and digest(target.read_bytes()) != write['before_sha256']):
                raise ToolFailure('stale_file', 'Patch source changed before commit; read again')
            missing = []
            parent = target.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            target.parent.mkdir(parents=True, exist_ok=True)
            created_dirs.extend(reversed(missing))
            attempted.append(write)
            if write['exists_before']:
                atomic_write(target, write['raw'])
            else:
                with target.open('xb') as stream:
                    stream.write(write['raw'])
    except (OSError, ToolFailure) as exc:
        restored = True
        for write in reversed(attempted):
            target = write['target']
            try:
                check_no_links(target)
                current = target.read_bytes() if target.exists() else None
                original = write['before_raw'] if write['exists_before'] else None
                if current == original:
                    continue
                # Do not overwrite an external concurrent edit with an old backup.
                if current != write['raw']:
                    restored = False
                    continue
                if write['exists_before']:
                    atomic_write(target, original)
                else:
                    target.unlink()
            except (OSError, ToolFailure):
                restored = False
        for folder in reversed(created_dirs):
            try:
                folder.rmdir()
            except OSError:
                if folder.exists():
                    restored = False
        if not restored:
            raise ToolFailure('patch_partial', 'Patch commit/rollback incomplete; inspect work files before proceeding. No automatic replay') from None
        if isinstance(exc, ToolFailure):
            raise
        raise ToolFailure('file_error', 'Patch commit failed; touched files were restored. No automatic retry') from None
    return data


# ---------------------------------------------------------------- tool schemas

AGENT_SPECS = [
    spec('make_directory', 'Create a directory (parents allowed) inside the session work copy (work/...). Never touches the read-only workspace or outputs.', {'path': STR}, ['path']),
    spec('move_path', 'Move or rename inside the session work copy (work/...). Destination must not exist; moves never overwrite.', {'source': STR, 'destination': STR}, ['source', 'destination']),
    spec('delete_path', 'Move a work copy path (work/...) to recoverable trash and return a deletion_id. Workspace and outputs cannot be deleted.', {'path': STR}, ['path']),
    spec('restore_path', 'Restore a previously deleted work copy item by its deletion_id. Fails if the original location is occupied.', {'deletion_id': {'type': 'string', 'pattern': '^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$'}}, ['deletion_id']),
    spec('purge_trash', 'Permanently empty the work copy trash. Restores become impossible; only call when the user asked for cleanup.', {}, []),
    spec('apply_patch', 'Apply one standard git-style unified diff to work/ files: create new files (--- /dev/null) or modify existing ones. Context lines must match exactly once. All files are prevalidated; ordinary commit failures are rolled back when possible. Partial rollback or process death requires inspection/recovery, not automatic replay. Returns the real unified diff per file.', {'patch': {'type': 'string', 'minLength': 1, 'maxLength': 24000}}, ['patch']),
]

WORK_ONLY_TOOLS = {item['function']['name'] for item in AGENT_SPECS}


def prepare_work_edit(tools, source_path, output_path, old_text, new_text, expected_sha256):
    """In-place exact edit inside the work copy: requires this-turn read hash, single match."""
    if source_path != output_path:
        raise ToolFailure('path_denied', 'In-place work edits require identical work/ source and output path')
    target = resolve_work(tools, source_path, write=True)
    if not target.is_file():
        raise ToolFailure('not_found', 'Work file does not exist')
    if target.suffix.lower() not in tools.work_write_suffixes:
        raise ToolFailure('output_limit', 'Only bounded UTF-8 text files can be edited in the work copy')
    raw = target.read_bytes()
    if len(raw) > 262144:
        raise ToolFailure('input_limit', 'Work file exceeds edit size limit')
    source_sha = digest(raw)
    if tools.observed.get(source_path) != expected_sha256:
        raise ToolFailure('source_not_read', 'Read this exact work file in the current turn first, then use its sha256')
    if source_sha != expected_sha256:
        raise ToolFailure('stale_file', 'Work file differs from the read hash; read again before editing')
    if old_text == new_text:
        raise ToolFailure('no_change', 'Old and new text are identical')
    import codecs
    text = raw.decode('utf-8-sig')
    first = text.find(old_text)
    if first < 0:
        raise ToolFailure('edit_no_match', 'Exact old_text not found; read the relevant lines, preserve whitespace/newlines')
    if text.find(old_text, first + 1) >= 0:
        raise ToolFailure('edit_ambiguous', 'old_text matches more than once; include enough surrounding text to identify one location')
    updated = text[:first] + new_text + text[first + len(old_text):]
    after = (codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b'') + updated.encode('utf-8')
    if len(after) > MAX_WRITE_BYTES:
        raise ToolFailure('output_limit', 'Edited work file exceeds write limit')
    data = {'path': source_path, 'source_path': source_path, 'mode': 'in_place',
            'source_sha256': source_sha, 'before_sha256': source_sha,
            'bytes': len(after), 'sha256': digest(after),
            'diff': unified_diff(text, updated, source_path, source_path)}
    return after, data, target


def prepare_work_version(tools, source_path, output_path, old_text, new_text, expected_sha256):
    """Work source -> brand-new outputs/... version; the work source itself stays untouched."""
    if not (isinstance(output_path, str) and (output_path == 'outputs' or output_path.startswith('outputs/'))):
        raise ToolFailure('path_denied', 'Work sources create new outputs/... versions; pass identical work/ paths for an in-place edit')
    raw = tools.raw_text(source_path)
    source_sha = digest(raw)
    if tools.observed.get(source_path) != expected_sha256:
        raise ToolFailure('source_not_read', 'Read this exact work file in the current turn first, then use its sha256')
    if source_sha != expected_sha256:
        raise ToolFailure('stale_file', 'Work file differs from the read hash; read again before editing')
    if old_text == new_text:
        raise ToolFailure('no_change', 'Old and new text are identical')
    import codecs
    text = raw.decode('utf-8-sig')
    first = text.find(old_text)
    if first < 0:
        raise ToolFailure('edit_no_match', 'Exact old_text not found; read the relevant lines, preserve whitespace/newlines')
    if text.find(old_text, first + 1) >= 0:
        raise ToolFailure('edit_ambiguous', 'old_text matches more than once; include enough surrounding text to identify one location')
    updated = text[:first] + new_text + text[first + len(old_text):]
    after = (codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b'') + updated.encode('utf-8')
    if len(after) > MAX_WRITE_BYTES or Path(output_path).suffix.lower() not in {'.md', '.txt', '.json'}:
        raise ToolFailure('output_limit', 'New output versions must be bounded Markdown/text/JSON')
    data = {'path': output_path, 'source_path': source_path, 'mode': 'work_version',
            'source_sha256': source_sha, 'bytes': len(after), 'sha256': digest(after),
            'diff': unified_diff(text, updated, source_path, output_path)}
    return after, data, tools.resolve(output_path, write=True)


def work_write_guard(tools, target, raw):
    if len(raw) > MAX_WRITE_BYTES:
        raise ToolFailure('output_limit', 'Work file exceeds write limit')
    if target.suffix.lower() not in tools.work_write_suffixes:
        raise ToolFailure('output_limit', 'Only bounded UTF-8 text files may be written to the work copy')
    if len(list(tools.work_root.rglob('*'))) >= WORK_ENTRY_LIMIT:
        raise ToolFailure('output_limit', 'Work copy has too many entries; clean up first')

