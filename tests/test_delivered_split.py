"""Set-aside-only CLI contract and crash recovery in disposable fixtures."""

import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import SimpleNamespace
import unittest
from unittest import mock

import test_delivered_worktrees as fixtures
import syncwheel as api


class RetirementSplitTest(unittest.TestCase):
    def setUp(self):
        self.c = fixtures.DeliveredTest()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)

    def test_plain_gc_does_not_set_aside_and_explicit_delivered_does(self):
        c = self.c; path = c.worktree(); c.merge(path)
        c.command_gc('apply')
        self.assertTrue(path.exists())
        self.assertEqual(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)), {})
        result = c.command_gc('apply', 'delivered')['delivered_worktrees']
        self.assertEqual(result['failures'], [], result)
        self.assertEqual(len(result['retired']), 1)
        self.assertFalse(path.exists())
        self.assertTrue(Path(result['retired'][0]['destination']).exists())

    def test_list_reads_lstat_sizes_without_opening_files_or_following_links(self):
        c = self.c; path = c.worktree(); c.merge(path)
        outside = c.tmp / 'outside'; outside.mkdir(); (outside / 'large').write_text('external' * 100)
        (path / 'link.secret').symlink_to(outside, target_is_directory=True)
        (path / 'result.secret').write_text('private')
        operation = c.aside()
        destination = Path(operation['destination'])
        expected = sum((destination / name).lstat().st_size for name in (
            '.git', '.gitignore', 'base', 'feature', '.syncwheel/manifest.json', 'link.secret', 'result.secret'))
        before = api.load_ledger_events(c.repo, c.manifest_path)
        registry = api.load_governed_worktree_registry(c.repo)[0]
        with mock.patch.object(Path, 'open', side_effect=AssertionError('listing must not open files')):
            view = c.engine.sized_retired_view(operation)
        self.assertEqual(view['bytes'], expected)
        self.assertEqual(view['path'], str(path))
        self.assertEqual(view['branch'], 'feature')
        self.assertTrue(view['set_aside_at'])
        listed = json.loads(c.cli('worktree', 'list', '--json'))['retired'][0]
        self.assertEqual(listed['bytes'], expected)
        self.assertIn('restore-retired', listed['restore_command'])
        self.assertEqual(c.engine.restore_retired(operation['operation'])['bytes'], expected)
        self.assertEqual(api.load_ledger_events(c.repo, c.manifest_path), before)
        self.assertEqual(api.load_governed_worktree_registry(c.repo)[0], registry)

    def test_status_and_gc_do_not_enumerate_set_aside_folders_or_report_size(self):
        c = self.c; path = c.worktree(); c.merge(path)
        operation = c.aside()
        destination = Path(operation['destination'])
        real_iterdir, real_scandir = Path.iterdir, os.scandir
        def iterdir(path):
            if path.is_relative_to(destination):
                self.fail('status/gc must not enumerate the set-aside folder')
            return real_iterdir(path)
        def scandir(path='.'):
            if path is not None and not isinstance(path, int) and Path(os.fsdecode(path)).is_relative_to(destination):
                self.fail('status/gc must not scan the set-aside folder')
            return real_scandir(path)
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False, json=True)
        output = io.StringIO()
        with mock.patch.object(Path, 'iterdir', iterdir), mock.patch.object(os, 'scandir', side_effect=scandir):
            with contextlib.redirect_stdout(output):
                api.command_status(args)
            status = json.loads(output.getvalue())
            self.assertEqual(len(status['retired_worktrees']), 1)
            self.assertNotIn('bytes', status['retired_worktrees'][0])
            self.assertNotIn('bytes', c.engine.retired_view(dict(operation, bytes=123)))
            for flags in (('delivered',), ('apply', 'delivered')):
                rows = c.command_gc(*flags)['delivered_worktrees']['set_aside']
                self.assertEqual(len(rows), 1)
                self.assertNotIn('bytes', rows[0])

    def test_cleanup_cli_routes_cannot_delete_a_set_aside_folder(self):
        c = self.c; path = c.worktree(); c.merge(path); c.lane(path)
        (path / 'result.secret').write_text('irreplaceable')
        operation = c.aside(); saved = Path(operation['destination'])
        commands = [
            ('gc', '--no-fetch'), ('gc', '--apply', '--no-fetch'),
            ('gc', '--delivered', '--no-fetch'), ('gc', '--apply', '--delivered', '--no-fetch'),
            ('gc', '--apply', '--lane', 'feature', '--no-fetch'),
            ('gc', '--apply', '--delivered', '--lane', 'feature', '--no-fetch'),
            ('worktree', 'release', 'feature', '--reason', 'finished', '--apply'),
            ('stack', 'release-desk', 'feature', '--reason', 'finished', '--apply'),
            ('int', 'release-desk', '--worktree', str(saved), '--existing-private-branch', 'feature',
             '--reason', 'finished', '--confirm-writers-stopped', '--apply'),
            ('stack', 'close', 'feature', '--force', '--delete-branch'),
            ('worktree', 'retire-copy', 'feature', '--reason', 'finished', '--apply', '--confirm-writers-stopped'),
            ('channel', 'close', 'fixture', '--delete-local', '--apply'),
            ('reconcile', '--apply', '--no-fetch', '--rebuild', 'none', '--skip-integration'),
            ('sync',), ('publish',),
        ]
        # Refusals are valid, argparse failures are not evidence of a guarded cleanup route.
        for command in commands:
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(api.__file__), *command, '--repo', str(c.repo)],
                                        cwd=c.tmp, text=True, capture_output=True, timeout=60)
                self.assertIn(result.returncode, (0, 1, 2), result.stdout + result.stderr)
                self.assertNotIn('usage:', result.stderr, result.stderr)
                self.assertNotIn('Traceback', result.stderr, result.stderr)
                self.assertTrue(saved.exists(), result.stdout + result.stderr)
                self.assertEqual((saved / 'result.secret').read_text(), 'irreplaceable')
                self.assertTrue(Path(operation['admin']).exists())
                self.assertEqual(c.g(c.repo, 'rev-parse', 'feature'), operation['head'])
                self.assertEqual(c.g(saved, 'rev-parse', 'HEAD'), operation['head'])

    def test_direct_stack_branch_pruning_refuses_retirement_custody(self):
        c = self.c; path = c.worktree(); c.merge(path)
        operation = c.aside()
        c.manifest['stacks'] = [{'id': 'feature', 'base': 'main', 'branch': 'feature',
                                 'commits': [operation['head']]}]
        c.manifest_path.write_text(json.dumps(c.manifest))
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None,
                               stack='feature', delete_branch=True, force=True, reason='finished')
        with self.assertRaisesRegex(api.SyncwheelError, 'retirement protects this branch'):
            api.command_stack_close(args)
        self.assertEqual(c.g(c.repo, 'rev-parse', 'feature'), operation['head'])
        self.assertTrue(Path(operation['destination']).exists())

    def test_missing_or_wrong_delivery_receipt_and_moved_target_cannot_set_aside(self):
        c = self.c; path = c.worktree(); proof = c.merge(path, receipt=False)
        self.assertFalse(c.engine.plan(False)['candidates'])
        c.g(c.repo, 'update-ref', 'refs/remotes/origin/main', c.base)
        api.append_ledger_event(c.repo, 'github_pr_merge_prepared', {'plan': {
            'operationId': 'false-proof', 'branch': 'feature', 'baseBranch': 'main',
            'repository': 'example/project'}}, c.manifest_path)
        for head in ('0' * 40, proof['head']):
            api.append_ledger_event(c.repo, 'github_pr_merge_receipt', {
                'operationId': 'false-proof', 'status': 'succeeded', 'pullRequest': {'number': 7},
                'headSha': head, 'mergeCommit': proof['mergeCommit'], 'mergedAt': proof['mergedAt']}, c.manifest_path)
            result = c.command_gc('apply', 'delivered')['delivered_worktrees']
            self.assertFalse(result['retired'])
            self.assertTrue(path.exists())

    def test_sigkill_at_every_set_aside_and_restore_stage_with_intervening_cleanup(self):
        stages = [('aside', stage) for stage in ('after_intent', 'before_move', 'after_rename',
                  'after_repair', 'after_detach', 'after_set_aside', 'after_registry')]
        stages += [('restore', stage) for stage in ('before_restore_move', 'after_restore_move',
                   'before_restore_unlock', 'after_restore_unlock', 'after_restored')]
        for action, stage in stages:
            with self.subTest(action=action, stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path); c.lane(path)
                    (path / 'result.secret').write_text('preserve through interruption')
                    if action == 'restore': c.aside()
                    marker = c.tmp / 'stopped'
                    source = f'''
import json, os, signal
from pathlib import Path
import syncwheel as api
import syncwheel_delivered as retirement
root = Path({str(c.repo)!r})
manifest_path = Path({str(c.manifest_path)!r})
engine = retirement.DeliveredWorktrees(api, root, json.loads(manifest_path.read_text()), manifest_path)
def checkpoint(name):
    if name == 'delivered_' + {stage!r}:
        Path({str(marker)!r}).touch()
        os.kill(os.getpid(), signal.SIGSTOP)
api.governed_worktree_cleanup_checkpoint = checkpoint
if {action!r} == 'restore':
    identifier = next(iter(engine.pending(api.load_ledger_events(root, manifest_path))))
    engine.restore_retired(identifier, apply=True)
else:
    engine.retire_delivered_worktrees(engine.plan(False))
'''
                    with subprocess.Popen([sys.executable, '-c', source], env={**os.environ,
                            'PYTHONPATH': str(Path(api.__file__).parent)}, cwd=c.tmp,
                            start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                        deadline = time.monotonic() + 60
                        while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                            time.sleep(.02)
                        if not marker.exists():
                            if child.poll() is None: os.killpg(child.pid, signal.SIGINT)
                            out, err = child.communicate(timeout=10)
                            self.fail(f'checkpoint {stage} not reached: {out!r} {err!r}')
                        os.killpg(child.pid, signal.SIGKILL)
                        child.communicate(timeout=10)
                        self.assertEqual(child.returncode, -signal.SIGKILL)
                    c.g(c.repo, 'worktree', 'prune', '--expire', 'now')
                    c.g(c.repo, 'gc', '--prune=now')
                    c.cli('gc', '--no-fetch'); c.cli('gc', '--apply', '--no-fetch')
                    c.cli('status', '--json')
                    # Only explicit delivered apply resumes the reversible operation.
                    c.command_gc('apply', 'delivered')
                    operations = c.engine.operations(api.load_ledger_events(c.repo, c.manifest_path))
                    for operation in operations.values():
                        if operation['state'] != 'restored': c.engine.restore_retired(operation['operation'], apply=True)
                    self.assertEqual((path / 'feature').read_text(), 'feature\n')
                    self.assertEqual((path / 'result.secret').read_text(), 'preserve through interruption')
                    self.assertFalse(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)))
                finally:
                    c.doCleanups()
