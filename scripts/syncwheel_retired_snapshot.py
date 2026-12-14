"""Private, digest-bound stat snapshots kept outside the retirement ledger."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

from syncwheel_errors import SyncwheelError


def snapshot_path(operation):
    identifier = operation['operation']
    if not re.fullmatch(r'[0-9a-f]{32}', identifier):
        raise SyncwheelError('invalid retirement operation id')
    return Path(operation['admin']).parent.parent / 'syncwheel/retired-worktrees' / (identifier + '.json')


def fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def save_snapshot(operation, folder, admin):
    path = snapshot_path(operation)
    area = path.parent.parent
    if os.path.lexists(area) and not stat.S_ISDIR(area.lstat().st_mode):
        raise SyncwheelError('retirement snapshot area must be a real Git directory')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.parent.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.geteuid():
        raise SyncwheelError('retirement snapshots need a private owned directory')
    payload = json.dumps({'folder': folder, 'admin': admin}, sort_keys=True, separators=(',', ':')).encode()
    for previous in path.parent.glob(operation['operation'] + '.*.tmp'):
        previous.unlink()
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=operation['operation'] + '.', suffix='.tmp', delete=False) as stream:
            temporary = stream.name
            os.fchmod(stream.fileno(), 0o600)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        # Also persist any newly created Syncwheel directories.
        for directory in (path.parent, path.parent.parent, path.parent.parent.parent):
            fsync_directory(directory)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return {'fingerprint_sha256': hashlib.sha256(payload).hexdigest(),
            'files': folder['files'] + admin['files'], 'bytes': folder['bytes'] + admin['bytes']}


def load_snapshot(operation):
    try:
        with os.fdopen(os.open(snapshot_path(operation), os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or not info.st_mode & 0o400 or info.st_uid != os.geteuid():
                raise ValueError('snapshot is not a private readable file')
            payload = stream.read()
        if hashlib.sha256(payload).hexdigest() != operation.get('fingerprint_sha256'):
            raise ValueError('snapshot digest mismatch')
        snapshot = json.loads(payload)
        for label in ('folder', 'admin'):
            if not isinstance(snapshot[label]['entries'], dict):
                raise ValueError('invalid stat snapshot')
        return snapshot
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise SyncwheelError('retirement fingerprint unavailable or invalid; restore this worktree: ' + str(exc)) from exc


def remove_snapshot(operation):
    path = snapshot_path(operation)
    removed = False
    for candidate in [path, *path.parent.glob(operation['operation'] + '.*.tmp')]:
        try:
            candidate.unlink()
            removed = True
        except FileNotFoundError:
            pass
    if removed:
        fsync_directory(path.parent)
