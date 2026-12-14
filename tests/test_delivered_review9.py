"""Round-nine regressions; every repository and proc tree is disposable."""

import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

import test_delivered_worktrees as fixtures
import syncwheel as api
import syncwheel_delivered as retirement
from syncwheel_delivered_checks import checkout_bytes_hold
from syncwheel_retired_snapshot import snapshot_path


OLD = {'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'}


class RetirementRoundNineTest(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.DeliveredTest(); self.c.setUp(); self.addCleanup(self.c.doCleanups)

    def delete(self, c=None):
        c = c or self.c
        return c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)

    def observed_cleanup_cli(self, c, command):
        marker = c.tmp / 'cleanup-reached'
        bootstrap = f"""
import sys, runpy
from pathlib import Path
script = sys.argv.pop(1)
sys.path.insert(0, str(Path(script).parent))
import syncwheel_delivered as retirement
retirement.require_no_visible_lane_users = lambda path: {{'code': None, 'unreadable_others': set()}}
retirement.inspect_retirement_users = lambda paths: {{str(path): {{'code': None, 'unreadable_others': set()}} for path in paths}}
import syncwheel_worktrees as worktrees
for name in ('reconcile_governed_worktrees', 'governed_worktree_cleanup_candidates'):
    real = getattr(worktrees.GovernedWorktrees, name)
    def observed(self, *args, _real=real, **kwargs):
        Path({str(marker)!r}).touch()
        return _real(self, *args, **kwargs)
    setattr(worktrees.GovernedWorktrees, name, observed)
sys.argv[0] = script
runpy.run_path(script, run_name='__main__')
"""
        result = subprocess.run([sys.executable, '-c', bootstrap, str(api.__file__), *command,
                                 '--repo', str(c.repo)], cwd=c.tmp, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(marker.exists(), 'command must reach its real cleanup path')

    def test_b1_restored_lane_survives_bulk_and_preflight_matrix_after_lease_expires(self):
        commands = [('gc', '--no-fetch'), ('gc', '--apply', '--no-fetch'),
                    ('stack', 'set', 'other', 'main'), ('sync',), ('publish',),
                    ('reconcile', '--apply', '--no-fetch', '--rebuild', 'none', '--skip-integration')]
        for variant in ('clean', 'dirty', 'ignored', 'commit', 'amended'):
            for command in commands:
                with self.subTest(variant=variant, command=command):
                    c = fixtures.DeliveredTest(); c.setUp()
                    try:
                        c.cli('stack', 'create', 'other')
                        c.g(c.repo, 'add', '.syncwheel/manifest.json'); c.g(c.repo, 'commit', '-qm', 'control')
                        path = c.worktree(); c.merge(path); lane = c.lane(path)
                        operation = c.aside()
                        c.engine.restore_retired(operation['operation'], apply=True)
                        registry, _ = api.load_governed_worktree_registry(c.repo)
                        saved = registry['lanes'][0]
                        self.assertGreater(saved['lease_expires_at'], lane['lease_expires_at'])
                        saved['lease_expires_at'] = '2000-01-01T00:00:00Z'
                        api.save_governed_worktree_registry(c.repo, registry)
                        if variant == 'dirty': (path / 'feature').write_text('working change')
                        if variant in {'ignored', 'commit', 'amended'}: (path / 'result.secret').write_text('valuable')
                        if variant in {'commit', 'amended'}:
                            (path / 'feature').write_text('new source')
                            c.g(path, 'add', 'feature'); c.g(path, 'commit', '-qm', 'new source')
                            if variant == 'amended': c.g(path, 'commit', '--amend', '-qm', 'amended source')
                        head = c.g(path, 'rev-parse', 'HEAD')
                        content = (path / 'feature').read_bytes()
                        self.assertEqual(c.g(c.repo, 'status', '--porcelain'), '')
                        self.observed_cleanup_cli(c, command)
                        self.assertTrue(path.exists()); self.assertEqual((path / 'feature').read_bytes(), content)
                        self.assertEqual(c.g(c.repo, 'rev-parse', 'feature'), head)
                        if variant in {'ignored', 'commit', 'amended'}: self.assertEqual((path / 'result.secret').read_text(), 'valuable')
                        self.assertTrue(any(row['id'] == lane['id'] for row in api.load_governed_worktree_registry(c.repo)[0]['lanes']))
                        self.assertEqual(c.engine.plan(False)['kept'][0]['code'], 'restored_kept')
                    finally: c.doCleanups()

    def test_b1_protection_is_durable_before_restore_unlock_and_named_gc_releases_it(self):
        c = self.c; path = c.worktree(); c.merge(path); c.lane(path); operation = c.aside()
        def stop(stage):
            if stage == 'delivered_after_restore_unlock': raise RuntimeError('interrupted restore')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): c.engine.restore_retired(operation['operation'], apply=True)
        c.engine.retire_delivered_worktrees(c.engine.plan(False), delete_retired=False)
        self.assertTrue(path.exists())
        c.engine.restore_retired(operation['operation'], apply=True)
        selected = c.engine.plan(False, selected_lanes=['feature'])
        result = c.engine.retire_delivered_worktrees(selected, lanes=['feature'], delete_retired=True)
        self.assertEqual(result['failures'], [], result); self.assertFalse(path.exists())

    def test_b1_explicit_named_release_ends_retention(self):
        from syncwheel_restored import kept_lane
        c = self.c; path = c.worktree(); c.merge(path); lane = c.lane(path)
        operation = c.aside(); c.engine.restore_retired(operation['operation'], apply=True)
        c.cli('worktree', 'release', lane['id'], '--reason', 'finished', '--apply')
        self.assertIsNone(kept_lane(api.load_ledger_events(c.repo, c.manifest_path), lane))
        self.assertFalse(path.exists())

    def test_b1_restored_desks_and_plain_worktrees_are_kept_until_named(self):
        for desk in (False, True):
            c = fixtures.DeliveredTest(); c.setUp()
            try:
                path = c.worktree(); c.merge(path)
                if desk: c.register_desk(path)
                operation = c.aside(); c.engine.restore_retired(operation['operation'], apply=True)
                self.assertEqual(c.engine.plan(False)['kept'][0]['code'], 'restored_kept')
                plan = c.engine.plan(False, selected_lanes=[operation['operation']])
                result = c.engine.retire_delivered_worktrees(plan, lanes=[operation['operation']], delete_retired=True)
                self.assertEqual(result['failures'], [], result); self.assertFalse(path.exists())
            finally: c.doCleanups()

    def test_b2_reused_inode_never_removes_another_administration(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_folder_deleted': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        admin = Path(operation['admin']); shutil.rmtree(admin)
        other = c.repo / 'elsewhere' / path.name
        c.g(c.repo, 'worktree', 'add', '-q', '--detach', str(other), 'main')
        self.assertEqual(Path(c.g(other, 'rev-parse', '--absolute-git-dir')), admin)
        (other / 'foreign').write_text('new unique work'); c.g(other, 'add', '.'); c.g(other, 'commit', '-qm', 'foreign work')
        head = c.g(other, 'rev-parse', 'HEAD'); real = Path.lstat
        def reused(entry, *args, **kwargs):
            info = real(entry, *args, **kwargs)
            if entry == admin:
                return SimpleNamespace(st_dev=operation['admin_identity'][0], st_ino=operation['admin_identity'][1], st_mode=info.st_mode)
            return info
        with mock.patch.object(Path, 'lstat', reused): result = self.delete()
        self.assertEqual(result['failures'], [], result); self.assertTrue(admin.exists())
        c.g(c.repo, 'gc', '--prune=now'); self.assertEqual(c.g(other, 'rev-parse', 'HEAD'), head)

    def test_b2_interrupted_private_admin_removal_ignores_a_reused_public_name(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        private = snapshot_path(operation).with_suffix('.admin')
        def stop(stage):
            if stage == 'delivered_during_admin_delete':
                (private / 'gitdir').unlink(); raise RuntimeError('partial administration deletion')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        other = c.repo / 'elsewhere' / path.name
        c.g(c.repo, 'worktree', 'add', '-q', '--detach', str(other), 'main')
        admin = Path(c.g(other, 'rev-parse', '--absolute-git-dir'))
        self.assertEqual(admin, Path(operation['admin']))
        result = self.delete()
        self.assertEqual(result['failures'], [], result); self.assertFalse(private.exists()); self.assertTrue(admin.exists())
        self.assertEqual(c.g(other, 'rev-parse', '--show-toplevel'), str(other))

    def test_b3_process_only_filter_ident_and_encoding_compare_checkout_bytes(self):
        c = self.c; path = c.worktree()
        (path / '.gitattributes').write_text('identity.txt ident\nencoded.txt working-tree-encoding=UTF-16\n')
        (path / 'identity.txt').write_text('$Id$\n')
        (path / 'encoded.txt').write_bytes('text\n'.encode('utf-16'))
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'attributes', env=OLD)
        # Git status normalises these bytes; the strict checkout proof must not.
        self.assertEqual(checkout_bytes_hold(path, retirement.git)['code'], 'filtered_working_bytes')
        c.g(path, 'checkout-index', '--force', 'identity.txt')
        real_run = retirement.subprocess.run
        c.g(path, 'config', 'filter.fixture.process', 'fixture-process')
        (path / '.gitattributes').write_text('identity.txt filter=fixture\n')
        real_git = retirement.git
        def attributes(command, *args, **kwargs):
            if 'check-attr' in command:
                return SimpleNamespace(returncode=0, stdout=b'identity.txt\0filter\0fixture\0')
            if 'cat-file' in command and '--filters' in command:
                return SimpleNamespace(returncode=0, stdout=b'clean checkout\n')
            return real_run(command, *args, **kwargs)
        with mock.patch('syncwheel_delivered_checks.subprocess.run', side_effect=attributes):
            self.assertEqual(checkout_bytes_hold(path, real_git)['code'], 'filtered_working_bytes')

    def test_b3_encoding_attribute_preserves_non_checkout_bytes(self):
        c = self.c; path = c.worktree()
        (path / '.gitattributes').write_text('encoded.txt working-tree-encoding=UTF-16\n')
        (path / 'encoded.txt').write_bytes(b'\xfe\xff' + 'text\n'.encode('utf-16-be'))
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'encoded source', env=OLD)
        self.assertEqual(checkout_bytes_hold(path, retirement.git)['code'], 'filtered_working_bytes')

    def test_b2_missing_owned_lock_names_the_native_lock_recovery(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_folder_deleted': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        c.g(c.repo, 'worktree', 'unlock', operation['destination'])
        result = self.delete()
        self.assertIn('git worktree lock --reason', result['failures'][0]['remedy'])
        c.g(c.repo, 'worktree', 'lock', '--reason', operation['lock'], operation['destination'])
        self.assertEqual(self.delete()['failures'], [])

    def test_m1_native_maintenance_and_status_do_not_permanently_hold_deletion(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        c.g(c.repo, 'gc'); c.g(c.repo, 'reflog', 'expire', '--all'); c.g(Path(operation['destination']), 'status')
        result = self.delete(); self.assertEqual(result['failures'], [], result); self.assertEqual(len(result['deleted']), 1)

    def test_m1_changed_index_is_a_strict_hold(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        saved = Path(operation['destination']); (saved / 'feature').write_text('staged only')
        c.g(saved, 'add', 'feature'); (saved / 'feature').write_text('feature\n')
        result = self.delete(); self.assertEqual(result['failures'][0]['code'], 'index_changed')

    def test_m2_old_reflog_message_comments_and_scissors_are_not_drafts(self):
        c = self.c; path = c.worktree()
        c.g(path, 'commit', '--amend', '-qm', 'previous message', env=OLD)
        c.g(path, 'commit', '--amend', '-qm', 'current message', env=OLD); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'COMMIT_EDITMSG').write_text('previous message\n# editor help\n# ------------------------ >8 ------------------------\nignored editor text\n')
        c.aside(grace=0); result = self.delete(); self.assertEqual(result['failures'], [], result)

    def test_m3_real_sparse_checkout_missing_paths_are_not_hidden_edits(self):
        c = self.c; path = c.worktree()
        for name in ('keep', 'omit'):
            directory = path / name; directory.mkdir(); (directory / 'file').write_text('tracked')
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'directories', env=OLD)
        c.g(path, 'sparse-checkout', 'set', 'keep'); c.merge(path)
        self.assertFalse((path / 'omit/file').exists())
        c.aside(grace=0); result = self.delete(); self.assertEqual(result['failures'], [], result)

    def test_m4_numbered_mypy_sqlite_caches_are_recognised(self):
        import sqlite3
        c = self.c; path = c.worktree()
        with (path / '.gitignore').open('a') as stream: stream.write('.mypy_cache/\n')
        c.g(path, 'add', '.gitignore'); c.g(path, 'commit', '-qm', 'ignore cache', env=OLD); c.merge(path)
        root = path / '.mypy_cache/3.13'; root.mkdir(parents=True)
        for name in ('cache.db', 'cache.42.db'):
            with sqlite3.connect(root / name) as database: database.execute('create table fixture (value text)')
        c.aside(grace=0); result = self.delete(); self.assertEqual(result['failures'], [], result)

    def test_m5_pnpm_workspace_state_and_virtual_node_modules_are_recognised(self):
        c = self.c; path = c.worktree(); c.merge(path)
        root = path / 'node_modules'; package = root / '.pnpm/library@1/node_modules/library'
        package.mkdir(parents=True); (package / 'package.json').write_text('{}')
        virtual = root / '.pnpm/node_modules'; virtual.mkdir(); (virtual / 'library').symlink_to('../library@1/node_modules/library')
        (root / '.pnpm-workspace-state.1.json').write_text('{"version":1}')
        c.aside(grace=0); result = self.delete(); self.assertEqual(result['failures'], [], result)

    def test_m6_fresh_branches_at_delivered_head_need_their_own_commits(self):
        c = self.c; path = c.worktree(); c.g(c.repo, 'merge', '--ff-only', 'feature'); c.merge(path, method='merge')
        head = c.g(path, 'rev-parse', 'HEAD')
        fresh = c.repo / 'var/syncwheel/fresh'; c.g(c.repo, 'worktree', 'add', '-qb', 'fresh', str(fresh), 'main')
        c.lane(fresh, base=head)
        plan = c.engine.plan(False)
        self.assertIn('no_own_commits', [row['code'] for row in plan['held'] if row['path'] == str(fresh)])
        unknown = c.repo / 'var/syncwheel/unknown'; c.g(c.repo, 'worktree', 'add', '-qb', 'unknown', str(unknown), 'main')
        (c.repo / '.git/logs/refs/heads/unknown').unlink()
        self.assertIn('no_own_commits', [row['code'] for row in c.engine.plan(False)['held'] if row['path'] == str(unknown)])

    def test_m7_a_new_lane_at_the_old_path_is_visible_and_releasable(self):
        c = self.c; path = c.worktree(); c.merge(path); c.lane(path); c.aside()
        c.g(c.repo, 'worktree', 'add', '-qb', 'two', str(path), 'main'); c.lane(path, id='two')
        listed = json.loads(c.cli('worktree', 'list', '--json'))
        self.assertIn('two', [row['id'] for row in listed['lanes']])
        c.cli('worktree', 'release', 'two', '--reason', 'finished', '--apply')
        self.assertFalse(path.exists())

    def test_m7_a_new_desk_at_the_old_path_keeps_its_identity(self):
        c = self.c; path = c.worktree(); c.merge(path); c.register_desk(path); c.aside()
        c.g(c.repo, 'worktree', 'add', '-qb', 'two', str(path), 'main'); desk = c.register_desk(path)
        listed = json.loads(c.cli('worktree', 'list', '--json'))
        self.assertIn(desk, listed['desks'])
        plan = c.engine.plan(False)
        self.assertTrue(any(row['path'] == str(path) for key in ('candidates', 'held', 'unknown') for row in plan[key]))

    def test_messages_manual_unlock_restores_and_missing_admin_names_recovery(self):
        c = self.c; path = c.worktree(); c.merge(path); operation = c.aside()
        c.g(c.repo, 'worktree', 'unlock', operation['destination'])
        c.engine.restore_retired(operation['operation'], apply=True)
        # A plain worktree is selected by its restored operation ID.
        plan = c.engine.plan(False, selected_lanes=[operation['operation']])
        result = c.engine.retire_delivered_worktrees(plan, lanes=[operation['operation']])
        operation = result['newly_set_aside'][0]; shutil.rmtree(operation['admin'])
        with self.assertRaisesRegex(api.SyncwheelError, 'git worktree repair'):
            c.engine.restore_retired(operation['operation'], apply=True)

    def test_messages_deinitialized_submodule_is_named(self):
        c = self.c; path = c.worktree(); c.submodule(path)
        c.g(path, 'submodule', 'deinit', '-f', 'module'); c.merge(path)
        c.aside(grace=0); result = self.delete()
        self.assertEqual(result['failures'][0]['code'], 'submodule_deinitialized')
        self.assertIn('deinitialized submodule', result['failures'][0]['remedy'])

    def test_messages_started_deletion_prints_forward_recovery(self):
        c = self.c; path = c.worktree(); c.merge(path); c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_delete_started': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.delete()
        listing = c.cli('worktree', 'list')
        self.assertIn('syncwheel gc --apply --delivered', listing)
        self.assertNotIn('syncwheel worktree restore-retired', listing)

    def test_docs_preserve_cache_deletion_and_normalisation_boundaries(self):
        contract = Path(api.__file__).parents[1] / 'docs/design/housekeeping-after-merge.md'
        text = ' '.join(contract.read_text().split())
        self.assertIn('Files a person places inside recognised node_modules', text)
        self.assertIn('can be deleted in phase 2', text)
        self.assertIn('line-ending-only differences are not compared byte for byte', text)
        self.assertIn('Only an explicitly named `worktree release <lane> --apply`', text)


class ParentMountReviewTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name); self.work = self.base / 'worktree'; self.work.mkdir()
        self.proc = self.base / 'proc'; self.process = self.proc / '321'
        (self.process / 'ns').mkdir(parents=True); (self.process / 'fd').mkdir()
        (self.proc / 'self/ns').mkdir(parents=True)
        (self.proc / 'self/ns/mnt').symlink_to('mnt:[1]'); (self.process / 'ns/mnt').symlink_to('mnt:[2]')
        info = self.work.stat(); self.device = f'{os.major(info.st_dev)}:{os.minor(info.st_dev)}'
        (self.proc / 'self/mountinfo').write_text(f'1 0 {self.device} / / rw - ext4 fixture rw\n')
        (self.process / 'root').symlink_to('/')
        (self.process / 'cwd').symlink_to('/sandbox')
        (self.process / 'maps').write_text('')
        self.mounts = f'1 0 {self.device} / / rw - ext4 fixture rw\n2 1 {self.device} {self.base} /sandbox rw - ext4 fixture rw\n'
        (self.process / 'mountinfo').write_text(self.mounts)

    def inspect(self):
        from syncwheel_retire_copy import inspect_lane_users
        return inspect_lane_users(self.work, self.proc)

    def test_b4_parent_mount_alone_does_not_hold(self):
        self.assertIsNone(self.inspect()['code'])

    def test_b4_parent_mount_cwd_inside_holds(self):
        (self.process / 'cwd').unlink(); (self.process / 'cwd').symlink_to('/sandbox/worktree')
        self.assertEqual(self.inspect()['code'], 'visible_process')

    def test_b4_parent_mount_open_descriptor_inside_holds(self):
        (self.process / 'fd/1').symlink_to('/sandbox/worktree/file')
        self.assertEqual(self.inspect()['code'], 'visible_process')

    def test_b4_direct_bind_of_worktree_holds(self):
        with (self.process / 'mountinfo').open('a') as stream:
            stream.write(f'3 1 {self.device} {self.work} /direct rw - ext4 fixture rw\n')
        self.assertEqual(self.inspect()['code'], 'visible_process')

    def test_b4_parent_mount_mapping_inside_holds(self):
        major, minor = (int(value) for value in self.device.split(':'))
        (self.process / 'maps').write_text(f'1000-2000 rw-p 0 {major:x}:{minor:x} 1 /sandbox/worktree/mapped\n')
        self.assertEqual(self.inspect()['code'], 'visible_process')

    def test_b4_untranslatable_paths_only_hold_for_a_possible_matching_device(self):
        (self.process / 'mountinfo').write_text(f'2 1 {self.device} {self.base} /sandbox rw - ext4 fixture rw\n')
        (self.process / 'cwd').unlink(); (self.process / 'cwd').symlink_to('/unknown')
        self.assertEqual(self.inspect()['code'], 'in_use_unknown')
        (self.process / 'mountinfo').write_text('2 1 999:999 /foreign /sandbox rw - ext4 fixture rw\n')
        self.assertIsNone(self.inspect()['code'])
