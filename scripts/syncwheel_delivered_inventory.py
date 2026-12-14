"""Conservative, loss-detecting inventory of ignored generated files."""

import hashlib
import json
import os
from pathlib import Path
import re
import stat


CACHES = {'__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'node_modules'}


def private_name(name):
    value = name.casefold()
    environment = (value == '.env' or value.startswith('.env.') or value.endswith('.env') or '.env.' in value) and not re.search(
        r'\.(example|sample|template)(\.|$)', value)
    return bool(environment or re.fullmatch(r'id_(rsa|dsa|ecdsa|ed25519)', value)
                or re.search(r'(^|[-_.])private[-_]?key([-_.]|$)', value)
                or value in {'secring.gpg', 'secret.gpg'}
                or re.search(r'\.(db|sqlite|sqlite3|mdb|db3|duckdb)(-(wal|shm|journal))?$', value)
                or value.endswith(('.key', '.pem', '.p8', '.pk8', '.pkcs8', '.p12', '.pfx', '.jks', '.keystore', '.kdbx', '.dump', '.sql', '.rdb')))


def compiled_python(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        header = stream.read(16)
    return (len(header) == 16 and header[2:4] == b'\r\n'
            and 3000 <= int.from_bytes(header[:2], 'little') <= 4000
            and int.from_bytes(header[4:8], 'little') in (0, 1, 3))


def regular_file(path):
    try:
        return stat.S_ISREG(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def generated_file(root, name):
    parts = Path(name).parts
    cache = parts[0]
    relative = parts[1:]
    path = root / name
    if cache == '__pycache__':
        return len(relative) == 1 and path.suffix == '.pyc' and compiled_python(path)
    if cache == '.pytest_cache':
        return relative in [('.gitignore',), ('CACHEDIR.TAG',), ('README.md',)] or (
            len(relative) == 3 and relative[:2] == ('v', 'cache')
            and relative[-1] in {'nodeids', 'lastfailed', 'stepwise'})
    if cache == '.mypy_cache':
        return relative in [('.gitignore',), ('CACHEDIR.TAG',)] or (
            len(relative) >= 2 and re.fullmatch(r'\d+\.\d+', relative[0])
            and (relative[-1].endswith(('.data.json', '.meta.json'))
                 or relative[-1] == '@plugins_snapshot.json'))
    if cache == '.ruff_cache':
        return relative in [('.gitignore',), ('CACHEDIR.TAG',)] or (
            len(relative) == 2 and re.fullmatch(r'\d+\.\d+\.\d+', relative[0])
            and re.fullmatch(r'[0-9a-f]+', relative[1]))
    if cache == 'node_modules':
        if not relative:
            return False
        if relative[0] in {'.bin', '.cache'}:
            return True
        if len(relative) == 1:
            return relative[0] in {'.package-lock.json', '.modules.yaml', '.yarn-integrity', '.pnpm-workspace-state-v1.json'}
        package = 2 if relative[0].startswith('@') else 1
        if relative[0] == '.pnpm':
            if relative == ('.pnpm', 'lock.yaml'):
                return True
            try:
                index = relative.index('node_modules', 1)
            except ValueError:
                return False
            if len(relative) <= index + 1:
                return False
            package = index + (3 if relative[index + 1].startswith('@') else 2)
        return len(relative) > package and regular_file(root.joinpath(cache, *relative[:package]) / 'package.json')
    return path.suffix == '.pyc' and regular_file(path.with_suffix('.py')) and compiled_python(path)


def regular_directory(path):
    try:
        return stat.S_ISDIR(path.lstat().st_mode)
    except FileNotFoundError:
        return False


def generated_directory(path, parts, index):
    relative = parts[index + 1:]
    cache = parts[index]
    if not relative:
        return True
    if cache == '__pycache__':
        return False
    if cache == '.pytest_cache':
        return relative in [('v',), ('v', 'cache')]
    if cache == '.mypy_cache':
        return bool(re.fullmatch(r'\d+\.\d+', relative[0]))
    if cache == '.ruff_cache':
        return len(relative) == 1 and bool(re.fullmatch(r'\d+\.\d+\.\d+', relative[0]))
    if relative[0] in {'.bin', '.cache'}:
        return True
    if relative[0] == '.pnpm':
        return len(relative) == 1 or regular_directory(path.joinpath(*parts[:index + 2], relative[1], 'node_modules'))
    if len(relative) == 1 and relative[0].startswith('@'):
        return True
    count = 2 if relative[0].startswith('@') else 1
    return regular_file(path.joinpath(*parts[:index + 1], *relative[:count], 'package.json'))


def stable_stat(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def ignored_inventory(path, git):
    """Never traverse a link. Hash every removed file, not just its root name."""
    path = Path(path)
    names = [name for name in git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z').stdout.split('\0') if name]
    roots, bad = {}, []
    for name in names:
        parts = Path(name).parts
        index = next((i for i in range(len(parts) - 1, -1, -1) if parts[i] in CACHES), None)
        root_name = str(Path(*parts[:index + 1])) if index is not None else name
        relative = str(Path(*parts[index:])) if index is not None else name
        target = path / name
        info = target.lstat()
        # Git normally emits the link instead of its descendants. Check parents
        # too, so no concurrent replacement can make us deliberately follow one.
        link_parent = any((path.joinpath(*parts[:i])).is_symlink() for i in range(1, len(parts)))
        allowed = not link_parent and not any(private_name(n) for n in parts)
        if stat.S_ISLNK(info.st_mode):
            allowed = allowed and index is not None and parts[index] == 'node_modules'
            payload = os.fsencode(os.readlink(target))
        elif stat.S_ISREG(info.st_mode):
            allowed = allowed and generated_file(path.joinpath(*parts[:index]) if index is not None else path, relative)
            with os.fdopen(os.open(target, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
                hashed = hashlib.sha256()
                for block in iter(lambda: stream.read(1024 * 1024), b''):
                    hashed.update(block)
                payload = None
                if stable_stat(os.fstat(stream.fileno())) != stable_stat(info):
                    allowed = False
        else:
            allowed, payload = False, b''
        if stable_stat(target.lstat()) != stable_stat(info):
            allowed = False
        if not allowed:
            bad.append(name)
        entry = roots.setdefault(root_name, {'path': root_name, 'files': 0, 'bytes': 0, 'entries': []})
        entry['files'] += 1
        entry['bytes'] += info.st_size
        entry['entries'].append([name, info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_nlink,
                                 hashed.hexdigest() if payload is None else hashlib.sha256(payload).hexdigest()])
    directories = git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '--directory', '-z').stdout
    for name in (n[:-1] for n in directories.split('\0') if n.endswith('/')):
        if (path / name).is_symlink():
            continue
        for directory, folders, _ in os.walk(path / name, followlinks=False, onerror=lambda e: (_ for _ in ()).throw(e)):
            relative = Path(directory).relative_to(path)
            parts = relative.parts
            index = next((i for i in range(len(parts) - 1, -1, -1) if parts[i] in CACHES), None)
            if index is None:
                continue
            root_name = str(Path(*parts[:index + 1]))
            info = Path(directory).lstat()
            if not generated_directory(path, parts, index) or any(private_name(n) for n in parts):
                bad.append(str(relative))
            entry = roots.setdefault(root_name, {'path': root_name, 'files': 0, 'bytes': 0, 'entries': []})
            entry['entries'].append([str(relative), info.st_dev, info.st_ino, info.st_mode, 'directory'])
    inventory = []
    for entry in roots.values():
        entry['digest'] = hashlib.sha256(json.dumps(sorted(entry.pop('entries')), ensure_ascii=True).encode()).hexdigest()
        inventory.append(entry)
    failure = {'code': 'ignored_content', 'remedy': 'preserve ignored content: ' + ', '.join(sorted(set(bad))[:10]) + f'; total {len(set(bad))}'} if bad else None
    return sorted(inventory, key=lambda e: e['path']), failure
