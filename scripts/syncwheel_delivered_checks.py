"""Read-only checks for the deferred, explicit deletion of retired worktrees."""

import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')
OPERATIONS = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge',
              'rebase-apply', 'sequencer', 'BISECT_LOG', 'NOTES_MERGE_WORKTREE')
DISPOSABLE = {'HEAD', 'gitdir', 'commondir', 'index', 'locked', 'logs', 'refs',
              'ORIG_HEAD', 'AUTO_MERGE', 'REBASE_HEAD', 'MERGE_AUTOSTASH',
              'FETCH_HEAD', 'COMMIT_EDITMSG', 'config.worktree', 'info'}
SPARSE_KEYS = {'core.sparsecheckout', 'core.sparsecheckoutcone', 'index.sparse'}


def refusal(code, detail):
    return {'code': code, 'remedy': detail}


def fingerprint(root, *, writable=False):
    """One lstat pass, without content hashing or traversing symbolic links."""
    root = Path(root)
    entries, pending, size, files = {}, [root], 0, 0
    while pending:
        path = pending.pop()
        info = path.lstat()
        entries[str(path.relative_to(root))] = [info.st_dev, info.st_ino, info.st_mode,
                                               info.st_size, info.st_mtime_ns, info.st_ctime_ns]
        if stat.S_ISDIR(info.st_mode):
            if writable and not os.access(path, os.W_OK | os.X_OK, effective_ids=True):
                raise PermissionError('unwritable directory: ' + str(path))
            with os.scandir(path) as iterator:
                pending.extend(Path(entry.path) for entry in iterator)
        else:
            files += 1
            size += info.st_size
    return {'entries': entries, 'files': files, 'bytes': size}


def fingerprint_changes(before, after, *, renamed_root=False):
    original, current = before['entries'], after['entries']
    names = sorted(name for name in original.keys() | current.keys()
                   if (original.get(name, [])[:-1] != current.get(name, [])[:-1]
                       if renamed_root and name == '.' else original.get(name) != current.get(name)))
    return {'paths': names[:10], 'total': len(names)}


def administration_hold(path, admin, git, *, retained_root):
    """Whitelist disposable administration; shared refs must retain its objects."""
    admin = Path(admin)
    common = Path(git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
    shared_locks = [common / 'packed-refs.lock', *(common / 'refs').rglob('*.lock')]
    if list(admin.glob('*.lock')) or any(lock.exists() for lock in shared_locks):
        return refusal('git_lock', 'wait for this worktree or shared ref writer to release its lock')
    for entry in sorted(admin.iterdir()):
        if entry.is_symlink():
            return refusal('administration_unknown', 'preserve administration link ' + entry.name)
        if entry.name not in DISPOSABLE and not entry.name.startswith('sharedindex.'):
            return refusal('administration_unknown', 'preserve unknown administration entry ' + entry.name)
    if any((admin / name).exists() for name in OPERATIONS):
        return refusal('operation_in_progress', 'finish or recover the Git operation before deletion')
    for directory, allowed in ((admin / 'logs', {'HEAD'}), (admin / 'info', {'sparse-checkout'})):
        if directory.exists():
            for entry in directory.iterdir():
                if entry.name not in allowed or entry.is_symlink() or not entry.is_file():
                    return refusal('administration_unknown', 'preserve administration entry ' + str(entry.relative_to(admin)))
    if (admin / 'refs').exists():
        for directory, folders, files in os.walk(admin / 'refs', followlinks=False):
            if files or any((Path(directory) / name).is_symlink() for name in folders):
                return refusal('worktree_refs', 'preserve worktree-specific refs before deletion')
    configuration = admin / 'config.worktree'
    if configuration.exists():
        result = git(path, 'config', '--file', str(configuration), '--null', '--list', check=False)
        if result.returncode:
            return refusal('worktree_configuration', 'restore readable worktree configuration')
        for entry in result.stdout.split('\0'):
            if entry and entry.split('\n', 1)[0].casefold() not in SPARSE_KEYS:
                key = entry.split('\n', 1)[0]
                return refusal('worktree_configuration', 'restore the worktree and preserve or clear configuration key ' + key)
    message = admin / 'COMMIT_EDITMSG'
    if message.exists() and message.read_text(errors='surrogateescape').strip() not in {'', git(path, 'log', '-1', '--format=%B').stdout.strip()}:
        return refusal('administration_unknown', 'COMMIT_EDITMSG does not exactly match HEAD; keep the worktree and preserve this editor message before deletion')
    refs = git(retained_root, 'for-each-ref', '--format=%(objectname)').stdout.splitlines()
    # A kept branch's reflog is outside the administration being deleted.
    for log in (common / 'logs/refs/heads').rglob('*'):
        if log.is_file() and not log.is_symlink():
            for line in log.read_text(errors='surrogateescape').splitlines():
                fields = line.split(' ', 2)
                if len(fields) == 3 and all(OID.fullmatch(value) for value in fields[:2]):
                    refs.extend(value for value in fields[:2] if set(value) != {'0'})
    refs = sorted(set(refs))
    reachable = set(git(retained_root, 'rev-list', '--objects', '--no-object-names', *refs).stdout.splitlines()) if refs else set()
    tips = set()
    for name in ('HEAD', 'ORIG_HEAD', 'AUTO_MERGE', 'REBASE_HEAD', 'MERGE_AUTOSTASH'):
        entry = admin / name
        if not entry.is_file() or not re.fullmatch(r'[A-Z_]+', name):
            continue
        value = git(path, 'rev-parse', '--verify', name, check=False)
        if value.returncode or not OID.fullmatch(value.stdout.strip()):
            return refusal('worktree_pseudoref', 'preserve unreadable pseudoref ' + name)
        tips.add(value.stdout.strip())
    log = admin / 'logs/HEAD'
    if log.exists():
        for line in log.read_text(errors='surrogateescape').splitlines():
            fields = line.split(' ', 2)
            if len(fields) != 3 or any(not OID.fullmatch(value) for value in fields[:2]):
                return refusal('worktree_reflog', 'preserve the unreadable HEAD reflog')
            tips.update(value for value in fields[:2] if set(value) != {'0'})
    missing = tips - reachable
    if missing:
        return refusal('worktree_history', 'restore and retain unique administration objects in shared refs: ' + ', '.join(sorted(missing)[:10]))
    return None


def checkout_bytes_hold(path, git):
    """A lossy clean filter cannot make valuable working bytes disposable."""
    names = [name for name in git(path, 'ls-files', '-z').stdout.split('\0') if name]
    if not names:
        return None
    environment = {**os.environ, 'GIT_OPTIONAL_LOCKS': '0', 'GIT_NO_LAZY_FETCH': '1'}
    attributes = subprocess.run(['git', '--no-replace-objects', 'check-attr', '-z', '--stdin',
                                 'filter', 'ident', 'working-tree-encoding'], cwd=path,
                                input=b'\0'.join(os.fsencode(name) for name in names) + b'\0',
                                capture_output=True, timeout=60, env=environment)
    if attributes.returncode:
        return refusal('checkout_unknown', 'restore readable checkout attributes')
    fields = attributes.stdout.split(b'\0'); selected = set()
    for offset in range(0, len(fields) - 2, 3):
        name, attribute, value = map(os.fsdecode, fields[offset:offset + 3])
        if value in {'unspecified', 'unset'}:
            continue
        if attribute != 'filter' or any(git(path, 'config', '--get', 'filter.' + value + '.' + key,
                                            check=False).stdout.strip() for key in ('clean', 'process')):
            selected.add(name)
    for name in sorted(selected):
        target = Path(path) / name
        if not os.path.lexists(target):
            continue
        expected = subprocess.run(['git', '--no-replace-objects', 'cat-file', '--filters', '--path=' + name, 'HEAD:' + name],
                                  cwd=path, capture_output=True, timeout=60, env=environment)
        if expected.returncode or target.is_symlink():
            return refusal('checkout_unknown', 'preserve the filtered working file ' + name)
        with os.fdopen(os.open(target, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
            if stream.read() != expected.stdout:
                return refusal('filtered_working_bytes', 'restore and preserve transformed working bytes: ' + name)
    return None


def working_tree_hold(path):
    """Use a fresh index so hidden index flags cannot conceal working edits."""
    with tempfile.TemporaryDirectory(prefix='syncwheel-retired-index-') as directory:
        environment = {**os.environ, 'GIT_OPTIONAL_LOCKS': '0', 'GIT_INDEX_FILE': str(Path(directory) / 'index')}
        for arguments in (['read-tree', '--no-sparse-checkout', 'HEAD'],
                          ['diff', '--quiet', '--no-ext-diff', '--no-textconv', '--ignore-submodules=none', 'HEAD', '--']):
            result = subprocess.run(['git', '--no-replace-objects', '-c', 'core.hooksPath=/dev/null',
                                     '-c', 'core.fsmonitor=false', '-c', 'core.filemode=true', *arguments],
                                    cwd=path, env=environment, capture_output=True, timeout=60)
            if result.returncode:
                return refusal('hidden_working_edits', 'fresh working comparison is unproven (including missing sparse paths); keep and restore the worktree')
    return None
