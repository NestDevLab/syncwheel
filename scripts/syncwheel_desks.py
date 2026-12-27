"""Ownership and recoverable removal of persistent stack replay desks."""

import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
from typing import Protocol

from syncwheel_errors import SyncwheelError
from syncwheel_manifest import canonical_json_digest, manifest_digest, safe_ref_segment
from syncwheel_worktrees import prove_empty_gitlink


class DeskRepository(Protocol):
    root: Path

    def git(self, *args, **kwargs): ...
    def get_worktrees(self, *args, **kwargs): ...
    def ref_tip(self, *args, **kwargs): ...
    def publish_desk_recovery_refs(self, operations, *, fsync_refs=False): ...
    def binary_git(self, path, *args, **kwargs): ...
    def write_desk_intent(self, path, payload): ...


class DeskLifecycle:
    def __init__(self, repo, worktrees):
        self.repo = repo
        self.worktrees = worktrees

    def desks(self):
        registry, _ = self.worktrees.load_governed_worktree_registry()
        return registry.get('desks', [])

    def identity(self, path, stack=None):
        root = self.repo.root
        records = self.repo.get_worktrees(root)
        matches = [record for record in records if (
            record.get('branch') == stack['branch'] if stack else
            record.get('detached') and record.get('path') == str(path)
        )]
        if (not records or not records[0].get('path') or Path(records[0]['path']).resolve() == path
                or len(matches) != 1 or Path(matches[0]['path']).resolve() != path):
            raise SyncwheelError('desk requires the exact linked checkout, separate from the primary')
        if matches[0].get('locked') or matches[0].get('prunable'):
            raise SyncwheelError('desk checkout is locked or has a stale Git registration')
        if Path.cwd().resolve().is_relative_to(path):
            raise SyncwheelError('run desk release from outside the checkout being released')
        admin = self.worktrees.governed_worktree_admin_dir_for_path(path)
        actual = Path(self.repo.git(path, 'rev-parse', '--absolute-git-dir').stdout.strip()).resolve()
        if (not admin or admin != actual or (path / '.git').is_symlink()
                or not (path / '.git').is_file()):
            raise SyncwheelError('desk Git administration identity could not be verified')
        source_ref = f"refs/heads/{stack['branch']}" if stack else 'HEAD'
        ref_path = root if stack else path
        tip = self.repo.ref_tip(ref_path, source_ref)
        if matches[0].get('HEAD') != tip or not tip:
            raise SyncwheelError('desk source tip changed while reading its registration')
        if self.repo.git(ref_path, 'symbolic-ref', '--quiet', source_ref, check=False).returncode != 1:
            raise SyncwheelError('desk requires a direct ref')
        return admin, tip

    def require_no_lane(self, registry, stack, path, admin=None):
        active = [lane for lane in registry['lanes']
                  if lane.get('state') != 'reaped' or lane.get('pending_reason')]
        for lane in active:
            registered_path = Path(lane['path']).resolve()
            recorded_admin = lane.get('cleanup_admin_dir') or lane.get('admin_dir')
            if (registered_path == path
                    or (stack and (lane.get('branch') == stack['branch'] or lane.get('target') == stack['id']))
                    or (admin and recorded_admin and Path(recorded_admin).resolve() == admin)):
                raise SyncwheelError(
                    f"governed worktree lane {lane['id']} overlaps the desk; resolve it through worktree list/release"
                )
            if admin and not recorded_admin and not self.worktrees.governed_worktree_admin_dir_for_path(
                registered_path
            ):
                records = self.repo.get_worktrees(self.repo.root)
                if not any(record.get('branch') == lane['branch'] for record in records):
                    raise SyncwheelError(
                        f"cannot prove desk is distinct from governed lane {lane['id']}; inspect syncwheel worktree list"
                    )

    def register_created(self, manifest_path, stack, path):
        with self.worktrees.governed_worktree_registry_lock():
            registry, _ = self.worktrees.load_governed_worktree_registry()
            persist = self.worktrees.governed_worktree_registry_cas_persister(registry)
            path = Path(path).resolve()
            self.require_no_lane(registry, stack, path)
            admin, _ = self.identity(path, stack)
            self.require_no_lane(registry, stack, path, admin)
            records = registry.setdefault('desks', [])
            record = {'stack': stack['id'], 'branch': stack['branch'], 'path': str(path),
                      'manifest': str(manifest_path.resolve()), 'admin': str(admin),
                      'identity': list(file_identity(admin)), 'checkoutIdentity': list(file_identity(path)),
                      'kind': 'replay-desk'}
            if any(item['path'] == str(path) or item['admin'] == str(admin) for item in records):
                raise SyncwheelError('desk registration overlaps an existing desk record')
            records.append(record)
            persist()

    def select(self, registry, manifest_path, stack, legacy):
        records = registry.get('desks', [])
        matching = [item for item in records if item['stack'] == stack['id']
                    and item['manifest'] == str(manifest_path.resolve())]
        if legacy is None and len(matching) != 1:
            raise SyncwheelError('no uniquely registered desk; inspect the linked checkout and preview with --legacy-worktree PATH --reason REASON')
        if legacy is not None and matching:
            raise SyncwheelError('a registered desk exists for this stack; omit --legacy-worktree')
        path = Path(legacy).expanduser().absolute() if legacy is not None else Path(matching[0]['path'])
        if path.resolve() != path:
            raise SyncwheelError('desk path must name the exact checkout without symbolic aliases')
        self.require_no_lane(registry, stack, path)
        if legacy is not None and any(item['path'] == str(path) or item['branch'] == stack['branch']
                                     for item in records):
            raise SyncwheelError('legacy checkout overlaps another registered desk')
        record = matching[0] if matching else None
        if record:
            if not (self.check_identity(path, record['checkoutIdentity'], directory=True)
                    and self.check_identity(Path(record['admin']), record['identity'], directory=True)):
                raise SyncwheelError('registered desk checkout or Git administration is missing')
        return path, record

    def observe(self, path, stack):
        admin, source_tip = self.identity(path, stack)
        for marker in ('index.lock', 'MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD',
                       'rebase-apply', 'rebase-merge', 'sequencer', 'BISECT_LOG'):
            if (admin / marker).exists():
                raise SyncwheelError(f'desk has an interrupted Git operation ({marker}); finish or abort it before release')
        if self.repo.git(path, 'rev-parse', '--shared-index-path').stdout.strip():
            raise SyncwheelError('desk release cannot preserve a split index')
        if self.repo.binary_git(path, 'ls-files', '-u', '-z'):
            raise SyncwheelError('desk index has unresolved conflicts')
        if self.repo.binary_git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z'):
            raise SyncwheelError('desk has ignored files; preserve or relocate them before release')
        if b'160000 ' in self.repo.binary_git(path, 'ls-files', '--stage', '-z'):
            raise SyncwheelError('desk release cannot preserve a submodule checkout')
        raw_index, index_mode, _ = read_regular(admin / 'index')
        entries, content = self.scan_checkout(path)
        untracked = [os.fsdecode(part) for part in self.repo.binary_git(
            path, 'ls-files', '--others', '--exclude-standard', '-z',
        ).split(b'\0') if part]
        return {'admin': str(admin), 'identity': list(file_identity(admin)),
                'checkoutIdentity': list(file_identity(path)), 'sourceTip': source_tip,
                'indexSha256': hashlib.sha256(raw_index).hexdigest(), 'indexMode': index_mode,
                'rootMode': stat.S_IMODE(path.stat(follow_symlinks=False).st_mode), 'files': entries,
                'untracked': sorted(untracked)}, raw_index, content

    def scan_checkout(self, path, *, check_metadata=None):
        check_metadata = check_metadata or require_supported_metadata
        entries = {}
        content = {}
        check_metadata(path)
        for directory, folders, names in os.walk(path, followlinks=False, onerror=raise_walk_error):
            base = Path(directory)
            for name in [*folders, *names]:
                item = base / name
                if item == path / '.git':
                    if name in folders:
                        folders.remove(name)
                    continue
                if name.casefold() == '.git':
                    raise SyncwheelError('desk contains a nested Git checkout')
                relative = item.relative_to(path).as_posix()
                check_metadata(item)
                observed = item.lstat()
                mode = stat.S_IMODE(observed.st_mode)
                if stat.S_ISDIR(observed.st_mode):
                    entries[relative] = {'type': 'directory', 'mode': mode}
                    continue
                if stat.S_ISLNK(observed.st_mode):
                    payload = os.fsencode(os.readlink(item))
                    kind = 'symlink'
                    if name in folders:
                        folders.remove(name)
                elif stat.S_ISREG(observed.st_mode):
                    payload, mode, _ = read_regular(item)
                    kind = 'file'
                else:
                    raise SyncwheelError(f'desk contains unsupported special data: {relative}')
                entries[relative] = {'type': kind, 'mode': mode,
                                     'sha256': hashlib.sha256(payload).hexdigest()}
                content[relative] = payload
        return entries, content

    def make_objects(self, path, snapshot, index, content):
        def write_blob(data):
            return self.repo.binary_git(path, 'hash-object', '-w', '--stdin', input_data=data).decode().strip()

        def write_commit(tree, parent, message):
            return self.repo.binary_git(
                path, 'commit-tree', tree, '-p', parent, '-m', message, recovery_identity=True,
            ).decode().strip()

        with tempfile.TemporaryDirectory(prefix='syncwheel-desk-index-') as temporary:
            staged_index = Path(temporary) / 'staged'
            staged_index.write_bytes(index)
            staged_tree = self.repo.binary_git(path, 'write-tree', index=staged_index).decode().strip()
            staged = write_commit(staged_tree, snapshot['sourceTip'], 'Syncwheel desk staged snapshot')
            working_index = Path(temporary) / 'working'
            self.repo.binary_git(path, 'read-tree', '--empty', index=working_index)
            records = []
            for name, payload in sorted(content.items()):
                entry = snapshot['files'][name]
                mode = desk_tree_mode(entry)
                records.append(f'{mode} {write_blob(payload)}\t'.encode() + os.fsencode(name) + b'\0')
            self.repo.binary_git(path, 'update-index', '-z', '--index-info',
                                 index=working_index, input_data=b''.join(records))
            working_tree = self.repo.binary_git(path, 'write-tree', index=working_index).decode().strip()
            working = write_commit(working_tree, staged, 'Syncwheel desk working snapshot')
        return {'tip': snapshot['sourceTip'], 'index': write_blob(index),
                'staged': staged, 'working': working,
                'receipt': write_blob(json.dumps(snapshot, sort_keys=True).encode())}

    def clean_snapshot(self, path, tip, registry, stopped, *, stack=None, record=None, device=None):
        stopped(path)
        legacy = stack is not None and record is None
        admin, observed_tip = self.identity(path, stack)
        self.require_no_lane(registry, stack, path, admin)
        common = Path(self.repo.git(self.repo.root, 'rev-parse', '--path-format=absolute',
                                    '--git-common-dir').stdout.strip())
        if (observed_tip != tip or admin.parent != common / 'worktrees' or admin.is_relative_to(path)
                or (legacy and self.repo.git(path, 'rev-parse', '--path-format=absolute',
                                             '--git-common-dir').stdout.strip() != str(common))
                or path.resolve() != path or any(
                    row != record and (row['path'] == str(path) or row['admin'] == str(admin)
                                       or (stack and row['branch'] == stack['branch']))
                    for row in registry.get('desks', []))):
            raise SyncwheelError('desk ownership or exact HEAD changed')
        if record:
            if str(admin) != record['admin']:
                raise SyncwheelError('registered desk Git administration changed')
            checkout_expected = [device[1], record['checkoutIdentity'][1]]
            admin_expected = [device[1], record['identity'][1]]
            if (record['checkoutIdentity'][0] != device[0] or record['identity'][0] != device[0]
                    or not self.check_identity(path, checkout_expected, directory=True)
                    or not self.check_identity(admin, admin_expected, directory=True)):
                raise SyncwheelError('registered desk device or inode does not match the attestation')
        reject_desk_mounts(path, admin)
        read_regular(path / '.git')
        acls = {'checkout': {}, 'admin': {}}
        checkout_metadata = acl_recorder(path, acls['checkout']) if legacy else None
        admin_metadata = acl_recorder(admin, acls['admin']) if legacy else None
        if checkout_metadata:
            checkout_metadata(path / '.git')
        tree = self.repo.binary_git(path, '--no-replace-objects', 'ls-tree', '-r', '-z', tip)
        anchored, gitlinks = {}, {}
        for entry in tree.split(b'\0')[:-1]:
            fields, name = entry.split(b'\t', 1)
            mode, kind, oid = fields.decode().split()
            name = os.fsdecode(name)
            if legacy and (mode, kind) == ('160000', 'commit'):
                try:
                    prove_empty_gitlink(path, name)
                except (OSError, ValueError) as error:
                    raise SyncwheelError(f'desk gitlink is not an empty directory: {name!r}: {error}') from error
                gitlinks[name] = (mode, oid)
            elif kind != 'blob':
                raise SyncwheelError('integration desk release refuses Git submodules')
            else:
                anchored[name] = (mode, oid)
        # Compare actual bytes with the pinned tree independently of index flags or filters.
        entries, data = self.scan_checkout(path, check_metadata=checkout_metadata)
        compared = {}
        algorithm = 'sha256' if len(tip) == 64 else 'sha1'
        for name, payload in data.items():
            oid = hashlib.new(algorithm, f'blob {len(payload)}\0'.encode() + payload).hexdigest()
            compared[name] = (desk_tree_mode(entries[name]), oid)
        expected = set(anchored) | set(gitlinks) | desk_parent_paths({**anchored, **gitlinks})
        if (compared != anchored or set(entries) != expected
                or path.lstat().st_mode & 0o7000 or any(entry['mode'] & 0o7000 for entry in entries.values())
                or self.repo.binary_git(path, 'ls-files', '-u', '--resolve-undo', '-z')
                or self.repo.git(path, 'rev-parse', '--shared-index-path').stdout.strip()
                or not self.clean_index_matches(path, tip, {**anchored, **gitlinks}, legacy)):
            raise SyncwheelError('integration desk has local data or unsupported index state')
        tree_oid = self.repo.binary_git(path, '--no-replace-objects', 'rev-parse', f'{tip}^{{tree}}').strip()
        files = self.clean_admin_files(admin, tip, tree_oid, allow_auto_merge=stack is None,
                                       check_metadata=admin_metadata)
        if any(acls.values()):
            files['linux-posix-acls.json'] = json.dumps(acls, sort_keys=True).encode()
        if self.identity(path, stack) != (admin, tip):
            raise SyncwheelError('desk registration or exact HEAD changed during snapshot')
        checkout_identity = list(file_identity(path))
        admin_identity = list(file_identity(admin))
        if record and (checkout_identity != checkout_expected or admin_identity != admin_expected):
            raise SyncwheelError('registered desk device or inode changed during snapshot')
        return {'admin': str(admin), 'adminIdentity': admin_identity, 'checkoutIdentity': checkout_identity,
                'snapshot': canonical_json_digest([entries, encoded_files(files)])}, files

    def clean_index_matches(self, path, tip, anchored, legacy):
        if not legacy:
            return not self.repo.git(
                path, 'diff', '--cached', '--quiet', '--no-ext-diff', '--no-textconv',
                tip, '--', check=False, env={'GIT_NO_REPLACE_OBJECTS': '1'},
            ).returncode
        index = self.repo.binary_git(path, 'ls-files', '--stage', '-z')
        entries = {}
        for entry in index.split(b'\0')[:-1]:
            fields, name = entry.split(b'\t', 1)
            mode, oid, stage = fields.decode().split()
            if stage != '0':
                return False
            entries[os.fsdecode(name)] = (mode, oid)
        return entries == anchored

    def clean_admin_files(self, admin, tip, tree_oid, *, allow_auto_merge, check_metadata=None):
        check_metadata = check_metadata or require_supported_metadata
        allowed = {'HEAD', 'gitdir', 'commondir', 'index', 'ORIG_HEAD',
                   'logs', 'logs/HEAD', 'COMMIT_EDITMSG'}
        if allow_auto_merge:
            allowed.add('AUTO_MERGE')
        check_metadata(admin)
        files = {}
        for item in sorted(admin.rglob('*')):
            name = item.relative_to(admin).as_posix()
            check_metadata(item)
            if name == 'refs':
                # Newer Git creates an empty files-ref store in linked worktrees.
                if not stat.S_ISDIR(item.lstat().st_mode) or any(item.iterdir()):
                    raise SyncwheelError('integration desk contains a nonempty or redirected worktree refs directory')
                continue
            if name not in allowed:
                raise SyncwheelError(f'integration desk has unfinished or unknown Git administration: {name}')
            if name == 'logs' and not item.is_symlink() and item.is_dir():
                continue
            files[name] = read_regular(item)[0]
        if files.get('AUTO_MERGE', tree_oid + b'\n') != tree_oid + b'\n':
            raise SyncwheelError('integration desk AUTO_MERGE differs from its pinned tree')
        history = set(self.repo.binary_git(admin, '--no-replace-objects', 'rev-list', tip).splitlines())
        history.add(b'0' * len(tip))
        for record in files.get('logs/HEAD', b'').splitlines():
            fields = record.split(b' ', 2)
            if len(fields) != 3 or not set(fields[:2]).issubset(history):
                raise SyncwheelError('integration desk HEAD reflog contains history outside the retained tip')
        if 'ORIG_HEAD' in files and files['ORIG_HEAD'].strip() not in history:
            raise SyncwheelError('integration desk ORIG_HEAD is outside the retained tip')
        # Git rewrites this backlink during a worktree move. Its binding is verified separately.
        del files['gitdir']
        return files

    def release_detached(self, args, receipt_path, binding, verify_custody, stopped):
        path = Path(args.worktree).expanduser().absolute()
        if path.resolve() != path or not args.reason.strip():
            raise SyncwheelError('integration desk release requires an exact path and nonempty reason')
        intent_dir = self.intent_directory() / 'integration'
        if os.path.lexists(intent_dir) and (intent_dir.is_symlink() or not intent_dir.is_dir()):
            raise SyncwheelError('integration desk release intent directory is redirected')
        digest = args.plan_digest
        if args.apply and (not args.confirm_writers_stopped or not re.fullmatch('[a-f0-9]{64}', digest or '')):
            raise SyncwheelError('integration desk release requires --confirm-writers-stopped and the reviewed --plan-digest')

        def operate(registry):
            intent_path = intent_dir / f'{digest}.json'
            if args.apply and os.path.lexists(intent_path):
                intent = json.loads(read_regular(intent_path)[0])
                plan = intent['plan']
                if (canonical_json_digest(plan) != digest or plan['path'] != str(path)
                        or plan['reason'] != args.reason or plan['receipt'] != str(receipt_path)
                        or plan['binding'] != binding
                        or plan['custody']['branch'] != args.existing_private_branch):
                    raise SyncwheelError('integration desk release retry must match the reviewed request')
            else:
                raw, _, receipt_identity = read_regular(receipt_path)
                receipt = json.loads(raw)
                if (receipt.get('worktree') != str(path) or receipt.get('status') != 'ready'
                        or not isinstance(receipt.get('steps'), list) or type(receipt.get('next')) is not int
                        or receipt['next'] != len(receipt['steps']) or not isinstance(receipt.get('inputs'), dict)
                        or not receipt['inputs']
                        or any(name in receipt for name in ('operation', 'capture'))):
                    raise SyncwheelError('integration desk must match its completed replay receipt')
                tip = receipt['head']
                custody = verify_custody(tip)
                snapshot, files = self.clean_snapshot(path, tip, registry, stopped)
                blob = detached_recovery_blob(files, raw)
                oid = self.repo.binary_git(path, 'hash-object', '--stdin', input_data=blob).decode().strip()
                plan = {'path': str(path), 'receipt': str(receipt_path), 'reason': args.reason,
                        'binding': binding,
                        'receiptDigest': hashlib.sha256(raw).hexdigest(),
                        'receiptIdentity': list(receipt_identity), 'custody': custody, 'tip': tip,
                        'adminObject': oid, **snapshot}
                reviewed = canonical_json_digest(plan)
                if not args.apply:
                    return {**plan, 'planDigest': reviewed, 'status': 'planned'}
                if reviewed != digest:
                    raise SyncwheelError('integration desk release plan changed; preview again')
                intent = {'plan': plan}
                self.repo.write_desk_intent(intent_path, intent)

            def check_receipt():
                raw, _, identity = read_regular(receipt_path)
                if (hashlib.sha256(raw).hexdigest() != plan['receiptDigest']
                        or list(identity) != plan['receiptIdentity']):
                    raise SyncwheelError('integration desk receipt changed')
                return raw

            def verify_receipt(recovered):
                archived = base64.b64decode(json.loads(recovered)['integration-receipt.json'], validate=True)
                if hashlib.sha256(archived).hexdigest() != plan['receiptDigest']:
                    raise SyncwheelError('integration desk receipt recovery failed verification')

            proof = self.retire_clean_desk(
                intent_path, intent, 'integration', verify_custody, stopped,
                lambda current: self.clean_snapshot(current, plan['tip'], registry, stopped),
                lambda files: detached_recovery_blob(files, check_receipt()),
                check_receipt, verify_receipt,
            )
            if os.path.lexists(receipt_path):
                check_receipt()
                receipt_path.unlink()
                directory = os.open(receipt_path.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory)
                finally:
                    os.close(directory)
            self.repo.write_desk_intent(intent_path, {**intent, 'removing': True, 'released': True})
            return {**plan, **proof, 'planDigest': digest, 'status': 'released'}

        if args.apply:
            with self.worktrees.governed_worktree_registry_lock():
                return operate(self.worktrees.load_governed_worktree_registry()[0])
        return operate(self.worktrees.load_governed_worktree_registry()[0])

    def retire_clean_desk(
        self, intent_path, intent, kind, verify_custody, stopped, snapshot_checkout,
        recovery_blob, check_binding, verify_recovery=None,
    ):
        plan = intent['plan']
        digest = intent_path.stem
        path, admin = Path(plan['path']), Path(plan['admin'])
        quarantine = path.with_name(f'.syncwheel-{kind}-release-{digest[:16]}')
        prefix = f'refs/syncwheel/desk-recovery/{kind}/{digest}'
        objects = {'tip': plan['tip'], 'admin': plan['adminObject']}
        proof = {'recoveryRefs': {key: f'{prefix}/{key}' for key in objects}}

        def verify_proof():
            self.verify_refs(proof, objects)
            recovered = self.repo.binary_git(self.repo.root, '--no-replace-objects', 'cat-file',
                                             'blob', objects['admin'])
            actual = self.repo.binary_git(self.repo.root, 'hash-object', '--stdin',
                                          input_data=recovered).decode().strip()
            if actual != objects['admin']:
                raise SyncwheelError('desk administration recovery failed verification')
            if verify_recovery:
                verify_recovery(recovered)

        if not intent.get('removing') or os.path.lexists(quarantine):
            check_binding()
            current = quarantine if os.path.lexists(quarantine) else path
            snapshot, files = snapshot_checkout(current)
            if any(snapshot[key] != plan[key] for key in snapshot):
                raise SyncwheelError('desk changed after preview')
            if current == path:
                blob = recovery_blob(files)
                oid = self.repo.binary_git(
                    path, '-c', 'core.fsync=loose-object', '-c', 'core.fsyncMethod=fsync',
                    'hash-object', '-w', '--stdin', input_data=blob,
                ).decode().strip()
                if oid != objects['admin']:
                    raise SyncwheelError('desk administration snapshot changed')
                commands = []
                if 'sourceRef' in plan:
                    commands.append(f"verify {plan['sourceRef']} {plan['tip']}")
                for key, ref in proof['recoveryRefs'].items():
                    exists = self.repo.git(self.repo.root, 'show-ref', '--verify', '--hash', ref, check=False)
                    action = 'verify' if exists.returncode == 0 else 'create'
                    commands.append(f'{action} {ref} {objects[key]}')
                self.repo.publish_desk_recovery_refs(commands, fsync_refs=True)
                verify_proof()
                stopped(path)
                self.repo.git(self.repo.root, 'worktree', 'move', str(path), str(quarantine))
            if verify_custody(plan['tip']) != plan['custody']:
                raise SyncwheelError('desk exact private custody changed')
            self.repo.write_desk_intent(intent_path, {**intent, 'removing': True})
            check_binding()
            verify_proof()
            def check_quarantine():
                snapshot, _ = snapshot_checkout(quarantine)
                if os.path.lexists(path) or any(snapshot[key] != plan[key] for key in snapshot):
                    raise SyncwheelError('desk changed before removal')

            check_quarantine()
            if verify_custody(plan['tip']) != plan['custody']:
                raise SyncwheelError('desk exact private custody changed')
            check_binding()
            check_quarantine()
            self.repo.git(self.repo.root, 'worktree', 'remove', str(quarantine))

        if verify_custody(plan['tip']) != plan['custody']:
            raise SyncwheelError('desk exact private custody changed')
        stopped(path)
        verify_proof()
        if (any(os.path.lexists(p) for p in (path, quarantine, admin))
                or any(self.worktrees.governed_worktree_record_for_path(p) for p in (path, quarantine))):
            raise SyncwheelError('desk removal incomplete or original path occupied')
        return proof

    def require_no_legacy_desk_overlap(self, path, admin, receipts, current_intent):
        def same_path(value, expected):
            return isinstance(value, str) and Path(value).is_absolute() and Path(value).resolve() == expected

        def read_directory(directory):
            if os.path.lexists(directory) and not stat.S_ISDIR(directory.lstat().st_mode):
                raise SyncwheelError('desk receipt directory is redirected')
            return sorted(directory.glob('*.json'))

        for receipt in read_directory(receipts):
            record = json.loads(read_regular(receipt)[0])
            if same_path(record.get('worktree'), path):
                raise SyncwheelError('legacy desk overlaps an integration replay receipt')

        intents = self.intent_directory()
        for directory in (intents, *(intents / kind for kind in ('integration', 'registered', 'legacy'))):
            for entry in read_directory(directory):
                if entry == current_intent:
                    continue
                intent = read_intent(entry) if directory == intents else json.loads(read_regular(entry)[0])
                if intent.get('released'):
                    continue
                plan = intent['plan']
                bound_admin = plan.get('admin') or (plan.get('snapshot', {}).get('admin')
                                                     if directory == intents else None)
                if same_path(plan.get('path'), path) or same_path(bound_admin, admin):
                    raise SyncwheelError('legacy desk overlaps another pending desk release')

    def release_private_attached(self, args, manifest, manifest_path, declared, verify_custody, stopped,
                                 *, canonical_digest=None, receipts=None):
        legacy = args.legacy_worktree is not None
        device = None
        if legacy:
            if args.attest_device is not None:
                raise SyncwheelError('--attest-device requires a registered desk')
            legacy_path = Path(args.legacy_worktree).expanduser().absolute()
            if legacy_path.resolve() != legacy_path:
                raise SyncwheelError('desk path must name the exact checkout without symbolic aliases')
            if self.repo.root.is_relative_to(legacy_path) or manifest_path.is_relative_to(legacy_path):
                raise SyncwheelError('legacy desk release requires a governing checkout and manifest outside the target')
        else:
            devices = re.fullmatch(r'([1-9][0-9]*):([1-9][0-9]*)', args.attest_device or '')
            if not devices or devices[1] == devices[2]:
                raise SyncwheelError('private desk release requires --attest-device OLD:CURRENT and a registered desk')
            device = [int(value) for value in devices.groups()]
        digest = args.plan_digest
        if not args.reason.strip() or (args.apply and (
                not args.confirm_writers_stopped or not re.fullmatch('[a-f0-9]{64}', digest or ''))):
            raise SyncwheelError('private desk release requires a nonempty reason and a confirmed review digest on apply')
        kind = 'legacy' if legacy else 'registered'
        intent_dir = self.intent_directory() / kind
        if os.path.lexists(intent_dir) and (intent_dir.is_symlink() or not intent_dir.is_dir()):
            raise SyncwheelError('private desk release intent directory is redirected')
        binding = {
            'manifest': str(manifest_path), 'manifestDigest': manifest_digest(manifest),
            'stack': args.stack, 'deviceAttestation': device, 'reason': args.reason,
            'privateBranch': args.existing_private_branch,
        }

        if legacy:
            binding.update(legacyWorktree=str(legacy_path), canonicalManifestDigest=canonical_digest)

        def operate(registry):
            matches = [record for record in registry.get('desks', [])
                       if record['stack'] == args.stack and record['manifest'] == str(manifest_path)]
            intent_path = intent_dir / f'{digest}.json'
            if args.apply and os.path.lexists(intent_path):
                intent = json.loads(read_regular(intent_path)[0])
                plan = intent['plan']
                if canonical_json_digest(plan) != digest or plan['binding'] != binding:
                    raise SyncwheelError('registered desk release retry must match the reviewed request')
                record = plan['desk']
            elif legacy:
                _, record = self.select(registry, manifest_path, declared, args.legacy_worktree)
                plan = None
            else:
                if len(matches) != 1:
                    raise SyncwheelError('private desk release requires one replay desk registered to the canonical manifest')
                record = matches[0]
                plan = None

            path = legacy_path if legacy else Path(record['path'])
            stack = declared if legacy else {'id': record['stack'], 'branch': record['branch']}
            if any((row['id'] == stack['id']) != (row['branch'] == stack['branch'])
                   for row in manifest.get('stacks', [])):
                raise SyncwheelError('registered desk branch conflicts with a declared stack')
            if self.pending_release(manifest_path, stack):
                raise SyncwheelError('a regular desk release is pending; retry its original plan')
            source_ref = f"refs/heads/{stack['branch']}"
            expected_matches = [] if legacy else [record]

            def check_record():
                current, _ = self.worktrees.load_governed_worktree_registry()
                if matches != expected_matches or current != registry:
                    raise SyncwheelError('registered desk changed after preview; kept its checkout')
                if legacy:
                    self.require_no_legacy_desk_overlap(path, Path(plan['admin']), receipts, intent_path)

            def custody(tip):
                if self.repo.ref_tip(self.repo.root, source_ref) != tip:
                    raise SyncwheelError('registered desk source branch changed')
                observed = verify_custody(tip)
                if self.repo.ref_tip(self.repo.root, source_ref) != tip:
                    raise SyncwheelError('registered desk source branch changed during custody verification')
                return observed

            def snapshot_checkout(current):
                return self.clean_snapshot(current, plan['tip'] if plan else tip, registry, stopped,
                                           stack=stack, record=record, device=device)

            def capsule(files):
                return json.dumps(encoded_files(files), sort_keys=True).encode()

            if plan is None:
                admin, tip = self.identity(path, stack)
                if legacy:
                    self.require_no_legacy_desk_overlap(path, admin, receipts, intent_path)
                observed = custody(tip)
                snapshot, files = snapshot_checkout(path)
                oid = self.repo.binary_git(path, 'hash-object', '--stdin',
                                           input_data=capsule(files)).decode().strip()
                plan = {'path': str(path), 'binding': binding, 'desk': record, 'sourceRef': source_ref,
                        'tip': tip, 'custody': observed, 'adminObject': oid, **snapshot}
                reviewed = canonical_json_digest(plan)
                if not args.apply:
                    return {**plan, 'planDigest': reviewed, 'status': 'planned'}
                if reviewed != digest:
                    raise SyncwheelError('registered desk release plan changed; preview again')
                intent = {'plan': plan}
                self.repo.write_desk_intent(intent_path, intent)

            if matches not in ([], expected_matches) or any(
                other != record and (other['path'] == plan['path'] or other['admin'] == plan['admin']
                                     or other['branch'] == stack['branch'])
                for other in registry.get('desks', [])
            ):
                raise SyncwheelError('registered desk record was replaced or overlaps another desk')
            if record:
                persist = self.worktrees.governed_worktree_registry_cas_persister(registry)
            proof = self.retire_clean_desk(
                intent_path, intent, kind, custody, stopped, snapshot_checkout,
                capsule, check_record,
            )
            if record and record in registry.get('desks', []):
                check_record()
                registry['desks'].remove(record)
                persist()
            self.repo.write_desk_intent(intent_path, {**intent, 'removing': True, 'released': True})
            return {**plan, **proof, 'planDigest': digest, 'status': 'released'}

        if args.apply:
            with self.worktrees.governed_worktree_registry_lock():
                return operate(self.worktrees.load_governed_worktree_registry()[0])
        return operate(self.worktrees.load_governed_worktree_registry()[0])

    def release(self, args, manifest, manifest_path, stack, require_no_writer):
        if not args.reason.strip():
            raise SyncwheelError('desk release requires a nonempty --reason')
        if args.apply:
            if not args.confirm_writers_stopped or not args.plan_digest:
                raise SyncwheelError('desk release requires --confirm-writers-stopped and the reviewed --plan-digest')
            if len(args.plan_digest) != 64 or any(char not in '0123456789abcdef' for char in args.plan_digest):
                raise SyncwheelError('invalid desk release plan digest')
            with self.worktrees.governed_worktree_registry_lock():
                require_no_writer()
                return self.release_locked(args, manifest, manifest_path, stack, require_no_writer)
        registry, _ = self.worktrees.load_governed_worktree_registry()
        path, record = self.select(registry, manifest_path, stack, args.legacy_worktree)
        snapshot, _, _ = self.observe(path, stack)
        self.require_no_lane(registry, stack, path, Path(snapshot['admin']))
        return self.plan(args, manifest, manifest_path, stack, path, record, snapshot)

    def plan(self, args, manifest, manifest_path, stack, path, record, snapshot):
        if record and any(record[key] != snapshot[key] for key in ('admin', 'identity')):
            raise SyncwheelError('registered desk identity changed')
        plan = {'status': 'planned', 'stack': stack['id'], 'path': str(path), 'sourceTip': snapshot['sourceTip'],
                'sourceRef': f"refs/heads/{stack['branch']}", 'reason': args.reason,
                'manifest': str(manifest_path.resolve()), 'manifestDigest': manifest_digest(manifest),
                'legacy': args.legacy_worktree is not None, 'desk': record, 'snapshot': snapshot}
        digest = canonical_json_digest(plan)
        prefix = f"refs/syncwheel/desk-recovery/{safe_ref_segment(stack['id'])}/{digest}"
        return {**plan, 'planDigest': digest,
                'recoveryRefs': {kind: f'{prefix}/{kind}' for kind in ('tip', 'index', 'staged', 'working', 'receipt')}}

    def intent_directory(self):
        parent = self.worktrees.governed_worktree_registry_path().parent
        directory = parent / 'desk-release'
        for path in (parent, directory):
            if os.path.lexists(path) and not stat.S_ISDIR(path.lstat().st_mode):
                raise SyncwheelError(f'desk release intent directory is redirected: {path}')
        return directory

    def pending_release(self, manifest_path, stack):
        pending = []
        for path in sorted(self.intent_directory().glob('*.json')):
            intent = read_intent(path)
            plan = intent['plan']
            if (not intent.get('released') and plan['manifest'] == str(manifest_path.resolve())
                    and plan['stack'] == stack['id'] and plan['sourceRef'] == f"refs/heads/{stack['branch']}"):
                pending.append(plan)
        if len(pending) > 1:
            raise SyncwheelError('multiple pending desk release plans; inspect their recovery receipts')
        return pending[0] if pending else None

    def check_identity(self, path, expected, *, directory):
        if path.parent.resolve() != path.parent:
            raise SyncwheelError(f'desk identity has a symbolic parent; kept {path}')
        if not os.path.lexists(path):
            return False
        value = path.lstat()
        if stat.S_ISLNK(value.st_mode):
            raise SyncwheelError(f'desk identity was replaced by a symbolic link; kept {path}')
        if (directory and not stat.S_ISDIR(value.st_mode)) or [value.st_dev, value.st_ino] != expected:
            raise SyncwheelError(f'desk identity was replaced; kept {path}')
        return True

    def release_locked(self, args, manifest, manifest_path, stack, require_no_writer):
        registry, _ = self.worktrees.load_governed_worktree_registry()
        persist = self.worktrees.governed_worktree_registry_cas_persister(registry)
        intent_path = self.intent_directory() / f'{args.plan_digest}.json'
        pending = self.pending_release(manifest_path, stack)
        if pending and pending['planDigest'] != args.plan_digest:
            raise SyncwheelError('another desk release plan is pending; retry that exact plan')
        if os.path.lexists(intent_path):
            intent = read_intent(intent_path)
            plan, objects = intent['plan'], intent['objects']
            if (plan['stack'] != stack['id'] or plan['reason'] != args.reason
                    or plan['manifest'] != str(manifest_path.resolve())
                    or plan['manifestDigest'] != manifest_digest(manifest)
                    or (args.legacy_worktree is not None) != plan['legacy']
                    or (args.legacy_worktree and str(Path(args.legacy_worktree).expanduser().absolute()) != plan['path'])):
                raise SyncwheelError('desk release retry must match the prepared request')
            path = Path(plan['path'])
            self.require_no_lane(registry, stack, path, Path(plan['snapshot']['admin']))
            if intent.get('released'):
                self.verify_refs(plan, objects)
                self.verify_objects(plan, objects)
                return {**plan, 'status': 'released'}
        else:
            path, record = self.select(registry, manifest_path, stack, args.legacy_worktree)
            snapshot, index, content = self.observe(path, stack)
            self.require_no_lane(registry, stack, path, Path(snapshot['admin']))
            plan = self.plan(args, manifest, manifest_path, stack, path, record, snapshot)
            if args.plan_digest != plan['planDigest']:
                raise SyncwheelError('desk release plan is stale; review a new preview')
            if Path(plan['snapshot']['admin']).is_relative_to(path):
                raise SyncwheelError('desk Git administration is inside the checkout')
            objects = self.make_objects(path, snapshot, index, content)
            self.verify_objects(plan, objects)
            if self.observe(path, stack)[0] != snapshot:
                raise SyncwheelError('desk changed while creating recovery snapshots')
            intent = {'plan': plan, 'objects': objects}
            self.repo.write_desk_intent(intent_path, intent)
        quarantine = path.with_name(f'.syncwheel-desk-release-{plan["planDigest"][:16]}')
        admin = Path(plan['snapshot']['admin'])
        snapshot = plan['snapshot']
        relocated = os.path.lexists(quarantine)
        current = quarantine if relocated else path
        has_admin = self.check_identity(admin, snapshot['identity'], directory=True)
        removing = intent.get('removing') is True
        if removing and not relocated and os.path.lexists(path):
            # The original path no longer belongs to this operation. Never inspect
            # or remove a checkout that appeared there after the move.
            print(f'warning: original desk path has a replacement; kept {path}', file=sys.stderr)
            current = quarantine
        has_checkout = self.check_identity(current, snapshot['checkoutIdentity'], directory=True)
        if removing:
            self.verify_refs(plan, objects)
            self.verify_objects(plan, objects)
        if has_checkout and has_admin:
            if relocated and os.path.lexists(path):
                raise SyncwheelError(f'original desk path was replaced; kept it and the relocated desk at {quarantine}')
            observed, index, content = self.observe(current, stack)
            if observed != snapshot:
                raise SyncwheelError(f'desk changed after preview; retained at {current}')
            if not removing and any(self.repo.git(
                self.repo.root, 'cat-file', '-e', oid, check=False,
            ).returncode for oid in objects.values()):
                recovered = self.make_objects(current, snapshot, index, content)
                if recovered != objects:
                    raise SyncwheelError('regenerated desk objects differ from the reviewed recovery intent')
                self.verify_objects(plan, objects)
                if self.observe(current, stack)[0] != snapshot:
                    raise SyncwheelError(f'desk changed during recovery object regeneration; retained at {current}')
            commands = [f"verify {plan['sourceRef']} {plan['sourceTip']}"]
            for kind, ref in plan['recoveryRefs'].items():
                oid = objects[kind]
                existing = self.repo.git(self.repo.root, 'show-ref', '--verify', '--hash', ref, check=False).stdout.strip()
                commands.append(f'verify {ref} {oid}' if existing else f'create {ref} {oid}')
            self.repo.publish_desk_recovery_refs(commands)
            self.verify_refs(plan, objects)
            self.verify_objects(plan, objects)
            require_no_writer()
            if self.observe(current, stack)[0] != snapshot:
                raise SyncwheelError(f'desk changed after recovery refs were published; retained at {current}')
            if current == path:
                self.repo.git(self.repo.root, 'worktree', 'move', str(path), str(quarantine))
            if os.path.lexists(path):
                raise SyncwheelError(f'original desk path was replaced; kept it and the relocated desk at {quarantine}')
            self.check_identity(quarantine, snapshot['checkoutIdentity'], directory=True)
            if self.observe(quarantine, stack)[0] != snapshot:
                raise SyncwheelError(f'desk changed after relocation; retained at {quarantine}')
            self.repo.write_desk_intent(intent_path, {**intent, 'removing': True})
            self.verify_refs(plan, objects)
            self.repo.git(self.repo.root, 'worktree', 'remove', '--force', str(quarantine))
        elif removing and has_admin:
            registrations = [record for record in self.repo.get_worktrees(self.repo.root)
                             if record.get('path') and Path(record['path']) == quarantine]
            if (len(registrations) != 1 or registrations[0].get('locked')
                    or registrations[0].get('branch') != stack['branch']
                    or self.worktrees.governed_worktree_admin_dir_for_path(quarantine) != admin):
                raise SyncwheelError('desk administrative residue changed; kept it for inspection')
            self.repo.git(self.repo.root, 'worktree', 'remove', '--force', str(quarantine))
        elif removing and has_checkout and relocated:
            remaining, _ = self.scan_checkout(quarantine)
            if any(snapshot['files'].get(name) != entry for name, entry in remaining.items()):
                raise SyncwheelError(f'partial desk removal found new data; kept {quarantine}')
            shutil.rmtree(quarantine)
        elif not removing:
            raise SyncwheelError('desk release registration or checkout changed before removal; recovery files retained')
        self.verify_refs(plan, objects)
        if os.path.lexists(quarantine) or os.path.lexists(admin):
            raise SyncwheelError('desk removal is incomplete; retry the same reviewed plan')
        record = plan['desk']
        if record and record in registry.get('desks', []):
            registry['desks'].remove(record)
            persist()
        self.repo.write_desk_intent(intent_path, {'plan': plan, 'objects': objects, 'released': True})
        return {**plan, 'status': 'released'}

    def verify_refs(self, plan, objects):
        root = self.repo.root
        for kind, ref in plan['recoveryRefs'].items():
            if self.repo.git(root, 'symbolic-ref', '--quiet', ref, check=False).returncode == 0:
                raise SyncwheelError(f'desk recovery proof became symbolic: {ref}')
            value = self.repo.git(root, 'show-ref', '--verify', '--hash', ref).stdout.strip()
            if value != objects[kind]:
                raise SyncwheelError(f'desk recovery proof changed: {ref}')


    def verify_objects(self, plan, objects):
        root = self.repo.root
        snapshot = plan['snapshot']
        read = self.repo.binary_git
        receipt = read(root, 'cat-file', 'blob', objects['receipt'])
        index = read(root, 'cat-file', 'blob', objects['index'])
        if (objects['tip'] != snapshot['sourceTip'] or json.loads(receipt) != snapshot
                or hashlib.sha256(index).hexdigest() != snapshot['indexSha256']):
            raise SyncwheelError('desk recovery receipt or raw index failed verification')
        for kind, parent in (('staged', objects['tip']), ('working', objects['staged'])):
            ancestry = read(root, 'rev-list', '--parents', '-n', '1', objects[kind]).decode().split()
            if ancestry != [objects[kind], parent]:
                raise SyncwheelError(f'desk recovery commit ancestry changed: {kind}')
        with tempfile.TemporaryDirectory(prefix='syncwheel-desk-proof-') as temporary:
            index_path = Path(temporary) / 'index'
            index_path.write_bytes(index)
            rebuilt = read(root, 'write-tree', index=index_path).decode().strip()
        staged_tree = read(root, 'rev-parse', f"{objects['staged']}^{{tree}}").decode().strip()
        if staged_tree != rebuilt:
            raise SyncwheelError('desk staged tree does not match the recovered index')
        entries = {}
        working_tree = read(root, 'ls-tree', '-r', '-z', objects['working'])
        for row in filter(None, working_tree.split(b'\0')):
            info, name = row.split(b'\t', 1)
            mode, kind, oid = info.decode().split()
            if kind != 'blob':
                raise SyncwheelError('desk working proof includes unsupported object types')
            digest = hashlib.sha256(read(root, 'cat-file', 'blob', oid)).hexdigest()
            entries[os.fsdecode(name)] = (mode, digest)
        expected = {name: (desk_tree_mode(entry), entry['sha256'])
                    for name, entry in snapshot['files'].items() if entry['type'] != 'directory'}
        if entries != expected or not set(snapshot['untracked']).issubset(entries):
            raise SyncwheelError('desk working tree does not reproduce the reviewed snapshot')


def encoded_files(files):
    return {name: base64.b64encode(payload).decode('ascii') for name, payload in files.items()}


def detached_recovery_blob(files, receipt):
    return json.dumps(encoded_files({**files, 'integration-receipt.json': receipt}), sort_keys=True).encode()


def reject_desk_mounts(*roots):
    encoded = tuple(os.fsencode(root) for root in roots)
    for line in Path('/proc/self/mountinfo').read_bytes().splitlines():
        target = re.sub(rb'\\([0-7]{3})', lambda m: bytes([int(m[1], 8)]), line.split()[4])
        if any(target == root or target.startswith(root + b'/') for root in encoded):
            raise SyncwheelError('integration desk release refuses mounted paths')


def desk_parent_paths(names):
    return {str(parent) for name in names for parent in Path(name).parents if str(parent) != '.'}


def desk_tree_mode(entry):
    if entry['type'] == 'symlink':
        return '120000'
    return '100755' if entry['mode'] & 0o100 else '100644'


def read_intent(path):
    try:
        raw, _, _ = read_regular(path)
        intent = json.loads(raw)
        plan = intent['plan']
        core = {key: value for key, value in plan.items() if key not in {'planDigest', 'recoveryRefs'}}
        digest = canonical_json_digest(core)
        kinds = ('tip', 'index', 'staged', 'working', 'receipt')
        prefix = f"refs/syncwheel/desk-recovery/{safe_ref_segment(plan['stack'])}/{digest}"
        if (plan['planDigest'] != digest or path.stem != digest
                or plan['recoveryRefs'] != {kind: f'{prefix}/{kind}' for kind in kinds}
                or set(intent['objects']) != set(kinds)
                or any(not isinstance(oid, str) or len(oid) not in (40, 64)
                       or any(ch not in '0123456789abcdef' for ch in oid)
                       for oid in intent['objects'].values())):
            raise ValueError('intent digest or object identifiers changed')
        return intent
    except (OSError, KeyError, ValueError, TypeError) as error:
        raise SyncwheelError(f'invalid desk release intent at {path}: {error}') from error


def acl_recorder(root, entries):
    allowed = {'system.posix_acl_access', 'system.posix_acl_default'}

    def record(path):
        attrs = os.listxattr(path, follow_symlinks=False)
        if set(attrs) - allowed:
            raise SyncwheelError(f'desk contains extended attributes that cannot be preserved: {path}')
        if attrs:
            entries[path.relative_to(root).as_posix()] = {
                name: base64.b64encode(os.getxattr(path, name, follow_symlinks=False)).decode('ascii')
                for name in attrs
            }

    return record if sys.platform.startswith('linux') else require_supported_metadata


def require_supported_metadata(path):
    if hasattr(os, 'listxattr') and os.listxattr(path, follow_symlinks=False):
        raise SyncwheelError(f'desk contains extended attributes that cannot be preserved: {path}')


def raise_walk_error(error):
    raise error


def file_identity(path):
    value = path.stat(follow_symlinks=False)
    return value.st_dev, value.st_ino


def read_regular(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
        before = os.fstat(handle.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise SyncwheelError(f'desk snapshot requires a regular file: {path}')
        payload = handle.read()
        after = os.fstat(handle.fileno())
        if (before.st_mtime_ns, before.st_ctime_ns, before.st_size) != (
            after.st_mtime_ns, after.st_ctime_ns, after.st_size,
        ):
            raise SyncwheelError(f'desk file changed during snapshot: {path}')
        return payload, stat.S_IMODE(before.st_mode), (before.st_dev, before.st_ino)
