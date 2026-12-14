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

    def test_b4_untranslatable_paths_remain_held(self):
        (self.process / 'mountinfo').write_text(f'2 1 {self.device} {self.base} /sandbox rw - ext4 fixture rw\n')
        (self.process / 'cwd').unlink(); (self.process / 'cwd').symlink_to('/unknown')
        self.assertEqual(self.inspect()['code'], 'in_use_unknown')
        (self.process / 'mountinfo').write_text('2 1 999:999 /foreign /sandbox rw - ext4 fixture rw\n')
        self.assertEqual(self.inspect()['code'], 'in_use_unknown')

