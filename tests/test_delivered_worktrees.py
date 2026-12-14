"""Delivered retirement uses disposable local remotes and a fake forge."""

import contextlib
import datetime
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import syncwheel as api
import syncwheel_delivered as delivered
import syncwheel_github as github


class DeliveredTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='syncwheel-delivered-test-')
        self.addCleanup(self.temp.cleanup)
        self.tmp = Path(self.temp.name)
        self.repo = self.tmp / 'repo'
        self.remote = self.tmp / 'origin.git'
        self.env = mock.patch.dict(os.environ, {'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_CONFIG_NOSYSTEM': '1',
                                                'SYNCWHEEL_UPDATE_MODE': 'off', 'SYNCWHEEL_LANE_OWNER': 'fixture'})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.g(self.tmp, 'init', '--bare', '-q', str(self.remote))
        self.g(self.tmp, 'init', '-q', '-b', 'main', str(self.repo))
        self.g(self.repo, 'config', 'user.name', 'Fixture')
        self.g(self.repo, 'config', 'user.email', 'fixture@example.invalid')
        (self.repo / '.gitignore').write_text('var/\n.syncwheel/ledger/\n.syncwheel/profile.local.json\nnode_modules/\n*.secret\n*.pyc\n')
        (self.repo / 'base').write_text('base\n')
        self.g(self.repo, 'add', '.')
        self.g(self.repo, 'commit', '-qm', 'base')
        self.base = self.g(self.repo, 'rev-parse', 'HEAD')
        self.g(self.repo, 'remote', 'add', 'origin', str(self.remote))
        self.g(self.repo, 'push', '-qu', 'origin', 'main')
        self.manifest = {'version': 1, 'repository_mode': 'delivery', 'syncwheel_tracking': 'git-tracked',
                         'syncwheel_worktree_root': 'var/syncwheel',
                         'defaults': {'base_branch': 'main', 'base_ref': 'origin/main',
                                      'canonical_remote': 'origin', 'publication_remote': 'origin'},
                         'integration': {'branch': 'main', 'base': 'origin/main', 'stacks': []}, 'stacks': []}
        self.manifest_path = self.repo / '.syncwheel/manifest.json'
        self.manifest_path.parent.mkdir()
        self.manifest_path.write_text(json.dumps(self.manifest))
        self.g(self.repo, 'add', '.syncwheel/manifest.json')
        self.g(self.repo, 'commit', '-qm', 'manifest')
        self.g(self.repo, 'push', '-q', 'origin', 'main')
        self.engine = delivered.DeliveredWorktrees(api, self.repo, self.manifest, self.manifest_path)
        self.forge = mock.patch.object(api, 'github_adapter_request', side_effect=AssertionError('unexpected forge read'))
        self.forge.start()
        self.addCleanup(self.forge.stop)

    def g(self, path, *args, env=None):
        result = subprocess.run(['git', *args], cwd=path, text=True, capture_output=True,
                                env={**os.environ, **(env or {})})
        if result.returncode:
            self.fail(result.stderr)
        return result.stdout.strip()

    def worktree(self, name='feature', detached=False, path=None):
        path = path or self.repo / 'var/syncwheel' / name
        self.g(self.repo, 'worktree', 'add', '-q', '-b', name, str(path), 'main',
               env={'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'})
        (path / 'feature').write_text(name + '\n')
        self.g(path, 'add', 'feature')
        self.g(path, 'commit', '-qm', 'feature', env={'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'})
        if detached:
            self.g(path, 'checkout', '-q', '--detach', env={'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'})
            self.g(self.repo, 'branch', '-D', name)
        return path

    def merge(self, path, method='squash', base='main', receipt=True):
        head = self.g(path, 'rev-parse', 'HEAD')
        if method == 'merge':
            self.g(self.repo, 'merge', '--no-ff', '--no-edit', head)
        elif method == 'squash':
            self.g(self.repo, 'merge', '--squash', head)
            self.g(self.repo, 'commit', '-qm', 'squash feature')
        else:
            self.g(self.repo, 'cherry-pick', head)
        merge = self.g(self.repo, 'rev-parse', 'HEAD')
        self.g(self.repo, 'push', '-q', 'origin', 'HEAD:refs/heads/' + base)
        evidence = {'repository': 'example/project', 'head': head, 'base': base, 'number': 7,
                    'mergeCommit': merge, 'mergedAt': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        if receipt:
            api.append_ledger_event(self.repo, 'github_pr_merge_prepared', {'plan': {
                'operationId': head, 'baseBranch': base, 'repository': 'example/project'}}, self.manifest_path)
            api.append_ledger_event(self.repo, 'github_pr_merge_receipt', {
                'operationId': head, 'status': 'succeeded', 'pullRequest': {'number': 7},
                'headSha': head, 'mergeCommit': merge, 'mergedAt': evidence['mergedAt']}, self.manifest_path)
        return evidence

    def lane(self, path, **changes):
        lane = {'id': path.name, 'owner': 'fixture', 'path': str(path), 'base': self.base,
                'branch': self.g(path, 'branch', '--show-current'), 'state': 'active', 'full': False,
                'created_at': '2020-01-01T00:00:00Z', 'lease_expires_at': '2020-01-02T00:00:00Z', **changes}
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['lanes'].append(lane)
        api.save_governed_worktree_registry(self.repo, registry)
        return lane

    def snapshot(self):
        return {str(p.relative_to(self.repo)): p.read_bytes() for p in self.repo.rglob('*')
                if p.is_file() and '__pycache__' not in str(p)}

    def candidate(self, path, plan=None):
        return next(c for c in (plan or self.engine.plan(False))['candidates'] if c['path'] == str(path))

    def assert_hold(self, path, code):
        plan = self.engine.plan(False)
        self.assertIn(code, [h['code'] for h in plan['held'] if h['path'] == str(path)], plan)
        self.assertTrue(path.exists())

    def test_merge_methods_retire_plain_desks_and_keep_refs(self):
        for method in ('squash', 'merge', 'rebase'):
            with self.subTest(method=method):
                path = self.worktree(method)
                self.merge(path, method)
                refs = self.g(self.repo, 'show-ref')
                plan = self.engine.plan(False)
                self.candidate(path, plan)
                outcome = self.engine.retire_delivered_worktrees(plan, fetch=False)
                self.assertEqual(outcome['failures'], [])
                self.assertFalse(path.exists())
                self.assertEqual(self.g(self.repo, 'show-ref'), refs)
                before = self.snapshot()
                self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['retired'], [])
                # Acquiring the existing registry lock must not rewrite persistent state.
                self.assertEqual(self.snapshot(), before)

    def test_preview_including_fresh_fetch_changes_no_repository_bytes(self):
        path = self.worktree()
        self.merge(path)
        before = self.snapshot()
        with mock.patch.object(api, 'github_pr_merge_local_profile', return_value={}):
            self.candidate(path, self.engine.plan(True))
        self.assertEqual(self.snapshot(), before)

    def test_expiry_off_and_old_root_registered_lane(self):
        path = self.worktree()
        self.merge(path)
        lane = self.lane(path)
        self.manifest['syncwheel_worktree_root'] = 'var/new-root'
        with mock.patch.object(api, 'effective_worktree_policy', return_value={'expiry': 'off'}):
            result = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertEqual(result['failures'], [])
        self.assertFalse(path.exists())
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])
        terminal = [e['payload'] for e in api.load_ledger_events(self.repo, self.manifest_path)
                    if e['type'] == 'governed_worktree_reaped'][-1]
        self.assertEqual((terminal['reason'], terminal['pr_number'], terminal['branch_kept']), ('delivered', 7, True))
        self.assertEqual(terminal['lane'], lane['id'])

    def test_detached_head_gets_local_recovery_ref(self):
        path = self.worktree(detached=True)
        proof = self.merge(path)
        result = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertFalse(path.exists())
        ref = result['retired'][0]['recovery_ref']
        self.assertEqual(self.g(self.repo, 'rev-parse', ref), proof['head'])

    def test_primary_current_directory_and_outside_root_holds(self):
        self.assert_hold(self.repo, 'primary_checkout')
        path = self.worktree()
        self.merge(path)
        previous = Path.cwd()
        try:
            os.chdir(path)
            self.assert_hold(path, 'current_directory')
        finally:
            os.chdir(previous)
        outside = self.worktree('outside', path=self.tmp / 'outside')
        self.assert_hold(outside, 'outside_root')

    def test_dirty_untracked_ignored_operation_and_git_lock_holds(self):
        path = self.worktree()
        self.merge(path)
        for name, code in [('feature', 'dirty'), ('untracked', 'dirty'), ('private.secret', 'ignored_content')]:
            target = path / name
            original = target.read_bytes() if target.exists() else None
            target.write_text('local bytes')
            self.assert_hold(path, code)
            if original is None:
                target.unlink()
            else:
                target.write_bytes(original)
        admin = Path(self.g(path, 'rev-parse', '--absolute-git-dir'))
        for name, code in [('CHERRY_PICK_HEAD', 'operation_in_progress'), ('index.lock', 'git_lock')]:
            target = admin / name
            target.write_text('local operation')
            self.assert_hold(path, code)
            target.unlink()
        (path / 'node_modules').mkdir()
        (path / 'node_modules/cache').write_text('regenerable')
        self.candidate(path)

    def test_assume_unchanged_cannot_hide_working_bytes(self):
        path = self.worktree()
        self.merge(path)
        self.g(path, 'update-index', '--assume-unchanged', 'feature')
        (path / 'feature').write_text('precious bytes')
        self.assert_hold(path, 'dirty')

    def test_visible_process_and_foreign_worktree_lock_holds(self):
        path = self.worktree()
        self.merge(path)
        self.g(self.repo, 'worktree', 'lock', '--reason', 'foreign', str(path))
        self.assert_hold(path, 'worktree_locked')
        self.g(self.repo, 'worktree', 'unlock', str(path))
        with mock.patch.object(delivered, 'require_no_visible_lane_users', side_effect=api.SyncwheelError('busy')):
            self.assert_hold(path, 'visible_process')

    def test_live_foreign_owner_and_unverified_owner_lease_independent_of_expiry_policy(self):
        path = self.worktree()
        self.merge(path)
        self.lane(path, owner=f'fixture@{socket.gethostname()}:{os.getpid()}')
        self.assert_hold(path, 'live_owner')
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['lanes'][0].update(owner='foreign', lease_expires_at='2099-01-01T00:00:00Z')
        api.save_governed_worktree_registry(self.repo, registry)
        self.assert_hold(path, 'unverified_owner')
        registry['lanes'][0]['lease_expires_at'] = '2000-01-01T00:00:00Z'
        api.save_governed_worktree_registry(self.repo, registry)
        self.candidate(path)

    def test_stack_lock_and_active_coordination_lease_holds(self):
        path = self.worktree()
        self.merge(path)
        self.lane(path, target='feature')
        with mock.patch.object(api, 'coordination_profile', return_value=({}, {'locks': {'feature': {}}})):
            self.assert_hold(path, 'stack_locked')
        with mock.patch.object(api, 'local_lease_is_active', return_value=True):
            self.assert_hold(path, 'coordination_lease')

    def test_no_delivery_from_wrong_target_ancestry_or_fresh_base(self):
        path = self.worktree()
        self.merge(path, base='integration')
        self.assertFalse(self.engine.plan(False)['candidates'])
        fresh = self.repo / 'var/syncwheel/fresh'
        self.g(self.repo, 'worktree', 'add', '-qb', 'fresh', str(fresh), 'origin/main')
        self.assertFalse(self.engine.plan(False)['candidates'])
        self.assertTrue(fresh.exists())

    def test_fresh_lane_at_fast_forwarded_base_is_held_even_when_head_matches_a_merged_pr(self):
        path = self.worktree()
        head = self.g(path, 'rev-parse', 'HEAD')
        self.g(self.repo, 'merge', '--ff-only', head)
        self.g(self.repo, 'push', '-q', 'origin', 'main')
        plan = {'operationId': head, 'baseBranch': 'main', 'repository': 'example/project'}
        api.append_ledger_event(self.repo, 'github_pr_merge_prepared', {'plan': plan}, self.manifest_path)
        api.append_ledger_event(self.repo, 'github_pr_merge_receipt', {
            'operationId': head, 'status': 'succeeded', 'pullRequest': {'number': 8},
            'headSha': head, 'mergeCommit': head,
            'mergedAt': datetime.datetime.now(datetime.timezone.utc).isoformat()}, self.manifest_path)
        fresh = self.repo / 'var/syncwheel/fresh-base'
        self.g(self.repo, 'worktree', 'add', '-qb', 'fresh-base', str(fresh), 'origin/main',
               env={'GIT_COMMITTER_DATE': '2090-01-01T00:00:00Z'})
        self.lane(fresh)
        self.assert_hold(fresh, 'head_after_merge')
        self.candidate(path)

    def test_head_moved_after_merge_or_missing_reflog_holds(self):
        path = self.worktree()
        self.merge(path)
        head = self.g(path, 'rev-parse', 'HEAD')
        self.g(path, 'checkout', '-q', '--detach', 'HEAD~1', env={'GIT_COMMITTER_DATE': '2090-01-01T00:00:00Z'})
        self.g(path, 'checkout', '-q', 'feature', env={'GIT_COMMITTER_DATE': '2090-01-01T00:00:00Z'})
        self.assertEqual(self.g(path, 'rev-parse', 'HEAD'), head)
        self.assert_hold(path, 'head_after_merge')
        admin = Path(self.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'logs/HEAD').unlink()
        self.assert_hold(path, 'reflog_unavailable')

    def test_forge_failure_is_unknown_and_no_fetch_never_calls_forge(self):
        path = self.worktree()
        proof = self.merge(path, receipt=False)
        profile = {'github_pr_merge': {'repository': 'example/project'}}
        with mock.patch.object(api, 'github_pr_merge_local_profile', return_value=profile), \
             mock.patch.object(api, 'github_adapter_request', side_effect=api.SyncwheelError('offline')) as adapter:
            plan = self.engine.plan(True)
            self.assertFalse(plan['candidates'])
            self.assertIn('unknown', plan['forge_evidence'])
            adapter.reset_mock()
            self.engine.plan(False)
            adapter.assert_not_called()
        with mock.patch.object(api, 'github_pr_merge_local_profile', return_value=profile), \
             mock.patch.object(api, 'github_adapter_request', return_value={'repository': 'example/project', 'deliveries': [proof]}):
            self.candidate(path, self.engine.plan(True))

    def test_crash_resume_at_each_checkpoint_converges(self):
        for stage in ('after_intent', 'after_lock', 'after_recovery_anchor', 'before_remove',
                      'after_remove', 'after_lane_terminal', 'after_terminal', 'after_registry'):
            with self.subTest(stage=stage):
                path = self.worktree('crash-' + stage)
                self.merge(path)
                self.lane(path)
                def crash(name):
                    if name == 'delivered_' + stage:
                        raise RuntimeError('simulated process death')
                with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=crash):
                    with self.assertRaisesRegex(RuntimeError, 'simulated'):
                        self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
                outcome = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
                self.assertEqual(outcome['failures'], [])
                self.assertFalse(path.exists())
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])
                self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['retired'], [])

    def test_sigkill_resume_at_each_checkpoint_converges(self):
        code = """
import json, os, signal, sys
from pathlib import Path
import syncwheel as api
from syncwheel_delivered import DeliveredWorktrees
root, stage = Path(sys.argv[1]), sys.argv[2]
def crash(name):
    if name == 'delivered_' + stage:
        os.kill(os.getpid(), signal.SIGKILL)
api.governed_worktree_cleanup_checkpoint = crash
path = root / '.syncwheel/manifest.json'
engine = DeliveredWorktrees(api, root, json.loads(path.read_text()), path)
engine.retire_delivered_worktrees(engine.plan(False), fetch=False)
"""
        for stage in ('after_intent', 'after_lock', 'after_recovery_anchor', 'before_remove',
                      'after_remove', 'after_lane_terminal', 'after_terminal', 'after_registry'):
            with self.subTest(stage=stage):
                path = self.worktree('killed-' + stage)
                self.merge(path)
                self.lane(path)
                result = subprocess.run([sys.executable, '-c', code, str(self.repo), stage],
                                        cwd=self.tmp, capture_output=True, text=True,
                                        env={**os.environ, 'PYTHONPATH': str(Path(api.__file__).parent)}, timeout=60)
                self.assertEqual(result.returncode, -9, result.stderr)
                resumed = json.loads(self.cli('gc', '--apply', '--delivered', '--no-fetch', '--json'))
                self.assertEqual(resumed['delivered_worktrees']['failures'], [])
                self.assertFalse(path.exists())
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])

    def test_final_probe_protects_new_bytes(self):
        path = self.worktree()
        self.merge(path)
        def write(stage):
            if stage == 'delivered_before_remove':
                (path / 'private.secret').write_text('keep')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=write):
            result = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertEqual(result['failures'][0]['code'], 'ignored_content')
        self.assertEqual((path / 'private.secret').read_text(), 'keep')

    def test_lane_generation_change_refuses_stale_preview(self):
        path = self.worktree()
        self.merge(path)
        self.lane(path)
        plan = self.engine.plan(False)
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['lanes'][0]['owner'] = 'changed'
        api.save_governed_worktree_registry(self.repo, registry)
        outcome = self.engine.retire_delivered_worktrees(plan, fetch=False)
        self.assertTrue(outcome['failures'])
        self.assertTrue(path.exists())

    def command_gc(self, *flags):
        args = SimpleNamespace(repo=str(self.repo), manifest=None, personal=None,
                               fetch=False, apply='apply' in flags, delivered='delivered' in flags,
                               lanes=None, json=True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = api.command_gc(args)
        self.assertEqual(result, 0, output.getvalue())
        return json.loads(output.getvalue())

    def test_gc_defaults_and_delivered_only_keep_branch_when_expired(self):
        path = self.worktree()
        self.merge(path)
        self.lane(path)
        plan = self.command_gc()
        self.assertEqual(plan['governed_worktree_candidates'], [])
        self.command_gc('apply', 'delivered')
        self.assertFalse(path.exists())
        self.assertEqual(self.g(self.repo, 'rev-parse', 'feature'), plan['delivered_worktrees']['candidates'][0]['head'])

    def test_journal_gc_only_delivered_preserves_manifest_and_content(self):
        path = self.worktree()
        self.merge(path)
        manifest = {'version': 1, 'repository_mode': 'journal', 'syncwheel_tracking': 'git-tracked',
                    'syncwheel_worktree_root': 'var/syncwheel',
                    'journal': {'branch': 'main', 'remote': 'origin', 'include': ['**'], 'exclude': [], 'max_file_bytes': 1000000, 'interval': '30m'}}
        self.manifest_path.write_text(json.dumps(manifest))
        before = self.manifest_path.read_bytes()
        base = (self.repo / 'base').read_bytes()
        self.command_gc('apply')
        self.assertFalse(path.exists())
        self.assertEqual(self.manifest_path.read_bytes(), before)
        self.assertEqual((self.repo / 'base').read_bytes(), base)

    def cli(self, *args):
        result = subprocess.run([sys.executable, str(Path(api.__file__)), *args, '--repo', str(self.repo)],
                                cwd=self.tmp, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result.stdout

    def test_cli_preview_byte_identical_and_text_all_sections(self):
        path = self.worktree()
        self.merge(path)
        before = self.snapshot()
        result = json.loads(self.cli('gc', '--no-fetch', '--json'))
        self.assertEqual(len(result['delivered_worktrees']['candidates']), 1)
        text = self.cli('gc', '--no-fetch')
        for category in ('delivered_worktrees', 'candidates:', 'held:', 'unknown:'):
            self.assertIn(category, text)
        self.assertNotIn('active-active coordination is not enabled', text)
        self.assertEqual(self.snapshot(), before)

    def test_journal_cli_allows_only_delivered_gc_and_leaves_manifest_identical(self):
        path = self.worktree()
        self.merge(path)
        manifest = {'version': 1, 'repository_mode': 'journal', 'syncwheel_tracking': 'git-tracked',
                    'syncwheel_worktree_root': 'var/syncwheel',
                    'journal': {'branch': 'main', 'remote': 'origin', 'include': ['**'],
                                'exclude': [], 'max_file_bytes': 1000000}}
        self.manifest_path.write_text(json.dumps(manifest))
        before = self.manifest_path.read_bytes()
        refs = self.g(self.repo, 'show-ref')
        result = json.loads(self.cli('gc', '--no-fetch', '--apply', '--json'))
        self.assertEqual(result['candidates'], [])
        self.assertEqual(len(result['delivered_worktrees']['retired']), 1)
        self.assertFalse(path.exists())
        self.assertEqual(self.manifest_path.read_bytes(), before)
        self.assertEqual(self.g(self.repo, 'show-ref'), refs)

    def test_named_delivered_lane_preserves_unrelated_expired_lane_bytes(self):
        path = self.worktree()
        self.merge(path)
        self.lane(path)
        other = self.worktree('unrelated')
        foreign = self.lane(other)
        before = {str(p.relative_to(other)): p.read_bytes() for p in other.rglob('*') if p.is_file()}
        tip = self.g(other, 'rev-parse', 'HEAD')
        result = json.loads(self.cli('gc', '--no-fetch', '--apply', '--lane', path.name, '--json'))
        self.assertEqual(result['governed_worktree_reaped'], [])
        registry = api.load_governed_worktree_registry(self.repo)[0]
        self.assertEqual(registry['lanes'], [foreign])
        self.assertEqual({str(p.relative_to(other)): p.read_bytes() for p in other.rglob('*') if p.is_file()}, before)
        self.assertEqual(self.g(other, 'rev-parse', 'HEAD'), tip)

    def test_active_active_delivered_only_does_not_read_coordination_remote(self):
        path = self.worktree()
        self.merge(path)
        self.manifest.update(version=2, coordination={'mode': 'active-active'})
        with mock.patch.object(api, 'read_remote_coordination_state', side_effect=AssertionError('unneeded state read')):
            result = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertEqual(len(result['retired']), 1)
        self.assertFalse(path.exists())

    def test_wrong_merge_ancestry_is_unknown(self):
        path = self.worktree()
        self.merge(path)
        self.g(self.repo, 'update-ref', 'refs/remotes/origin/main', self.base)
        self.assertFalse(self.engine.plan(False)['candidates'])
        self.assertTrue(path.exists())

    def test_forge_identity_comes_from_the_delivery_remote(self):
        path = self.worktree()
        proof = self.merge(path)
        self.g(self.repo, 'remote', 'set-url', 'origin', 'https://github.com/destination/project.git')
        self.assertEqual(self.engine.repository_for_remote('origin', 'wrong/project'), 'destination/project')
        self.assertFalse(self.engine.plan(False)['candidates'])
        proof['repository'] = 'destination/project'
        @contextlib.contextmanager
        def targets(*args):
            yield {('origin', 'main'): (self.repo, 'refs/remotes/origin/main')}
        with mock.patch.object(delivered, 'observed_targets', targets), \
             mock.patch.object(api, 'github_adapter_request', return_value={
                 'repository': 'destination/project', 'deliveries': [proof]}) as adapter:
            self.candidate(path, self.engine.plan(True))
        for call in adapter.call_args_list:
            self.assertEqual(call.args[1]['repository'], 'destination/project')
            self.assertLessEqual(len(call.args[1]['heads']), 8)

    def test_apply_revalidates_only_the_selected_path(self):
        path = self.worktree()
        self.merge(path)
        other = self.worktree('untouched')
        before = self.snapshot()
        plan = self.engine.plan(False)
        calls = []
        original = self.engine.local_probe
        def observe(record, *args):
            calls.append(record['path'])
            return original(record, *args)
        with mock.patch.object(self.engine, 'local_probe', side_effect=observe):
            self.engine.retire_delivered_worktrees(plan, fetch=False)
        self.assertNotIn(str(other), calls)
        self.assertTrue(other.exists())
        self.assertEqual((other / 'feature').read_bytes(), before[str((other / 'feature').relative_to(self.repo))])

    def test_registration_mismatch_old_root_is_held(self):
        path = self.worktree()
        self.merge(path)
        self.lane(path, branch='wrong')
        self.assert_hold(path, 'registration_mismatch')

    def test_detached_crash_recovery_and_moved_anchor_refuses(self):
        path = self.worktree(detached=True)
        self.merge(path)
        def crash(stage):
            if stage == 'delivered_after_recovery_anchor':
                raise RuntimeError('death')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=crash):
            with self.assertRaises(RuntimeError):
                self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        pending = self.engine.plan(False)['pending'][0]
        self.g(self.repo, 'update-ref', pending['recovery_ref'], self.base)
        with self.assertRaisesRegex(api.SyncwheelError, 'recovery_ref_moved'):
            self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertTrue(path.exists())
        self.g(self.repo, 'update-ref', pending['recovery_ref'], pending['head'])
        self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['failures'], [])
        self.assertFalse(path.exists())

    def submodule(self, path):
        source = self.tmp / 'module-source'
        remote = self.tmp / 'module.git'
        self.g(self.tmp, 'init', '-qb', 'main', str(source))
        self.g(source, 'config', 'user.name', 'Fixture')
        self.g(source, 'config', 'user.email', 'fixture@example.invalid')
        (source / 'module').write_text('module')
        self.g(source, 'add', '.')
        self.g(source, 'commit', '-qm', 'module')
        self.g(self.tmp, 'clone', '--bare', '-q', str(source), str(remote))
        self.g(path, '-c', 'protocol.file.allow=always', 'submodule', 'add', '-q', str(remote), 'module')
        self.g(path, 'commit', '-qam', 'submodule', env={'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'})
        return path / 'module'

    def test_submodule_clean_published_can_retire(self):
        path = self.worktree()
        self.submodule(path)
        self.merge(path)
        self.candidate(path)
        outcome = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertEqual(outcome['failures'], [])
        self.assertFalse(path.exists())

    def test_submodule_unpublished_commit_stash_and_ignored_hold(self):
        path = self.worktree()
        child = self.submodule(path)
        self.merge(path)
        self.g(child, 'config', 'user.name', 'Fixture')
        self.g(child, 'config', 'user.email', 'fixture@example.invalid')
        (child / 'module').write_text('unpublished')
        self.g(child, 'commit', '-qam', 'unpublished')
        self.assert_hold(path, 'submodule_recovery_required')
        self.g(child, 'reset', '--hard', 'HEAD~1')
        (child / 'module').write_text('stash')
        self.g(child, 'stash', 'push', '-qm', 'private stash')
        self.assert_hold(path, 'submodule_recovery_required')
        self.g(child, 'stash', 'drop')
        self.g(child, 'config', 'core.excludesFile', str(self.tmp / 'module-excludes'))
        (self.tmp / 'module-excludes').write_text('private.secret\n')
        (child / 'private.secret').write_text('keep')
        self.assert_hold(path, 'submodule_recovery_required')


class DeliveredAdapterTest(unittest.TestCase):
    def test_bounded_request_exact_heads_and_complete_connections(self):
        sha = 'a' * 40
        request = {'repository': 'example/project', 'heads': [sha]}
        pr = {'state': 'MERGED', 'headRefOid': sha, 'baseRefName': 'main', 'number': 1,
              'mergedAt': '2026-01-01T00:00:00Z', 'mergeCommit': {'oid': 'b' * 40},
              'baseRepository': {'nameWithOwner': 'example/project'}}
        graph = {'data': {'repository': {'nameWithOwner': 'example/project', 'h0': {
            'oid': sha, 'associatedPullRequests': {'pageInfo': {'hasNextPage': False}, 'nodes': [pr]}}}}}
        with mock.patch.object(github, 'run_json', return_value={'value': graph}) as run:
            self.assertEqual(github.delivered_heads(request, None)['deliveries'][0]['head'], sha)
            self.assertEqual(run.call_count, 1)
        with self.assertRaises(github.AdapterError):
            github.delivered_heads({**request, 'heads': [sha] * 9}, None)
        graph['data']['repository']['h0']['associatedPullRequests']['pageInfo']['hasNextPage'] = True
        with mock.patch.object(github, 'run_json', return_value={'value': graph}):
            with self.assertRaises(github.AdapterError):
                github.delivered_heads(request, None)


class OrdinaryMutationIsolationTest(unittest.TestCase):
    def test_stack_set_keeps_foreign_expired_registry_ref_and_worktree_byte_identical(self):
        import test_syncwheel as fixtures
        fixture = fixtures.SyncwheelFixtureTest()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        module, lanes, tips = fixture.open_expired_foreign_lanes(count=1)
        registry_path = module.governed_worktree_registry_path(fixture.repo)
        registry_before = registry_path.read_bytes()
        lane = Path(lanes[0]['path'])
        bytes_before = {str(p.relative_to(lane)): p.read_bytes() for p in lane.rglob('*') if p.is_file()}
        fixture.run_cli('stack', 'set', 'feature-a', fixture.git('rev-parse', 'HEAD'))
        self.assertEqual(registry_path.read_bytes(), registry_before)
        self.assertEqual(module.ref_tip(fixture.repo, lanes[0]['branch']), tips[lanes[0]['id']])
        self.assertEqual({str(p.relative_to(lane)): p.read_bytes() for p in lane.rglob('*') if p.is_file()}, bytes_before)
