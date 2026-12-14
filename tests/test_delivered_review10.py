"""Reversible retirement regressions, using only disposable repositories/proc trees."""

import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest import mock

import test_delivered_worktrees as fixtures
import test_delivered_review9 as round9
import syncwheel as api
import syncwheel_delivered as retirement
from syncwheel_restored import kept_lane, pending_checkout, release_command


class RetirementRoundTenTest(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.DeliveredTest()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def restored_lane(self):
        c = self.c
        path = c.worktree(); c.merge(path); c.lane(path)
        (path / 'result.secret').write_text('valuable ignored result')
        operation = c.aside()
        c.engine.restore_retired(operation['operation'], apply=True)
        registry, _ = api.load_governed_worktree_registry(c.repo)
        lane = registry['lanes'][0]
        lane['lease_expires_at'] = '2000-01-01T00:00:00Z'
        api.save_governed_worktree_registry(c.repo, registry)
        return path, lane, c.engine.operations(self.events())[operation['operation']]

    def events(self):
        return api.load_ledger_events(self.c.repo, self.c.manifest_path)

    def release_args(self, lane, apply=True):
        return SimpleNamespace(repo=str(self.c.repo), manifest=None, personal=None,
                               lane=lane['id'], reason='finished', apply=apply, json=True,
                               existing_private_branch=None)

    def gc(self, *, lanes=None, delivered=False):
        args = SimpleNamespace(repo=str(self.c.repo), manifest=None, personal=None,
                               fetch=False, apply=True, delivered=delivered, lanes=lanes, json=True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = api.command_gc(args)
        return result, json.loads(output.getvalue())

    def assert_retained(self, path, lane):
        self.assertTrue(path.is_dir())
        self.assertEqual((path / 'result.secret').read_text(), 'valuable ignored result')
        self.assertIsNotNone(kept_lane(self.events(), lane))

    def test_refused_dirty_release_then_plain_gc_keeps_expired_restored_lane(self):
        path, lane, _ = self.restored_lane()
        (path / 'feature').write_text('working change')
        with self.assertRaises(api.SyncwheelError):
            api.command_worktree_release(self.release_args(lane))
        self.assert_retained(path, lane)
        self.assertEqual(self.gc()[0], 0)
        self.assert_retained(path, lane)
        self.assertEqual((path / 'feature').read_text(), 'working change')

    def test_failed_or_interrupted_reap_retains_until_named_retry(self):
        path, lane, _ = self.restored_lane()
        for outcome in ((False, {'code': 'archive_push_failed', 'remedy': 'retry'}), OSError('interrupted')):
            with self.subTest(outcome=outcome):
                options = {'side_effect': outcome} if isinstance(outcome, OSError) else {'return_value': outcome}
                with mock.patch.object(api, 'reap_governed_worktree_lane', **options):
                    with self.assertRaises((api.SyncwheelError, OSError)):
                        api.command_worktree_release(self.release_args(lane))
                self.assertEqual(self.gc()[0], 0)
                self.assert_retained(path, lane)
        self.c.cli('worktree', 'release', lane['id'], '--reason', 'finished', '--apply')
        self.assertIsNone(kept_lane(self.events(), lane))
        self.assertFalse(path.exists())

    def test_failed_named_aside_preserves_retention_and_bulk_gc_does_not_resume_it(self):
        path, lane, _ = self.restored_lane()
        def stop(stage):
            if stage == 'delivered_after_intent':
                raise OSError('interrupted before lock')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            self.assertEqual(self.gc(lanes=[lane['id']], delivered=True)[0], 1)
        self.assert_retained(path, lane)
        self.assertEqual(self.gc()[0], 0)
        self.assert_retained(path, lane)
        self.assertEqual(self.gc(lanes=[lane['id']], delivered=True)[0], 0)
        self.assertIsNone(kept_lane(self.events(), lane))
        self.assertFalse(path.exists())

    def test_failed_plain_restored_aside_requires_same_named_retry(self):
        c = self.c
        path = c.worktree(); c.merge(path)
        (path / 'result.secret').write_text('valuable ignored result')
        previous = c.aside()
        c.engine.restore_retired(previous['operation'], apply=True)
        def stop(stage):
            if stage == 'delivered_after_intent':
                raise OSError('interrupted plain retirement')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            self.assertEqual(self.gc(lanes=[previous['operation']], delivered=True)[0], 1)
        self.assertEqual(self.gc()[0], 0)
        self.assertTrue(path.exists())
        self.assertEqual((path / 'result.secret').read_text(), 'valuable ignored result')
        self.assertFalse(c.engine.operations(self.events())[previous['operation']].get('keep_released'))
        self.assertEqual(self.gc(lanes=[previous['operation']], delivered=True)[0], 0)
        self.assertFalse(path.exists())
        self.assertTrue(c.engine.operations(self.events())[previous['operation']]['keep_released'])

    def test_retention_ends_idempotently_after_durable_set_aside_on_resume(self):
        path, lane, previous = self.restored_lane()
        def stop(stage):
            if stage == 'delivered_after_set_aside':
                raise OSError('interrupted after terminal receipt')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            self.assertEqual(self.gc(lanes=[lane['id']], delivered=True)[0], 1)
        self.assertFalse(path.exists())
        self.assertIsNotNone(kept_lane(self.events(), lane))
        self.assertEqual(self.gc(lanes=[lane['id']], delivered=True)[0], 0)
        self.assertEqual(self.gc(lanes=[lane['id']], delivered=True)[0], 0)
        releases = [event for event in self.events() if event['type'] == retirement.RELEASED
                    and event['payload']['operation'] == previous['operation']]
        self.assertEqual(len(releases), 1)
        self.assertIsNone(kept_lane(self.events(), lane))

    def test_printed_release_is_preview_and_restored_preview_lists_ignored_files(self):
        path, lane, operation = self.restored_lane()
        command = release_command(operation)
        self.assertNotIn('--apply', command)
        self.assertIn('worktree release ' + lane['id'], command)
        kept = self.c.engine.plan(False)['kept'][0]
        self.assertNotIn('--apply', kept['remedy'])
        self.assertIn('including ignored files', kept['remedy'])
        # A dirty checkout must still offer a useful, read-only inventory.
        (path / 'feature').write_text('working change')
        preview = json.loads(self.c.cli('worktree', 'release', lane['id'], '--reason', 'finished', '--json'))
        self.assertFalse(preview['applied'])
        self.assertIn('result.secret', preview['ignoredFiles'])
        self.assertIn('including ignored files', preview['releaseWarning'])
        self.assert_retained(path, lane)
        plain = dict(operation, saved_lane=None)
        self.assertNotIn('--apply', release_command(plain))
        self.assertIn('--lane ' + operation['operation'], release_command(plain))

    def test_plain_sigkill_after_intent_then_two_gc_applies_have_one_operation(self):
        c = self.c
        path = c.worktree(); c.merge(path)
        bootstrap = """
import os, signal, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import syncwheel as api
import syncwheel_delivered as d
repo = Path(sys.argv[2])
manifest, manifest_path = api.require_manifest(repo, str(repo), None, None)
d.require_no_visible_lane_users = lambda path: {'code': None, 'unreadable_others': set()}
d.inspect_retirement_users = lambda paths: {str(p): {'code': None, 'unreadable_others': set()} for p in paths}
def stop(stage):
    if stage == 'delivered_after_intent': os.kill(os.getpid(), signal.SIGKILL)
api.governed_worktree_cleanup_checkpoint = stop
engine = d.DeliveredWorktrees(api, repo, manifest, manifest_path)
engine.retire_delivered_worktrees(engine.plan(False), delete_retired=False)
"""
        child = subprocess.run([sys.executable, '-c', bootstrap, str(Path(api.__file__).parent), str(c.repo)],
                               cwd=c.tmp, text=True, capture_output=True, timeout=30)
        self.assertEqual(child.returncode, -signal.SIGKILL, child.stdout + child.stderr)
        operation = next(iter(c.engine.pending(self.events()).values()))
        self.assertTrue(pending_checkout(operation, path))
        self.assertFalse(pending_checkout(dict(operation, checkout_identity=[-1, -1]), path))
        diagnostics = [{'id': None, 'path': str(path), 'branch': 'feature', 'code': 'unregistered_worktree'}]
        api.delivered_worktree_hints(c.repo, c.manifest, c.manifest_path, diagnostics,
                                    c.engine.records(), api.load_governed_worktree_registry(c.repo)[0])
        self.assertEqual(diagnostics, [])
        real_git = retirement.git
        def fail_lock(repo, *args, **kwargs):
            if args[:2] == ('worktree', 'lock'):
                raise OSError('transient lock failure')
            return real_git(repo, *args, **kwargs)
        # Keeping the folder in place on both attempts exposes duplicate intents.
        with mock.patch.object(retirement, 'git', side_effect=fail_lock):
            for _ in range(2):
                self.assertEqual(self.gc()[0], 1)
        intents = [event for event in self.events() if event['type'] == retirement.INTENT]
        self.assertEqual(len(intents), 1)
        self.assertEqual(self.gc()[0], 0)
        self.assertEqual(self.gc()[0], 0)
        self.assertEqual(len([event for event in self.events() if event['type'] == retirement.INTENT]), 1)
        self.assertEqual(len(c.engine.operations(self.events())), 1)
        self.assertFalse(path.exists())
        self.assertTrue((Path(operation['destination']) / 'feature').is_file())


class ProcessRoundTenTest(unittest.TestCase):
    def setUp(self):
        self.c = round9.ParentMountReviewTest()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def test_mapped_device_mismatch_still_holds_translated_path(self):
        c = self.c
        major, minor = (int(value) for value in c.device.split(':'))
        (c.process / 'maps').write_text(f'1000-2000 rw-p 0 {major + 1:x}:{minor:x} 1 /sandbox/worktree/mapped\n')
        self.assertEqual(c.inspect()['code'], 'visible_process')

    def test_foreign_namespace_with_own_root_holds_unknown(self):
        c = self.c
        (c.process / 'root').unlink()
        (c.process / 'root').symlink_to('/jail')
        self.assertEqual(c.inspect()['code'], 'in_use_unknown')
