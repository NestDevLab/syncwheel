import base64
import contextlib
import errno
import io
import json
import os
import shlex
import shutil
import stat
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import test_syncwheel as fixtures


def file_state(path):
    if path.is_symlink():
        return 'link', os.readlink(path)
    if path.is_file():
        return 'file', stat.S_IMODE(path.stat().st_mode), path.read_bytes()
    return None


def file_tree(root):
    return {str(path.relative_to(root)): data
            for path in root.rglob('*') if (data := file_state(path)) is not None}


class DeskReleaseTest(unittest.TestCase):
    stack = 'feature-b'
    branch = 'pr/feature-b'
    reason = 'Preserve validated desk work'

    def setUp(self):
        self.fixture = fixtures.SyncwheelFixtureTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.repo = self.fixture.repo
        self.fixture.prepare_reconcile_apply_worktree_scenario()
        self.module = self.fixture.load_syncwheel_module()
        self.module.ensure_syncwheel_metadata_excluded(self.repo, 'local-only')
        self.manifest = self.repo / '.syncwheel' / 'manifest.json'
        self.desk = self.repo / '.syncwheel' / 'wt' / 'pr-feature-b'

    def git(self, *args, cwd=None):
        return subprocess.run(
            ['git', *map(str, args)], cwd=cwd or self.repo, check=True,
            capture_output=True, env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'},
        ).stdout

    def cli(self, *args, expected=0):
        return self.fixture.run_cli(*args, expected=expected)

    def desk_git(self, *args):
        return self.git(*args, cwd=self.desk)

    def index_path(self, worktree):
        return Path(os.fsdecode(self.git(
            'rev-parse', '--path-format=absolute', '--git-path', 'index', cwd=worktree,
        ).strip()))

    def snapshot(self):
        common = self.repo / '.git'
        registry = self.module.governed_worktree_registry_path(self.repo)
        ledger = self.module.ledger_root(self.repo, self.manifest)
        return {
            'refs': self.git('for-each-ref', '--format=%(refname) %(objectname) %(symref)'),
            'head': self.git('rev-parse', 'HEAD'),
            'registry': file_state(registry),
            'git_syncwheel': file_tree(common / 'syncwheel'),
            'ledger': file_tree(ledger),
            'manifest': file_state(self.manifest),
            'index': file_state(self.index_path(self.repo)),
            'worktrees': self.git('worktree', 'list', '--porcelain', '-z'),
            'desk_exists': self.desk.exists(),
            'desk_files': file_tree(self.desk),
            'desk_index': file_state(self.index_path(self.desk)) if self.desk.is_dir() else None,
            'ignore': (file_state(self.repo / '.gitignore'), file_state(common / 'info' / 'exclude')),
            'primary_product': {name: file_state(self.repo / name) for name in ('alpha.txt', 'beta.txt')},
        }

    def rebuild_desk(self):
        self.cli('stack', 'rebuild', self.stack, '--replay-mode', 'desk')
        self.assertTrue(self.desk.is_dir())
        return self.desk_git('rev-parse', 'HEAD').decode().strip()

    def dirty_desk(self):
        (self.desk / 'beta.txt').write_bytes(b'staged state\n')
        self.desk_git('add', 'beta.txt')
        (self.desk / 'beta.txt').write_bytes(b'working state\n')
        (self.desk / 'beta.txt').chmod(0o755)
        (self.desk / 'alpha.txt').unlink()
        (self.desk / 'link').symlink_to('beta.txt')
        (self.desk / 'untracked.bin').write_bytes(b'\x00untracked\xff\n')

    def release_args(self, *options):
        return ('stack', 'release-desk', self.stack, '--reason', self.reason, *options)

    def release_preview(self, *options):
        return json.loads(self.cli(*self.release_args(*options)).stdout)

    def release_apply(self, plan, *options, expected=0):
        return self.cli(
            *self.release_args(*options), '--confirm-writers-stopped',
            '--plan-digest', plan['planDigest'], '--apply', expected=expected,
        )

    def invoke_release_apply(self, plan):
        stderr = io.StringIO()
        argv = ['syncwheel', *self.release_args(), '--confirm-writers-stopped',
                '--plan-digest', plan['planDigest'], '--apply']
        with contextlib.chdir(self.repo), mock.patch.object(
            sys, 'argv', argv,
        ), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
            status = self.module.main()
        return status, stderr.getvalue()

    def verify_removed(self, tip):
        self.assertFalse(self.desk.exists())
        self.assertNotIn(os.fsencode(self.desk), self.git('worktree', 'list', '--porcelain', '-z'))
        self.assertEqual(self.git('rev-parse', self.branch).decode().strip(), tip)

    def build_integration_desk(self):
        self.cli('int', 'rebuild', '--replay-mode', 'desk', '--worktree', str(self.desk))
        return (self.module.integration_desk_receipt_path(self.repo, self.manifest),
                self.desk_git('rev-parse', 'HEAD').decode().strip())

    def release_integration(self, *args, status=0):
        argv = ['syncwheel', 'int', 'release-desk', '--worktree', str(self.desk),
                '--existing-private-branch', 'recovery/detached-desk', '--reason', self.reason, *args]
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.chdir(self.repo), mock.patch.object(sys, 'argv', argv), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(self.module.main(), status, stdout.getvalue() + stderr.getvalue())
        return json.loads(stdout.getvalue()) if status == 0 else stderr.getvalue()

    def integration_apply_args(self, plan):
        return ('--confirm-writers-stopped', '--plan-digest', plan['planDigest'], '--apply')

    def register_renumbered_desk(self):
        tip = self.rebuild_desk()
        # The closed desk fixture represents a replay whose merge marker is already cleared.
        (self.index_path(self.desk).parent / 'AUTO_MERGE').unlink(missing_ok=True)
        registry_path = self.module.governed_worktree_registry_path(self.repo)
        registry = json.loads(registry_path.read_bytes())
        records = registry['desks']
        self.assertEqual(len(records), 1)
        device = records[0]['identity'][0]
        self.assertEqual(records[0]['checkoutIdentity'][0], device)
        for key in ('identity', 'checkoutIdentity'):
            records[0][key][0] = device + 1
        registry_path.write_text(json.dumps(registry))
        manifest = json.loads(self.manifest.read_bytes())
        manifest['stacks'] = [row for row in manifest['stacks'] if row['id'] != self.stack]
        manifest['integration']['stacks'].remove(self.stack)
        self.manifest.write_text(json.dumps(manifest))
        self.private_options = ('--existing-private-branch', 'recovery/registered-desk',
                                '--attest-device', f'{device + 1}:{device}')
        self.private_custody = dict(branch='recovery/registered-desk', tip=tip)
        self.raw_index = self.index_path(self.desk).read_bytes()
        return tip

    def release_registered(self, *args, status=0, options=None):
        argv = ['syncwheel', *self.release_args(*(options or self.private_options)), *args]
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.chdir(self.repo), mock.patch.object(sys, 'argv', argv), \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(self.module.main(), status, stdout.getvalue() + stderr.getvalue())
        return json.loads(stdout.getvalue()) if status == 0 else stderr.getvalue()

    def test_registered_release_reattests_device_for_closed_stack(self):
        tip = self.register_renumbered_desk()
        neighbor = self.desk.with_name('neighbor')
        self.git('worktree', 'add', '-b', 'pr/neighbor', neighbor)
        lifecycle = self.module._desk_lifecycle(self.repo)
        lifecycle.register_created(self.manifest, {'id': 'neighbor', 'branch': 'pr/neighbor'}, neighbor)
        neighbor_record = next(row for row in lifecycle.desks() if row['stack'] == 'neighbor')
        before = self.snapshot()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody) as observe:
            plan = self.release_registered()
            self.assertEqual(self.snapshot(), before)
            apply = self.integration_apply_args(plan)
            result = self.release_registered(*apply)
            self.assertEqual(result['status'], 'released')
            self.assertEqual(self.release_registered(*apply), result)
            self.assertGreaterEqual(observe.call_count, 4)
            self.assertTrue(all(call.kwargs == {'via_forge': True} for call in observe.call_args_list))
        self.verify_removed(tip)
        self.assertEqual(self.manifest.read_bytes(), before['manifest'][2])
        self.assertEqual(lifecycle.desks(), [neighbor_record])
        self.assertTrue(neighbor.is_dir())
        self.assertEqual(self.git('rev-parse', result['recoveryRefs']['tip']).decode().strip(), tip)
        capsule = json.loads(self.git('cat-file', 'blob', result['recoveryRefs']['admin']))
        self.assertEqual(base64.b64decode(capsule['index']), self.raw_index)

    def test_registered_release_refuses_bad_device_and_staged_or_interrupted_state(self):
        self.register_renumbered_desk()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            old, new = map(int, self.private_options[-1].split(':'))
            wrong = self.private_options[:-1] + (f'{old + 1}:{new}',)
            self.assertIn('device or inode', self.release_registered(status=2, options=wrong))
            marker = self.index_path(self.desk).parent / 'CHERRY_PICK_HEAD'
            marker.write_text(self.private_custody['tip'] + '\n')
            self.assertIn('unfinished or unknown Git administration', self.release_registered(status=2))
            marker.unlink()
            file = self.desk / 'beta.txt'
            original = file.read_bytes()
            file.write_bytes(original + b'new staged content\n')
            self.desk_git('add', 'beta.txt')
            file.write_bytes(original)
            self.assertIn('local data', self.release_registered(status=2))
        self.assertTrue(self.desk.is_dir())

    def test_registered_release_refuses_disappearing_or_replaced_checkout(self):
        self.register_renumbered_desk()
        parked = self.desk.with_name('parked')
        lifecycle_type = type(self.module._desk_lifecycle(self.repo))
        check_identity = lifecycle_type.check_identity
        read_admin = lifecycle_type.clean_admin_files

        def disappear(lifecycle, path, *args, **kwargs):
            if path != self.desk:
                return check_identity(lifecycle, path, *args, **kwargs)
            self.desk.rename(parked)
            try:
                return check_identity(lifecycle, path, *args, **kwargs)
            finally:
                parked.rename(self.desk)

        def replace_checkout(lifecycle, *args, **kwargs):
            files = read_admin(lifecycle, *args, **kwargs)
            self.desk.rename(parked)
            shutil.copytree(parked, self.desk, symlinks=True)
            return files

        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            with mock.patch.object(lifecycle_type, 'check_identity', disappear):
                self.assertIn('does not match the attestation', self.release_registered(status=2))
            with mock.patch.object(lifecycle_type, 'clean_admin_files', replace_checkout):
                self.assertIn('inode changed during snapshot', self.release_registered(status=2))
        self.assertTrue(self.desk.is_dir())
        self.assertTrue(parked.is_dir())
        self.assertEqual(len(self.module._desk_lifecycle(self.repo).desks()), 1)

    def test_registered_release_retries_quarantine_after_custody_changed(self):
        tip = self.register_renumbered_desk()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()
        apply = self.integration_apply_args(plan)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               side_effect=[self.private_custody, {**self.private_custody, 'tip': 'changed'}]):
            self.assertIn('custody changed', self.release_registered(*apply, status=2))
        self.assertFalse(self.desk.exists())
        self.assertEqual(len(self.module._desk_lifecycle(self.repo).desks()), 1)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            self.assertEqual(self.release_registered(*apply)['status'], 'released')
        self.verify_removed(tip)

    def test_registered_release_keeps_quarantine_when_registry_changes_during_custody_check(self):
        self.register_renumbered_desk()
        registry_path = self.module.governed_worktree_registry_path(self.repo)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()

        def change_neighbor():
            yield self.private_custody
            registry = json.loads(registry_path.read_bytes())
            registry['desks'].append({**registry['desks'][0], 'stack': 'neighbor',
                                      'branch': 'pr/neighbor',
                                      'path': str(self.desk.with_name('neighbor')),
                                      'admin': str(self.index_path(self.repo).parent / 'worktrees/neighbor')})
            registry_path.write_text(json.dumps(registry))
            yield self.private_custody

        apply = self.integration_apply_args(plan)
        with mock.patch.object(self.module, 'observe_governed_private_branch', side_effect=change_neighbor()):
            self.assertIn('registered desk changed', self.release_registered(*apply, status=2))
        self.assertFalse(self.desk.exists())
        self.assertEqual(len(self.module._desk_lifecycle(self.repo).desks()), 2)
        self.assertEqual(len(list(self.desk.parent.glob('.syncwheel-registered-release-*'))), 1)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            self.assertEqual(self.release_registered(*apply)['status'], 'released')
        self.assertEqual([row['stack'] for row in self.module._desk_lifecycle(self.repo).desks()], ['neighbor'])

    def test_registered_release_keeps_quarantine_when_same_tree_branch_advances(self):
        tip = self.register_renumbered_desk()
        tree = self.git('rev-parse', f'{tip}^{{tree}}').decode().strip()
        advanced = self.git('commit-tree', tree, '-p', tip, '-m', 'Same tree new tip').decode().strip()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()

        def advance_during_last_custody_check():
            yield self.private_custody
            yield self.private_custody
            self.git('update-ref', f'refs/heads/{self.branch}', advanced, tip)
            yield self.private_custody

        apply = self.integration_apply_args(plan)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               side_effect=advance_during_last_custody_check()):
            self.assertIn('source branch changed', self.release_registered(*apply, status=2))
        self.assertFalse(self.desk.exists())
        self.assertEqual(len(self.module._desk_lifecycle(self.repo).desks()), 1)
        self.assertEqual(len(list(self.desk.parent.glob('.syncwheel-registered-release-*'))), 1)
        self.assertEqual(self.git('rev-parse', self.branch).decode().strip(), advanced)

    def prepare_legacy_private_desk(self):
        self.git('worktree', 'add', self.desk, self.branch)
        original = self.desk_git('rev-parse', 'HEAD').decode().strip()
        empty = self.desk / 'deps/empty'
        empty.mkdir(parents=True)
        for link in ('deps/empty', 'other/deps/component'):
            (self.desk / link).mkdir(parents=True, exist_ok=True)
            self.desk_git('update-index', '--add', '--cacheinfo', f'160000,{original},{link}')
        self.desk_git('commit', '-m', 'Track inactive gitlinks')
        tip = self.desk_git('rev-parse', 'HEAD').decode().strip()
        manifest = json.loads(self.manifest.read_bytes())
        personal = self.module.personal_manifest_path(self.repo, 'fixture')
        personal.parent.mkdir(parents=True, exist_ok=True)
        manifest['stacks'][0]['commits'] = [tip]
        personal.write_text(json.dumps(manifest))
        manifest['stacks'] = []
        manifest['integration']['stacks'] = []
        self.manifest.write_text(json.dumps(manifest))
        self.private_options = ('--personal', 'fixture', '--legacy-worktree', str(self.desk),
                                '--existing-private-branch', 'recovery/legacy-desk')
        self.private_custody = dict(branch='recovery/legacy-desk', tip=tip)
        return personal, tip, empty

    def test_private_legacy_release_accepts_empty_gitlinks(self):
        personal, tip, _ = self.prepare_legacy_private_desk()
        raw_index = self.index_path(self.desk).read_bytes()
        manifest = personal.read_bytes()
        before = self.snapshot()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()
            self.assertEqual(self.snapshot(), before)
            apply = self.integration_apply_args(plan)
            result = self.release_registered(*apply)
            self.assertEqual(result['status'], 'released')
            self.assertEqual(self.release_registered(*apply), result)
        self.verify_removed(tip)
        self.assertEqual(personal.read_bytes(), manifest)
        self.assertEqual(self.git('rev-parse', result['recoveryRefs']['tip']).decode().strip(), tip)
        capsule = json.loads(self.git('cat-file', 'blob', result['recoveryRefs']['admin']))
        self.assertEqual(base64.b64decode(capsule['index']), raw_index)

    def test_private_legacy_refuses_populated_or_redirected_gitlinks_and_staged_gitlink_changes(self):
        _, tip, empty = self.prepare_legacy_private_desk()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            payload = empty / 'local'
            payload.write_text('keep unsaved data')
            self.assertIn('gitlink is not an empty directory', self.release_registered(status=2))
            self.assertEqual(payload.read_text(), 'keep unsaved data')
            payload.unlink()
            empty.rmdir()
            empty.symlink_to(self.repo)
            self.assertIn('gitlink is not an empty directory', self.release_registered(status=2))
            empty.unlink()
            self.assertIn('local data', self.release_registered(status=2))
            empty.mkdir()
            modules = self.index_path(self.desk).parent / 'modules'
            modules.mkdir()
            self.assertIn('unfinished or unknown Git administration: modules', self.release_registered(status=2))
            modules.rmdir()
            self.desk_git('config', 'diff.ignoreSubmodules', 'all')
            self.desk_git('update-index', '--cacheinfo', f'160000,{tip},deps/empty')
            self.assertIn('unsupported index state', self.release_registered(status=2))
        self.assertTrue(self.desk.is_dir())

    def test_private_legacy_requires_selected_declared_stack_without_registry_overlap(self):
        personal, _, _ = self.prepare_legacy_private_desk()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            self.assertIn('manifest not found', self.release_registered(
                status=2, options=('--personal', 'missing', *self.private_options[2:])))
            self.assertIn('unknown stack', self.release_registered(
                status=2, options=self.private_options[2:]))
            self.assertIn('requires a registered desk', self.release_registered('--attest-device', '123:456', status=2))
            stack = json.loads(personal.read_bytes())['stacks'][0]
            self.module._desk_lifecycle(self.repo).register_created(personal, stack, self.desk)
            self.assertIn('registered desk exists', self.release_registered(status=2))
        self.assertTrue(self.desk.is_dir())

    def test_private_legacy_rechecks_gitlinks_after_last_remote_read(self):
        self.prepare_legacy_private_desk()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()
        quarantine = self.desk.with_name(f".syncwheel-legacy-release-{plan['planDigest'][:16]}")
        payload = quarantine / 'deps/empty/late'

        def write_from_last_remote_read():
            yield self.private_custody
            yield self.private_custody
            payload.write_text('keep late data')
            yield self.private_custody

        apply = self.integration_apply_args(plan)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               side_effect=write_from_last_remote_read()):
            self.assertIn('gitlink is not an empty directory', self.release_registered(*apply, status=2))
        self.assertEqual(payload.read_text(), 'keep late data')
        self.assertFalse(self.desk.exists())

    def test_private_legacy_requires_stable_canonical_manifest(self):
        personal, _, _ = self.prepare_legacy_private_desk()
        original = self.manifest.read_bytes()
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            self.manifest.unlink()
            self.assertIn('existing canonical manifest', self.release_registered(status=2))
            self.manifest.write_bytes(original)
            nested = personal.parent / 'alias' / personal.name
            nested.parent.mkdir()
            nested.write_bytes(personal.read_bytes())
            self.assertIn('canonical manifest or a legacy desk personal manifest', self.release_registered(
                status=2, options=('--manifest', str(nested), *self.private_options[2:])))
            self.assertIn('outside the target', self.release_registered('--repo', str(self.desk), status=2,
                options=('--manifest', str(personal), *self.private_options[2:])))
            plan = self.release_registered()
            canonical = json.loads(original)
            canonical.setdefault('defaults', {})['canonical_remote'] = 'another'
            self.manifest.write_text(json.dumps(canonical))
            self.assertIn('plan changed', self.release_registered(*self.integration_apply_args(plan), status=2))
        self.assertTrue(self.desk.is_dir())

    def test_private_legacy_refuses_overlapping_integration_receipt_or_admin_intent(self):
        personal, _, _ = self.prepare_legacy_private_desk()
        receipt = self.module.integration_desk_receipt_path(self.repo, self.manifest)
        receipt.parent.mkdir(parents=True)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            receipt.write_text(json.dumps({'worktree': str(self.desk)}))
            self.assertIn('overlaps an integration replay receipt', self.release_registered(status=2))
            receipt.write_text(json.dumps({'worktree': str(self.desk.with_name('unrelated'))}))
            plan = self.release_registered()
            directory = self.module._desk_lifecycle(self.repo).intent_directory() / 'integration'
            directory.mkdir(parents=True)
            pending = directory / ('0' * 64 + '.json')
            pending.write_text(json.dumps({'plan': {'path': str(self.desk.with_name('relocated')),
                                                     'admin': plan['admin']}}))
            self.assertIn('overlaps another pending desk release', self.release_registered(status=2))
        self.assertTrue(self.desk.is_dir())

    def set_linux_acl(self, path, attribute='system.posix_acl_access', named_access=4):
        if not sys.platform.startswith('linux') or not hasattr(os, 'setxattr'):
            self.skipTest('requires Linux POSIX ACL xattrs')
        mode = stat.S_IMODE(path.stat().st_mode)
        undefined = 0xffffffff
        entries = (
            (1, (mode >> 6) & 7, undefined), (2, named_access, os.geteuid() + 1),
            (4, (mode >> 3) & 7, undefined), (16, (mode >> 3) & 7, undefined),
            (32, mode & 7, undefined),
        )
        acl = struct.pack('<I', 2) + b''.join(struct.pack('<HHI', *entry) for entry in entries)
        try:
            os.setxattr(path, attribute, acl, follow_symlinks=False)
        except OSError as error:
            if error.errno in {errno.ENOTSUP, errno.EOPNOTSUPP}:
                self.skipTest('fixture filesystem does not support POSIX ACLs')
            raise
        return os.getxattr(path, attribute, follow_symlinks=False)

    def test_private_legacy_archives_and_restores_linux_posix_acls(self):
        _, tip, _ = self.prepare_legacy_private_desk()
        admin = self.index_path(self.desk).parent
        access, default = 'system.posix_acl_access', 'system.posix_acl_default'
        expected = {
            'checkout': {
                '.': {access: self.set_linux_acl(self.desk)},
                '.git': {access: self.set_linux_acl(self.desk / '.git')},
                'alpha.txt': {access: self.set_linux_acl(self.desk / 'alpha.txt')},
            },
            'admin': {
                '.': {default: self.set_linux_acl(admin, default)},
                'index': {access: self.set_linux_acl(admin / 'index')},
                'gitdir': {access: self.set_linux_acl(admin / 'gitdir')},
            },
        }
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()
            result = self.release_registered(*self.integration_apply_args(plan))
        self.verify_removed(tip)
        capsule = json.loads(self.git('cat-file', 'blob', result['recoveryRefs']['admin']))
        encoded = json.loads(base64.b64decode(capsule['linux-posix-acls.json']))
        self.assertEqual({
            root: {name: {attribute: base64.b64decode(raw) for attribute, raw in values.items()}
                   for name, values in paths.items()}
            for root, paths in encoded.items()
        }, expected)
        recovery = self.repo / 'recovery-acl-fixture'
        for root, paths in encoded.items():
            folder = recovery / root
            folder.mkdir(parents=True)
            for name in paths.keys() - {'.'}:
                (folder / name).touch()
            for name, values in paths.items():
                target = folder / name
                for attribute, raw in values.items():
                    os.setxattr(target, attribute, base64.b64decode(raw), follow_symlinks=False)
                    self.assertEqual(os.getxattr(target, attribute, follow_symlinks=False),
                                     expected[root][name][attribute])

    def test_private_legacy_keeps_quarantine_when_acl_changes_after_last_remote_read(self):
        self.prepare_legacy_private_desk()
        entry = self.desk / 'alpha.txt'
        self.set_linux_acl(entry)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            plan = self.release_registered()
        quarantine = self.desk.with_name(f".syncwheel-legacy-release-{plan['planDigest'][:16]}")
        changed = quarantine / entry.name

        def write_acl_from_last_remote_read():
            yield self.private_custody
            yield self.private_custody
            self.set_linux_acl(changed, named_access=6)
            yield self.private_custody

        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               side_effect=write_acl_from_last_remote_read()):
            self.assertIn('desk changed before removal', self.release_registered(
                *self.integration_apply_args(plan), status=2))
        self.assertTrue(changed.is_file())

    def test_private_legacy_refuses_non_acl_xattrs(self):
        self.prepare_legacy_private_desk()
        self.set_linux_acl(self.desk)
        os.setxattr(self.desk / '.git', 'user.fixture', b'unexpected', follow_symlinks=False)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=self.private_custody):
            self.assertIn('extended attributes that cannot be preserved', self.release_registered(status=2))
    def test_regular_legacy_release_still_refuses_posix_acls(self):
        self.git('worktree', 'add', self.desk, self.branch)
        self.set_linux_acl(self.desk)
        self.assertIn('extended attributes that cannot be preserved', self.release_registered(
            status=2, options=('--legacy-worktree', str(self.desk))))

    def test_detached_release_preserves_exact_receipt_index_and_reflog(self):
        receipt, tip = self.build_integration_desk()
        raw_receipt = receipt.read_bytes()
        admin = self.index_path(self.desk).parent
        raw_index = (admin / 'index').read_bytes()
        raw_log = (admin / 'logs' / 'HEAD').read_bytes()
        (admin / 'AUTO_MERGE').write_bytes(self.desk_git('rev-parse', 'HEAD^{tree}'))
        custody = dict(branch='recovery/detached-desk', tip=tip)
        # Restarted operators may intentionally clean up a completed old replay.
        manifest = json.loads(self.manifest.read_bytes())
        manifest['stacks'][0]['title'] = 'Changed after replay'
        self.assertNotEqual(self.module.manifest_digest(manifest), json.loads(raw_receipt)['inputs']['manifest'])
        self.manifest.write_text(json.dumps(manifest))
        before = self.snapshot()
        with mock.patch.object(self.module, 'observe_governed_private_branch', return_value=custody):
            plan = self.release_integration()
            self.assertEqual(self.snapshot(), before)
            apply = self.integration_apply_args(plan)
            result = self.release_integration(*apply)
            self.assertEqual(result['status'], 'released')
            self.assertEqual(self.release_integration(*apply), result)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value={**custody, 'tip': 'changed'}):
            self.assertIn('custody changed', self.release_integration(*apply, status=2))
        self.assertFalse(self.desk.exists())
        self.assertFalse(receipt.exists())
        self.assertEqual(self.git('rev-parse', result['recoveryRefs']['tip']).decode().strip(), tip)
        capsule = json.loads(self.git('cat-file', 'blob', result['recoveryRefs']['admin']))
        self.assertEqual(base64.b64decode(capsule['integration-receipt.json']), raw_receipt)
        self.assertEqual(base64.b64decode(capsule['index']), raw_index)
        self.assertEqual(base64.b64decode(capsule['logs/HEAD']), raw_log)

    def test_detached_release_refuses_unfinished_dirty_and_wrong_custody(self):
        receipt, tip = self.build_integration_desk()
        original = receipt.read_bytes()
        unfinished = json.loads(original)
        unfinished['steps'].append({'stack_id': 'unfinished'})
        receipt.write_text(json.dumps(unfinished))
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               return_value=dict(branch='recovery/detached-desk', tip=tip)):
            self.assertIn('completed replay receipt', self.release_integration(status=2))
            receipt.write_bytes(original)
            (self.desk / 'beta.txt').chmod(0o4644)
            self.assertIn('local data', self.release_integration(status=2))
            (self.desk / 'beta.txt').chmod(0o644)
            (self.desk / 'beta.txt').write_bytes(b'uncommitted work\n')
            self.assertIn('local data', self.release_integration(status=2))
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               side_effect=self.module.SyncwheelError('private branch differs')):
            self.assertIn('private branch differs', self.release_integration(status=2))
        self.assertEqual((self.desk / 'beta.txt').read_bytes(), b'uncommitted work\n')

    def test_detached_release_retries_quarantine_after_custody_changed(self):
        receipt, tip = self.build_integration_desk()
        # Newer Git creates this empty per-worktree files ref store.
        (self.index_path(self.desk).parent / 'refs').mkdir(exist_ok=True)
        custody = dict(branch='recovery/detached-desk', tip=tip)
        with mock.patch.object(self.module, 'observe_governed_private_branch', return_value=custody):
            plan = self.release_integration()
        args = self.integration_apply_args(plan)
        with mock.patch.object(self.module, 'observe_governed_private_branch',
                               side_effect=[custody, {**custody, 'tip': 'changed'}]):
            self.assertIn('custody changed', self.release_integration(*args, status=2))
        self.assertFalse(self.desk.exists())
        self.assertTrue(receipt.is_file())
        replacement = self.desk.with_name('not-a-desk')
        self.desk.symlink_to(replacement)
        with mock.patch.object(self.module, 'observe_governed_private_branch', return_value=custody):
            self.assertIn('an exact path', self.release_integration(*args, status=2))
            self.desk.unlink()
            self.assertEqual(self.release_integration(*args)['status'], 'released')
            self.desk.mkdir()
            self.assertIn('original path occupied', self.release_integration(*args, status=2))

    def test_detached_release_refuses_populated_or_redirected_refs(self):
        receipt, tip = self.build_integration_desk()
        admin = self.index_path(self.desk).parent
        refs = admin / 'refs'
        refs.mkdir(exist_ok=True)
        namespace = refs / 'bisect'
        namespace.mkdir()
        private_ref = namespace / 'good'
        private_ref.write_text(tip + '\n')
        custody = dict(branch='recovery/detached-desk', tip=tip)
        with mock.patch.object(self.module, 'observe_governed_private_branch', return_value=custody):
            self.assertIn('nonempty or redirected worktree refs', self.release_integration(status=2))
            self.assertEqual(private_ref.read_text(), tip + '\n')
            self.assertTrue(receipt.is_file())
            private_ref.unlink()
            namespace.rmdir()
            refs.rmdir()
            refs.symlink_to(admin / 'logs', target_is_directory=True)
            self.assertIn('nonempty or redirected worktree refs', self.release_integration(status=2))
            self.assertTrue(refs.is_symlink())
            self.assertTrue(self.desk.is_dir())

    def test_detached_release_plan_cannot_cross_control_binding_changes(self):
        receipt, tip = self.build_integration_desk()
        custody = dict(branch='recovery/detached-desk', tip=tip)
        with mock.patch.object(self.module, 'observe_governed_private_branch', return_value=custody):
            plan = self.release_integration()
            manifest = json.loads(self.manifest.read_bytes())
            manifest['integration']['branch'] = 'another-integration'
            self.manifest.write_text(json.dumps(manifest))
            error = self.release_integration(*self.integration_apply_args(plan), status=2)
            self.assertIn('plan changed', error)
        self.assertTrue(receipt.is_file())
        self.assertTrue(self.desk.is_dir())

    def test_rebuild_does_not_restore_receipt_removed_or_replaced_after_replay(self):
        receipt, _ = self.build_integration_desk()
        self.assertTrue(receipt.is_file())
        manifest, manifest_path = self.module.load_manifest(self.repo)
        args = self.module.argparse.Namespace(worktree=str(self.desk), repo=str(self.repo),
                                               manifest=str(manifest_path), personal=None)
        original = receipt.read_bytes()

        def delete_receipt(_):
            receipt.unlink()
            return 0

        with mock.patch.object(self.module, 'command_int_rebuild', side_effect=delete_receipt):
            self.module.rebuild_integration_desk(self.repo, manifest, manifest_path, args)
        self.assertFalse(receipt.exists())
        receipt.write_bytes(original)

        def replace_receipt(_):
            candidate = receipt.with_suffix('.next')
            candidate.write_bytes(original)
            candidate.replace(receipt)
            return 0

        with mock.patch.object(self.module, 'command_int_rebuild', side_effect=replace_receipt), \
                mock.patch.object(self.module, 'integration_desk_inputs', wraps=self.module.integration_desk_inputs) as inputs:
            self.module.rebuild_integration_desk(self.repo, manifest, manifest_path, args)
        self.assertEqual(inputs.call_count, 1)
        self.assertEqual(receipt.read_bytes(), original)

    def test_registered_desk_preview_preserves_everything(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        before = self.snapshot()
        listed = json.loads(self.cli('worktree', 'list', '--json').stdout)
        self.assertIn('lanes', listed)
        self.assertEqual([desk['path'] for desk in listed['desks']], [str(self.desk)])
        plan = self.release_preview()
        self.assertEqual(plan['stack'], self.stack)
        self.assertEqual(plan['path'], str(self.desk))
        self.assertEqual(plan['sourceRef'], f'refs/heads/{self.branch}')
        self.assertEqual(plan['sourceTip'], tip)
        self.assertEqual(set(plan['recoveryRefs']), {'tip', 'index', 'staged', 'working', 'receipt'})
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.release_preview()['planDigest'], plan['planDigest'])

    def test_nested_release_preserves_caller_authorization(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        reviewed = self.release_preview()
        auth_key = self.module.MANAGED_REF_MOVE_AUTH_ENV
        auth_dir = self.module.ref_auth_dir(self.repo)
        original_env = self.module.managed_process_env

        for apply in (False, True):
            with self.subTest(apply=apply):
                nonce = self.module.authorize_ref_move(self.repo, reusable=True)
                argv = ['syncwheel', *self.release_args()]
                if apply:
                    argv.extend(('--confirm-writers-stopped', '--plan-digest',
                                 reviewed['planDigest'], '--apply'))
                before = self.snapshot()
                before_nonces = file_tree(auth_dir)
                output = io.StringIO()
                errors = io.StringIO()
                child_nonces = set()

                def inspect_child_env(*args, **kwargs):
                    result = original_env(*args, **kwargs)
                    if result.get(auth_key):
                        child_nonces.add(result[auth_key])
                    return result

                with (
                    contextlib.chdir(self.repo),
                    contextlib.redirect_stdout(output),
                    contextlib.redirect_stderr(errors),
                    mock.patch.object(sys, 'argv', argv),
                    mock.patch.dict(os.environ, {auth_key: nonce}),
                    mock.patch.object(self.module, 'SYNCWHEEL_REF_AUTH_REPO', self.repo),
                    mock.patch.object(self.module, 'SYNCWHEEL_OWNS_REF_MOVES', True),
                    mock.patch.object(self.module, 'managed_process_env', side_effect=inspect_child_env),
                ):
                    self.assertEqual(self.module.main(), 0, errors.getvalue())
                    self.assertEqual(self.module.SYNCWHEEL_REF_AUTH_REPO, self.repo)
                    self.assertTrue(self.module.SYNCWHEEL_OWNS_REF_MOVES)
                    self.assertEqual(os.environ[auth_key], nonce)

                self.assertIn(nonce, before_nonces)
                self.assertEqual(file_tree(auth_dir), before_nonces)
                self.assertNotIn(nonce, child_nonces)
                self.assertEqual(len(child_nonces), int(apply))
                report = json.loads(output.getvalue())
                if apply:
                    self.assertEqual(report['status'], 'released')
                    self.verify_removed(tip)
                    expected_refs = {ref.encode() for ref in reviewed['recoveryRefs'].values()}
                    before_refs = set(before['refs'].splitlines())
                    after_refs = set(self.snapshot()['refs'].splitlines())
                    self.assertTrue(before_refs.issubset(after_refs))
                    self.assertEqual({ref.split()[0] for ref in after_refs - before_refs}, expected_refs)
                else:
                    self.assertEqual(report, reviewed)
                    self.assertEqual(self.snapshot(), before)

    def test_apply_removes_registration_and_recovers_distinct_index_and_working_tree(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        files = file_tree(self.desk)
        files.pop('.git')
        staged_diff = self.desk_git('diff', '--cached', '--binary')
        working_diff = self.desk_git('diff', '--binary')
        before = self.snapshot()
        plan = self.release_preview()
        applied = json.loads(self.release_apply(plan).stdout)
        self.assertEqual(applied['status'], 'released')
        self.assertEqual(applied['recoveryRefs'], plan['recoveryRefs'])
        self.verify_removed(tip)
        self.restore_and_compare(plan['recoveryRefs'], tip, files, staged_diff, working_diff,
                                 before['desk_index'][2])
        after = self.snapshot()
        for key in ('head', 'index', 'manifest', 'ignore', 'primary_product'):
            self.assertEqual(after[key], before[key], key)

    def restore_and_compare(self, refs, tip, files, staged_diff, working_diff, index):
        restored = self.fixture.tmp / 'restored'
        self.assertEqual(self.git('rev-parse', refs['tip']).decode().strip(), tip)
        self.assertEqual(self.git('rev-parse', refs['staged'] + '^').decode().strip(), tip)
        self.assertEqual(self.git('rev-parse', refs['working'] + '^'),
                         self.git('rev-parse', refs['staged']))
        self.assertEqual(self.git('cat-file', 'blob', refs['index']), index)
        receipt = json.loads(self.git('cat-file', 'blob', refs['receipt']))
        self.git('worktree', 'add', '--detach', '--no-checkout', restored, refs['tip'])
        self.git('read-tree', refs['working'], cwd=restored)
        self.git('checkout-index', '--all', cwd=restored)
        for name, attributes in receipt['files'].items():
            path = restored / name
            if attributes['type'] == 'directory':
                path.mkdir(parents=True, exist_ok=True)
            if attributes['type'] != 'symlink':
                path.chmod(attributes['mode'])
        self.index_path(restored).write_bytes(self.git('cat-file', 'blob', refs['index']))
        recovered = file_tree(restored)
        recovered.pop('.git')
        self.assertEqual(recovered, files)
        self.assertEqual(self.git('rev-parse', 'HEAD', cwd=restored).decode().strip(), tip)
        self.git('diff', '--cached', '--exit-code', refs['staged'], cwd=restored)
        self.assertEqual(self.git('diff', '--cached', '--binary', cwd=restored), staged_diff)
        self.assertEqual(self.git('diff', '--binary', cwd=restored), working_diff)

    def test_explicit_legacy_worktree_release_requires_exact_path(self):
        self.desk.parent.mkdir(parents=True, exist_ok=True)
        self.git('worktree', 'add', self.desk, self.branch)
        tip = self.desk_git('rev-parse', 'HEAD').decode().strip()
        self.dirty_desk()
        before = self.snapshot()
        self.cli(*self.release_args(), expected=2)
        self.cli(*self.release_args('--legacy-worktree', str(self.desk.parent)), expected=2)
        self.assertEqual(self.snapshot(), before)
        legacy = ('--legacy-worktree', str(self.desk))
        plan = self.release_preview(*legacy)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(json.loads(self.release_apply(plan, *legacy).stdout)['status'], 'released')
        self.verify_removed(tip)

    def test_archive_remedy_executes_release_then_archive(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        args = ('stack', 'archive', self.stack, '--reason', 'Archive reviewed changes',
                '--resume-intent', 'Restore if needed')
        before = self.snapshot()

        blocked = self.cli(*args, expected=2)

        self.assertEqual(self.snapshot(), before)
        remedy = next(line[line.index('syncwheel stack release-desk'):].strip()
                      for line in blocked.stderr.splitlines() if 'syncwheel stack release-desk' in line)
        command = shlex.split(remedy)
        self.assertEqual(command[:4], ['syncwheel', 'stack', 'release-desk', self.stack])
        release = json.loads(self.cli(*command[1:]).stdout)
        self.cli(*command[1:], '--confirm-writers-stopped', '--plan-digest',
                 release['planDigest'], '--apply')
        self.verify_removed(tip)
        archive = json.loads(self.cli(*args).stdout)
        self.cli(*args, '--plan-digest', archive['planDigest'], '--apply')
        self.assertEqual(self.fixture.read_manifest()['stacks'], [])
        self.assertEqual(self.git('rev-parse', release['recoveryRefs']['tip']).decode().strip(), tip)

    def test_apply_requires_confirmation_of_stopped_writers(self):
        self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        before = self.snapshot()
        self.cli(*self.release_args(), '--plan-digest', plan['planDigest'], '--apply', expected=2)
        self.assertEqual(self.snapshot(), before)

    def test_new_working_edit_invalidates_reviewed_plan(self):
        self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        (self.desk / 'beta.txt').write_bytes(b'new writer bytes\n')
        latest = self.snapshot()

        self.release_apply(plan, expected=2)

        self.assertEqual(self.snapshot(), latest)

    def test_source_ref_advance_invalidates_reviewed_plan(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        advanced = self.git('commit-tree', tip + '^{tree}', '-p', tip,
                            '-m', 'Concurrent source advance').decode().strip()
        self.git('update-ref', f'refs/heads/{self.branch}', advanced, tip)
        latest = self.snapshot()

        self.release_apply(plan, expected=2)

        self.assertEqual(self.snapshot(), latest)

    def test_legacy_release_refuses_primary_and_manual_ambiguous_path(self):
        manual = self.fixture.tmp / 'manual'
        self.git('worktree', 'add', manual, self.branch)
        self.desk = manual
        before = self.snapshot()
        self.cli(*self.release_args(), expected=2)
        self.cli(*self.release_args('--legacy-worktree', str(self.repo)), expected=2)
        self.assertEqual(self.snapshot(), before)

    def test_legacy_release_refuses_moved_foreign_governed_lane(self):
        opened = self.fixture.run_cli(
            'worktree', 'open', 'foreign', '--json',
            extra_env={'SYNCWHEEL_LANE_OWNER': 'fixture-foreign'},
        )
        lane = json.loads(opened.stdout)['lane']
        old_path = Path(lane['path'])
        self.desk = old_path.with_name('moved-foreign')
        self.git('worktree', 'move', old_path, self.desk)
        self.desk_git('switch', '-qc', 'different-checked-out-branch')
        manifest = self.fixture.read_manifest()
        manifest['stacks'][0]['branch'] = 'different-checked-out-branch'
        self.manifest.write_text(json.dumps(manifest))
        before = self.snapshot()

        refused = self.cli(*self.release_args('--legacy-worktree', str(self.desk)), expected=2)

        self.assertIn('governed worktree lane foreign', refused.stderr)
        self.assertEqual(self.snapshot(), before)

    def test_pending_lane_cleanup_preview_keeps_metadata_and_desk_identity(self):
        self.rebuild_desk()
        self.dirty_desk()
        self.cli('worktree', 'open', 'unrelated')
        self.fixture.run_cli_until_cleanup_sigkill(
            'after_cleanup_intent', 'worktree', 'release', 'unrelated',
            '--reason', 'Fixture interruption', '--apply',
        )
        before = self.snapshot()

        self.release_preview()
        self.assertEqual(self.snapshot(), before)
        listed = json.loads(self.cli('worktree', 'list', '--json').stdout)

        self.assertEqual([desk['path'] for desk in listed['desks']], [str(self.desk)])
        self.assertEqual(self.snapshot(), before)

    def test_ignored_bytes_refuse_before_any_removal(self):
        self.rebuild_desk()
        ignored = self.desk / 'ignored.bin'
        ignored.write_bytes(b'\x00retained ignored bytes')
        with (self.repo / '.git' / 'info' / 'exclude').open('a') as stream:
            stream.write('\nignored.bin\n')
        self.desk_git('check-ignore', str(ignored))
        before = self.snapshot()

        self.cli(*self.release_args(), expected=2)

        self.assertEqual(self.snapshot(), before)

    def test_nested_repo_refuses_before_any_removal(self):
        self.rebuild_desk()
        nested = self.desk / 'nested'
        self.git('init', '-q', nested)
        (nested / 'private.txt').write_text('nested repository work\n')
        before = self.snapshot()

        self.cli(*self.release_args(), expected=2)

        self.assertEqual(self.snapshot(), before)

    def test_non_regular_file_refuses_before_any_removal(self):
        self.rebuild_desk()
        fifo = self.desk / 'pipe'
        os.mkfifo(fifo)
        inode = fifo.lstat().st_ino
        before = self.snapshot()

        self.cli(*self.release_args(), expected=2)

        self.assertEqual(self.snapshot(), before)
        self.assertEqual(fifo.lstat().st_ino, inode)

    def test_unmerged_index_refuses_before_any_removal(self):
        self.rebuild_desk()
        beta = self.desk_git('rev-parse', 'HEAD:beta.txt').strip()
        alpha = self.desk_git('rev-parse', 'HEAD:alpha.txt').strip()
        subprocess.run(
            ['git', 'update-index', '--index-info'], cwd=self.desk, check=True,
            input=(b'0 ' + b'0' * len(beta) + b'\tbeta.txt\n'
                   + b'100644 ' + beta + b' 1\tbeta.txt\n'
                   + b'100644 ' + alpha + b' 2\tbeta.txt\n'),
        )
        self.assertTrue(self.desk_git('ls-files', '-u'))
        before = self.snapshot()

        self.cli(*self.release_args(), expected=2)

        self.assertEqual(self.snapshot(), before)

    def test_edit_after_recovery_refs_keeps_latest_checkout(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        original = self.module.DeskLifecycle.verify_refs
        calls = []

        def verify_then_edit(lifecycle, checked_plan, objects):
            original(lifecycle, checked_plan, objects)
            calls.append(checked_plan['planDigest'])
            (self.desk / 'beta.txt').write_bytes(b'latest concurrent writer\n')

        before = self.snapshot()
        with mock.patch.object(self.module.DeskLifecycle, 'verify_refs', verify_then_edit):
            status, stderr = self.invoke_release_apply(plan)
        self.assertEqual(calls, [plan['planDigest']])
        self.assertEqual(status, 2, stderr)
        self.assertEqual((self.desk / 'beta.txt').read_bytes(), b'latest concurrent writer\n')
        self.assertEqual(self.git('rev-parse', self.branch).decode().strip(), tip)
        after = self.snapshot()
        for key in ('manifest', 'head', 'index', 'desk_index', 'worktrees'):
            self.assertEqual(after[key], before[key], key)

    def interrupt_removal(self, plan, mutate=None):
        original = self.module._StackRepository.git
        held = []

        def fail_remove(repository, root, *args, **kwargs):
            if args[:3] == ('worktree', 'remove', '--force'):
                path = Path(args[3])
                held.append(path)
                if mutate is not None:
                    mutate(path)
                raise self.module.SyncwheelError('fixture removal failed')
            return original(repository, root, *args, **kwargs)

        with mock.patch.object(self.module._StackRepository, 'git', fail_remove):
            status, stderr = self.invoke_release_apply(plan)
        self.assertEqual(status, 2, stderr)
        self.assertIn('fixture removal failed', stderr)
        self.assertEqual(len(held), 1)
        return held[0]

    def test_failed_removal_retries_same_generation_without_touching_replacement(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        held = self.interrupt_removal(plan)
        self.assertTrue(held.is_dir())
        self.assertEqual((held / 'beta.txt').read_bytes(), b'working state\n')
        self.assertFalse(self.desk.exists())
        proof = {kind: self.git('rev-parse', ref) for kind, ref in plan['recoveryRefs'].items()}
        self.git('worktree', 'add', '-b', 'replacement', self.desk, 'main')
        (self.desk / 'replacement.bin').write_bytes(b'new worktree generation\x00')
        replacement = file_tree(self.desk)
        replacement_index = file_state(self.index_path(self.desk))
        refused = self.release_apply(plan, expected=2)
        self.assertIn('original desk path was replaced', refused.stderr)
        self.assertTrue(held.is_dir())
        self.assertEqual(file_tree(self.desk), replacement)
        self.assertEqual(file_state(self.index_path(self.desk)), replacement_index)
        (self.desk / 'replacement.bin').unlink()
        self.git('worktree', 'remove', self.desk)

        applied = json.loads(self.release_apply(plan).stdout)

        self.assertEqual(applied['status'], 'released')
        self.assertEqual(applied['planDigest'], plan['planDigest'])
        self.assertFalse(held.exists())
        self.assertNotIn(os.fsencode(held), self.git('worktree', 'list', '--porcelain', '-z'))
        self.assertFalse(self.desk.exists())
        self.assertEqual(self.git('rev-parse', self.branch).decode().strip(), tip)
        self.assertEqual({kind: self.git('rev-parse', ref) for kind, ref in plan['recoveryRefs'].items()},
                         proof)

    def test_retry_refuses_symbolic_quarantine_path_before_scanning_it(self):
        self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        held = self.interrupt_removal(plan)
        destination = held.with_name('desk-preserved-by-owner')
        held.rename(destination)
        held.symlink_to(destination, target_is_directory=True)
        preserved = file_tree(destination)
        before = self.snapshot()

        with mock.patch.object(self.module.DeskLifecycle, 'scan_checkout') as scan:
            status, stderr = self.invoke_release_apply(plan)

        self.assertEqual(status, 2, stderr)
        self.assertIn('symbolic link', stderr)
        scan.assert_not_called()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(file_tree(destination), preserved)
        self.assertEqual(held.readlink(), destination)

    def test_archive_after_relocation_prints_exact_retry_for_original_intent(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        held = self.interrupt_removal(plan)

        blocked = self.cli(
            'stack', 'archive', self.stack, '--reason', 'Archive reviewed changes',
            '--resume-intent', 'Restore if needed', expected=2,
        )

        remedy = next(line[line.index('syncwheel stack release-desk'):].strip()
                      for line in blocked.stderr.splitlines() if 'syncwheel stack release-desk' in line)
        command = shlex.split(remedy)
        self.assertEqual(command[:4], ['syncwheel', 'stack', 'release-desk', self.stack])
        self.assertIn('--apply', command)
        self.assertEqual(command[command.index('--plan-digest') + 1], plan['planDigest'])
        applied = json.loads(self.cli(*command[1:]).stdout)
        self.assertEqual(applied['status'], 'released')
        self.assertFalse(held.exists())
        self.verify_removed(tip)

    def test_valid_refs_with_wrong_working_tree_cannot_release_desk(self):
        self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        original = self.module.DeskLifecycle.make_objects
        before = self.snapshot()

        def replace_working_tree(lifecycle, *args, **kwargs):
            objects = original(lifecycle, *args, **kwargs)
            staged = objects['staged']
            objects['working'] = self.git(
                'commit-tree', staged + '^{tree}', '-p', staged, '-m', 'Wrong recovery tree',
            ).decode().strip()
            return objects

        with mock.patch.object(
            self.module.DeskLifecycle, 'make_objects', autospec=True,
            side_effect=replace_working_tree,
        ) as make_objects:
            status, stderr = self.invoke_release_apply(plan)
        make_objects.assert_called_once()
        self.assertEqual(status, 2, stderr)
        self.assertIn('working tree does not reproduce', stderr)
        after = self.snapshot()
        for key in ('manifest', 'head', 'index', 'worktrees', 'desk_files', 'desk_index',
                    'registry', 'ledger'):
            self.assertEqual(after[key], before[key], key)

    def test_retry_completes_each_partial_removal_without_recreating_refs(self):
        for missing in ('checkout', 'admin'):
            with self.subTest(missing=missing):
                tip = self.rebuild_desk()
                self.dirty_desk()
                plan = self.release_preview()
                admin = Path(plan['snapshot']['admin'])
                held = self.interrupt_removal(
                    plan, lambda path: shutil.rmtree(path if missing == 'checkout' else admin),
                )
                self.assertEqual(held.exists(), missing == 'admin')
                self.assertEqual(admin.exists(), missing == 'checkout')
                proof = {kind: self.git('rev-parse', ref) for kind, ref in plan['recoveryRefs'].items()}
                if missing == 'checkout':
                    self.git('worktree', 'add', '-b', 'replacement-admin', self.desk, 'main')
                    (self.desk / 'replacement.bin').write_bytes(b'untouched replacement')
                    replacement = file_tree(self.desk)

                result = json.loads(self.release_apply(plan).stdout)

                self.assertEqual(result['status'], 'released')
                self.assertFalse(admin.exists())
                self.assertFalse(held.exists())
                self.assertNotIn(os.fsencode(held), self.git('worktree', 'list', '--porcelain', '-z'))
                if missing == 'checkout':
                    self.assertEqual(file_tree(self.desk), replacement)
                    self.assertEqual(self.desk_git('branch', '--show-current'), b'replacement-admin\n')
                    (self.desk / 'replacement.bin').unlink()
                    self.git('worktree', 'remove', self.desk)
                self.verify_removed(tip)
                self.assertEqual(
                    {kind: self.git('rev-parse', ref) for kind, ref in plan['recoveryRefs'].items()},
                    proof,
                )

    def test_retry_recreates_unanchored_objects_pruned_after_durable_intent(self):
        tip = self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        before = self.snapshot()
        registry = self.module.governed_worktree_registry_path(self.repo)
        intent = registry.parent / 'desk-release' / (plan['planDigest'] + '.json')

        with mock.patch.object(
            self.module._StackRepository, 'publish_desk_recovery_refs',
            side_effect=self.module.SyncwheelError('fixture interrupted before ref publication'),
        ) as publish:
            status, stderr = self.invoke_release_apply(plan)

        publish.assert_called_once()
        self.assertEqual(status, 2, stderr)
        self.assertIn('fixture interrupted before ref publication', stderr)
        prepared = json.loads(intent.read_bytes())
        self.assertEqual(prepared['plan'], plan)
        after = self.snapshot()
        for key in ('refs', 'head', 'index', 'manifest', 'worktrees', 'desk_files', 'desk_index'):
            self.assertEqual(after[key], before[key], key)
        working = prepared['objects']['working']
        self.git('cat-file', '-e', working)
        self.git('prune', '--expire=now')
        pruned = subprocess.run(
            ['git', 'cat-file', '-e', working], cwd=self.repo, capture_output=True,
        )
        self.assertNotEqual(pruned.returncode, 0)

        applied = json.loads(self.release_apply(plan).stdout)

        self.assertEqual(applied['status'], 'released')
        self.verify_removed(tip)
        for kind, ref in plan['recoveryRefs'].items():
            self.assertEqual(self.git('rev-parse', ref).decode().strip(), prepared['objects'][kind])

    def test_retry_after_removal_started_refuses_missing_recovery_object(self):
        self.rebuild_desk()
        self.dirty_desk()
        plan = self.release_preview()
        held = self.interrupt_removal(plan)
        working = self.git('rev-parse', plan['recoveryRefs']['working']).decode().strip()
        objects = Path(os.fsdecode(self.git('rev-parse', '--absolute-git-dir').strip())) / 'objects'
        (objects / working[:2] / working[2:]).unlink()
        preserved = file_tree(held)
        before = self.snapshot()

        result = self.release_apply(plan, expected=2)

        self.assertTrue(result.stderr)
        self.assertEqual(file_tree(held), preserved)
        self.assertEqual(self.snapshot(), before)
