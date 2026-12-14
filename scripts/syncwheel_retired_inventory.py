"""Recognised ignored content for the strict, deferred deletion proof."""

import json
import os
from pathlib import Path
import re
import stat

from syncwheel_delivered_checks import fingerprint

CACHES = {'__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'node_modules'}
INSTALLER_METADATA = ('.package-lock.json', '.modules.yaml', '.yarn-state.yml',
                      '.yarn-integrity', '.pnpm/lock.yaml')


def private_name(name):
    value = name.casefold()
    environment = (value == '.env' or value.startswith('.env.') or value.endswith('.env') or '.env.' in value)
    template = re.search(r'\.(example|sample|template)(\.|$)', value)
    return bool((environment and not template) or value in {'.npmrc', '.envrc', 'secring.gpg', 'secret.gpg'}
                or value.startswith(('credentials', 'secrets'))
                or re.match(r'id_(rsa|dsa|ecdsa|ed25519)(?!\.pub$)(?:\.|$)', value)
                or re.search(r'(^|[-_.])private[-_]?key([-_.]|$)', value)
                or re.search(r'\.(db|sqlite|sqlite3|mdb|db3|duckdb)(-(wal|shm|journal))?$', value)
                or re.search(r'\.(key|pem|p8|pk8|pkcs8)(?:[.~_-].*)?$', value)
                or value.endswith(('.p12', '.pfx', '.jks', '.keystore', '.kdbx', '.dump', '.sql', '.rdb')))


def always_private_in_package(name):
    value = name.casefold()
    return bool(value.startswith('.env') or value in {'.npmrc', '.envrc'}
                or value.endswith('.env') or '.env.' in value
                or (value.startswith('id_') and not value.endswith('.pub'))
                or re.search(r'\.(db|sqlite|sqlite3|mdb|db3|duckdb)(-(wal|shm|journal))?$', value)
                or value.endswith(('.kdbx', '.dump', '.sql', '.rdb')))


def compiled_python(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), 'rb') as stream:
        header = stream.read(16)
    return (len(header) == 16 and header[2:4] == b'\r\n'
            and 3000 <= int.from_bytes(header[:2], 'little') <= 4000
            and int.from_bytes(header[4:8], 'little') in (0, 1, 3))


def ignored_inventory(path, git, observation=None):
    """Reuse a single stat observation; group nested caches under their top root.

    Shipped credential/key-like names inside a real package need installer
    metadata at least as new as the entry. Strict private names always hold.
    Age alone does not hold other installed files.
    """
    path = Path(path)
    observation = observation if observation is not None else fingerprint(path)
    entries = observation['entries']
    ignored = git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z').stdout.split('\0')
    directories = git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '--directory', '-z').stdout.split('\0')
    prefixes = [name for name in directories if name.endswith('/')]
    selected = {name for name in ignored if name}
    selected.update(name for name in entries if any(name == prefix[:-1] or name.startswith(prefix) for prefix in prefixes))
    roots, bad = {}, set()

    def regular(name):
        return name in entries and stat.S_ISREG(entries[name][2])

    def package(parts, index):
        relative = parts[index + 1:]
        if not relative:
            return True
        if relative[0] in {'.bin', '.cache', '.vite'}:
            return True
        if relative[0] == '.prisma':
            return len(relative) == 1 or relative[1] == 'client'
        if relative[0] == '.pnpm':
            return (len(relative) == 1 or relative == ('.pnpm', 'lock.yaml')
                    or relative[1] == 'node_modules'
                    or '/'.join((*parts[:index + 2], relative[1], 'node_modules')) in entries)
        if re.fullmatch(r'\.pnpm-workspace-state.*\.json', relative[0]) and len(relative) == 1:
            try:
                json.loads((path / '/'.join(parts)).read_text())
                return True
            except (ValueError, UnicodeError):
                return False
        if relative[0] in INSTALLER_METADATA and len(relative) == 1:
            return True
        if len(relative) == 1 and relative[0].startswith('@'):
            return True
        count = 2 if relative[0].startswith('@') else 1
        return regular('/'.join((*parts[:index + 1], *relative[:count], 'package.json')))

    def package_start(parts):
        for index, part in enumerate(parts[:-1]):
            if part == 'node_modules':
                count = 2 if parts[index + 1].startswith('@') else 1
                prefix = parts[:index + 1 + count]
                if regular('/'.join((*prefix, 'package.json'))):
                    return index + 1
        return None

    def generated(name, parts, index, mode):
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode) or stat.S_ISLNK(mode)):
            return False
        if index is None:
            return name.endswith('.pyc') and regular(name[:-1]) and compiled_python(path / name)
        cache, relative = parts[index], parts[index + 1:]
        if cache == 'node_modules':
            # Nested node_modules and fixture directories inside a real package
            # ship as part of that package; they need no independent manifest.
            return stat.S_ISLNK(mode) or package(parts, index)
        if not relative:
            return stat.S_ISDIR(mode)
        if stat.S_ISLNK(mode):
            return False
        if cache == '__pycache__':
            return len(relative) == 1 and name.endswith('.pyc') and compiled_python(path / name)
        if stat.S_ISDIR(mode):
            if cache == '.pytest_cache':
                return relative in [('v',), ('v', 'cache')]
            return bool(re.fullmatch(r'\d+\.\d+(?:\.\d+)?', relative[0]))
        if relative in [('.gitignore',), ('CACHEDIR.TAG',), ('README.md',)]:
            return True
        if cache == '.pytest_cache':
            valid = len(relative) == 3 and relative[:2] == ('v', 'cache') and relative[2] in {'nodeids', 'lastfailed', 'stepwise'}
        elif cache == '.mypy_cache':
            if len(relative) == 2 and re.fullmatch(r'\d+\.\d+', relative[0]) and re.fullmatch(r'cache(?:\.\d+)?\.db', relative[1]):
                with (path / name).open('rb') as stream:
                    return stream.read(16) == b'SQLite format 3\0'
            valid = bool(re.fullmatch(r'\d+\.\d+', relative[0])) and relative[-1].endswith(('.data.json', '.meta.json', '@plugins_snapshot.json'))
        else:
            return len(relative) == 2 and bool(re.fullmatch(r'\d+\.\d+\.\d+', relative[0]) and re.fullmatch(r'[0-9a-f]+', relative[1]))
        if not valid:
            return False
        try:
            with (path / name).open() as stream:
                value = json.load(stream)
            return isinstance(value, (dict, list))
        except (ValueError, UnicodeError):
            return False

    for name in sorted(selected):
        if name not in entries:
            raise OSError('ignored file changed during observation: ' + name)
        parts = Path(name).parts
        index = next((i for i, part in enumerate(parts) if part in CACHES), None)
        mode = entries[name][2]
        known_mypy_database = (index is not None and parts[index] == '.mypy_cache'
                               and len(parts[index + 1:]) == 2 and re.fullmatch(r'cache(?:\.\d+)?\.db', parts[-1]))
        root = str(Path(*parts[:index + 1])) if index is not None else name
        stamps = [entries[root + '/' + marker][4] for marker in INSTALLER_METADATA
                  if regular(root + '/' + marker)] if index is not None and parts[index] == 'node_modules' else []
        start = package_start(parts) if index is not None and parts[index] == 'node_modules' else None
        if start is None:
            private = any(private_name(part) for part in parts[:-1]) or (private_name(parts[-1]) and not known_mypy_database)
        else:
            shipped = bool(stamps and entries[name][4] <= max(stamps))
            private = (any(private_name(part) for part in parts[:start])
                       or any(always_private_in_package(part) for part in parts[start:])
                       or (not shipped and any(private_name(part) for part in parts[start:])))
        if private or not generated(name, parts, index, mode):
            bad.add(name)
        entry = roots.setdefault(root, {'path': root, 'files': 0, 'bytes': 0, 'newer_files': [], 'observation': {}})
        entry['observation'][name] = entries[name]
        if not stat.S_ISDIR(mode):
            entry['files'] += 1
            entry['bytes'] += entries[name][3]
            if index is not None and parts[index] == 'node_modules':
                if stamps and entries[name][4] > max(stamps):
                    entry['newer_files'].append(name)
    result = sorted(roots.values(), key=lambda entry: entry['path'])
    failure = {'code': 'ignored_content', 'remedy': 'preserve ignored content: ' + ', '.join(sorted(bad)[:10]) + f'; total {len(bad)}'} if bad else None
    return result, failure
