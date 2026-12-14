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
        process_view = mock.patch.object(delivered, 'require_no_visible_lane_users',
                                         return_value={'code': None, 'unreadable_others': set()})
        process_view.start()
        self.addCleanup(process_view.stop)
        batch_view = mock.patch.object(delivered, 'inspect_retirement_users', side_effect=lambda paths: {
            str(path): {'code': None, 'unreadable_others': set()} for path in paths})
        batch_view.start()
        self.addCleanup(batch_view.stop)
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
        evidence = {'repository': 'example/project', 'head': head, 'headBranch': self.g(path, 'branch', '--show-current') or path.name, 'base': base, 'number': 7,
                    'mergeCommit': merge, 'mergedAt': datetime.datetime.now(datetime.timezone.utc).isoformat()}
        if receipt:
            api.append_ledger_event(self.repo, 'github_pr_merge_prepared', {'plan': {
                'operationId': head, 'branch': evidence['headBranch'], 'baseBranch': base, 'repository': 'example/project'}}, self.manifest_path)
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
        self.assertEqual(self.engine.local_probe(self.engine.records()[0], None)['code'], 'primary_checkout')
        path = self.worktree()
        self.merge(path)
        previous = Path.cwd()
        try:
            os.chdir(path)
            self.assert_hold(path, 'current_directory')
        finally:
            os.chdir(previous)
        outside = self.worktree('outside', path=self.tmp / 'outside')
        self.merge(outside)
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
        with mock.patch.object(delivered, 'inspect_retirement_users', side_effect=lambda paths: {
                str(path): {'code': 'visible_process', 'remedy': 'busy'} for path in paths}):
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
import syncwheel_delivered as retirement
retirement.require_no_visible_lane_users = lambda path: {'code': None, 'unreadable_others': set()}
retirement.inspect_retirement_users = lambda paths: {str(path): {'code': None, 'unreadable_others': set()} for path in paths}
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
        bootstrap = "import sys,runpy; from pathlib import Path; script=sys.argv.pop(1); sys.path.insert(0,str(Path(script).parent)); import syncwheel_delivered as d; d.require_no_visible_lane_users=lambda path: {'code':None,'unreadable_others':set()}; d.inspect_retirement_users=lambda paths: {str(path): {'code':None,'unreadable_others':set()} for path in paths}; sys.argv[0]=script; runpy.run_path(script,run_name='__main__')"
        result = subprocess.run([sys.executable, '-c', bootstrap, str(Path(api.__file__)), *args, '--repo', str(self.repo)],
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
        moved = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
        self.assertEqual(moved['failures'][0]['code'], 'recovery_ref_moved')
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
        self.assertTrue(outcome['retired'][0]['removal']['force'])
        self.assertEqual(outcome['retired'][0]['removal']['reasons'], ['submodules'])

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
        (child / 'private.secret').unlink()
        self.g(child, 'tag', '-a', 'private-note', '-m', 'unpublished annotation')
        self.assert_hold(path, 'submodule_recovery_required')


    def register_desk(self, path):
        stack = {'id': path.name, 'branch': self.g(path, 'branch', '--show-current')}
        api._desk_lifecycle(self.repo).register_created(self.manifest_path, stack, path)
        return api.load_governed_worktree_registry(self.repo)[0]['desks'][-1]

    def missing_lane(self, name='missing'):
        path = self.worktree(name)
        proof = self.merge(path)
        lane = self.lane(path)
        self.g(self.repo, 'worktree', 'remove', str(path))
        return path, lane, proof

    def test_unknown_evidence_never_runs_local_probes(self):
        path = self.worktree()
        with mock.patch.object(self.engine, 'local_probe', side_effect=AssertionError('unexpected probe')), \
             mock.patch.object(delivered, 'content_hold', side_effect=AssertionError('unexpected content scan')), \
             mock.patch.object(delivered, 'require_no_visible_lane_users', side_effect=AssertionError('unexpected process scan')), \
             mock.patch.object(delivered, 'inspect_retirement_users', side_effect=AssertionError('unexpected batch process scan')):
            plan = self.engine.plan(False)
        self.assertIn(str(path), [item['path'] for item in plan['unknown']])
        self.assertEqual(plan['held'], [])

    def test_missing_lane_keeps_branch_closes_record_and_repeats_as_noop(self):
        path, lane, proof = self.missing_lane()
        refs = self.g(self.repo, 'show-ref')
        before = self.snapshot()
        plan = self.engine.plan(False)
        self.assertEqual(self.snapshot(), before)
        self.assertTrue(self.candidate(path, plan)['folder_absent'])
        result = self.engine.retire_delivered_worktrees(plan, fetch=False)
        self.assertEqual(result['failures'], [])
        self.assertEqual(self.g(self.repo, 'show-ref'), refs)
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])
        self.assertTrue(result['retired'][0]['folder_already_absent'])
        self.assertTrue(result['retired'][0]['branch_kept'])
        before = self.snapshot()
        self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['retired'], [])
        self.assertEqual(self.snapshot(), before)

    def test_missing_lane_plain_gc_uses_delivered_path_instead_of_expired_branch_deletion(self):
        path, lane, proof = self.missing_lane()
        refs = self.g(self.repo, 'show-ref')
        result = self.command_gc('apply')
        self.assertEqual(result['governed_worktree_reaped'], [])
        self.assertEqual(result['governed_worktree_candidates'], [])
        self.assertEqual(result['delivered_worktrees']['retired'][0]['reason'], 'delivered')
        self.assertTrue(result['delivered_worktrees']['retired'][0]['folder_already_absent'])
        self.assertEqual(self.g(self.repo, 'rev-parse', lane['branch']), proof['head'])
        self.assertEqual(self.g(self.repo, 'show-ref'), refs)
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])

    def test_missing_lane_created_after_merge_live_owner_and_parent_unavailable_hold(self):
        path, lane, proof = self.missing_lane()
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['lanes'][0]['created_at'] = '2090-01-01T00:00:00Z'
        api.save_governed_worktree_registry(self.repo, registry)
        plan = self.engine.plan(False)
        self.assertIn('created_after_merge', [i['code'] for i in plan['held'] if i['path'] == str(path)])

    def test_missing_lane_owner_and_storage_are_protected(self):
        path, lane, proof = self.missing_lane()
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['lanes'][0]['owner'] = f'other@{socket.gethostname()}:{os.getpid()}'
        api.save_governed_worktree_registry(self.repo, registry)
        plan = self.engine.plan(False)
        self.assertIn('live_owner', [i['code'] for i in plan['held'] if i['path'] == str(path)])
        registry['lanes'][0]['owner'] = 'fixture'
        api.save_governed_worktree_registry(self.repo, registry)
        path.parent.rename(self.tmp / 'unmounted')
        plan = self.engine.plan(False)
        self.assertIn('parent_unavailable', [i['code'] for i in plan['held'] if i['path'] == str(path)])

    def test_missing_lane_registration_moved_or_prunable_is_held(self):
        import shutil
        path = self.worktree()
        self.merge(path)
        self.lane(path)
        moved = path.parent / 'moved'
        self.g(self.repo, 'worktree', 'move', str(path), str(moved))
        plan = self.engine.plan(False)
        self.assertFalse(plan['candidates'])
        self.assertIn('registration_present', [i['code'] for i in plan['held'] if i['path'] == str(path)])
        shutil.rmtree(moved)
        plan = self.engine.plan(False)
        self.assertFalse(plan['candidates'])
        self.assertIn('registration_present', [i['code'] for i in plan['held'] if i['path'] == str(path)])

    def test_missing_lane_reappearance_stops_before_writes(self):
        path, lane, proof = self.missing_lane()
        plan = self.engine.plan(False)
        path.mkdir()
        (path / 'precious').write_text('keep')
        before = self.snapshot()
        result = self.engine.retire_delivered_worktrees(plan, fetch=False)
        self.assertEqual(result['failures'][0]['code'], 'folder_reappeared')
        self.assertEqual(self.snapshot(), before)

    def test_missing_lane_branch_missing_or_changed_is_unknown(self):
        path, lane, proof = self.missing_lane()
        self.g(self.repo, 'update-ref', 'refs/heads/' + lane['branch'], self.base)
        self.assertFalse(self.engine.plan(False)['candidates'])
        self.g(self.repo, 'update-ref', '-d', 'refs/heads/' + lane['branch'])
        self.assertFalse(self.engine.plan(False)['candidates'])
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [lane])

    def test_missing_lane_modes_targets_and_expiry_off(self):
        path, lane, proof = self.missing_lane()
        profile = self.repo / '.syncwheel/profile.local.json'
        profile.write_text(json.dumps({'worktree_policy': {'expiry': 'off'}}))
        for mode in ('delivery', 'journal'):
            for stacks in ([], [{'id': 'selected', 'branch': 'published', 'target_branch': 'main', 'target_remote': 'origin'}]):
                self.manifest.update(repository_mode=mode, stacks=stacks,
                                     journal={'branch': 'main', 'remote': 'origin'})
                registry, _ = api.load_governed_worktree_registry(self.repo)
                registry['lanes'][0]['target'] = 'selected'
                api.save_governed_worktree_registry(self.repo, registry)
                self.candidate(path)
        self.manifest.update(version=2, coordination={'mode': 'active-active'})
        self.candidate(path)
        diagnostics = api.governed_worktree_diagnostics(self.repo, self.manifest, self.manifest_path)
        self.assertIn('gc --delivered', diagnostics['lanes'][0]['delivery_hint']['remedy'])
        self.assertNotIn('stack add', diagnostics['lanes'][0]['delivery_hint']['remedy'])

    def test_missing_lane_crash_resume_at_each_checkpoint(self):
        for stage in ('after_intent', 'before_remove', 'after_remove', 'after_lane_terminal', 'after_terminal', 'after_registry'):
            with self.subTest(stage=stage):
                path, lane, proof = self.missing_lane('missing-' + stage)
                def crash(name):
                    if name == 'delivered_' + stage:
                        raise RuntimeError('death')
                with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=crash):
                    with self.assertRaises(RuntimeError):
                        self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
                self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['failures'], [])
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])

    def test_missing_lane_apply_matrix_preserves_refs_and_only_closes_its_record(self):
        original = json.loads(json.dumps(self.manifest))
        for mode in ('delivery', 'active-active', 'journal'):
            for expiry in ('enforced', 'off'):
                for target in ('declared', 'closed', 'none'):
                    with self.subTest(mode=mode, expiry=expiry, target=target):
                        name = '-'.join(('missing', mode, expiry, target))
                        path, lane, proof = self.missing_lane(name)
                        self.manifest.clear()
                        self.manifest.update(json.loads(json.dumps(original)))
                        if mode == 'active-active':
                            self.manifest.update(version=2, coordination=api.active_coordination_config(
                                self.manifest_path, 'origin'))
                        elif mode == 'journal':
                            self.manifest.update(repository_mode='journal', journal={'branch': 'main', 'remote': 'origin'})
                        if target == 'declared':
                            self.manifest['stacks'] = [{'id': 'selected', 'branch': lane['branch'],
                                                       'target_branch': 'main', 'target_remote': 'origin'}]
                        registry, _ = api.load_governed_worktree_registry(self.repo)
                        if target == 'none':
                            registry['lanes'][0].pop('target', None)
                        else:
                            registry['lanes'][0]['target'] = 'selected' if target == 'declared' else target
                        api.save_governed_worktree_registry(self.repo, registry)
                        (self.repo / '.syncwheel/profile.local.json').write_text(json.dumps({
                            'worktree_policy': {'expiry': expiry}}))
                        before_refs = self.g(self.repo, 'show-ref')
                        before_remote = self.g(self.remote, 'show-ref')
                        before_manifest = self.manifest_path.read_bytes()
                        before_preview = self.snapshot()
                        plan = self.engine.plan(False)
                        self.assertEqual(self.snapshot(), before_preview)
                        self.assertTrue(self.candidate(path, plan)['folder_absent'])
                        with mock.patch.object(self.engine, 'remove_folder', side_effect=AssertionError('folder action')):
                            result = self.engine.retire_delivered_worktrees(plan, fetch=False)
                        self.assertEqual(result['failures'], [])
                        self.assertEqual(len(result['retired']), 1)
                        terminal = result['retired'][0]
                        self.assertEqual(terminal['reason'], 'delivered')
                        self.assertTrue(terminal['folder_already_absent'])
                        self.assertTrue(terminal['branch_kept'])
                        self.assertEqual(terminal['head'], proof['head'])
                        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])
                        self.assertEqual(self.g(self.repo, 'show-ref'), before_refs)
                        self.assertEqual(self.g(self.remote, 'show-ref'), before_remote)
                        self.assertEqual(self.manifest_path.read_bytes(), before_manifest)
                        before_retry = self.snapshot()
                        self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['retired'], [])
                        self.assertEqual(self.snapshot(), before_retry)

    def test_registered_desks_present_and_absent_keep_branches_and_foreign_desk(self):
        foreign = self.worktree('foreign-desk')
        foreign_record = self.register_desk(foreign)
        foreign_admin = Path(foreign_record['admin'])
        def foreign_bytes():
            return {str(p): p.read_bytes() for root in (foreign, foreign_admin)
                    for p in root.rglob('*') if p.is_file()}
        protected = foreign_bytes()
        for absent in (False, True):
            with self.subTest(absent=absent):
                path = self.worktree('desk-' + str(absent))
                proof = self.merge(path)
                desk = self.register_desk(path)
                earlier_events = api.load_ledger_events(self.repo, self.manifest_path)
                if absent:
                    self.g(self.repo, 'worktree', 'remove', str(path))
                refs = self.g(self.repo, 'show-ref')
                remote = self.g(self.remote, 'show-ref')
                before = self.snapshot()
                plan = self.engine.plan(False)
                self.candidate(path, plan)
                self.assertEqual(self.snapshot(), before)
                result = self.engine.retire_delivered_worktrees(plan, fetch=False)
                self.assertEqual(result['failures'], [])
                self.assertFalse(path.exists())
                self.assertEqual(self.g(self.repo, 'show-ref'), refs)
                self.assertEqual(self.g(self.remote, 'show-ref'), remote)
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [foreign_record])
                terminal = result['retired'][0]
                self.assertEqual(terminal['desk'], desk)
                self.assertEqual(terminal['reason'], 'delivered')
                self.assertTrue(terminal['branch_kept'])
                self.assertEqual(terminal['folder_already_absent'], absent)
                self.assertEqual(api.load_ledger_events(self.repo, self.manifest_path)[:len(earlier_events)], earlier_events)
                before_retry = self.snapshot()
                self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['retired'], [])
                self.assertEqual(self.snapshot(), before_retry)
                self.assertTrue(foreign.exists())
                self.assertEqual(foreign_bytes(), protected)

    def test_registered_desk_retirement_preserves_completed_release_receipt_and_recovery_refs(self):
        historical = self.worktree('historical-desk')
        record = self.register_desk(historical)
        lifecycle = api._desk_lifecycle(self.repo)
        stack = {'id': record['stack'], 'branch': record['branch']}
        args = SimpleNamespace(apply=False, reason='fixture preservation', legacy_worktree=None)
        plan = lifecycle.release(args, self.manifest, self.manifest_path, stack, lambda: None)
        args.apply, args.plan_digest, args.confirm_writers_stopped = True, plan['planDigest'], True
        released = lifecycle.release(args, self.manifest, self.manifest_path, stack, lambda: None)
        self.assertEqual(released['status'], 'released')
        receipt = lifecycle.intent_directory() / (plan['planDigest'] + '.json')
        original_receipt = receipt.read_bytes()
        for absent in (False, True):
            with self.subTest(absent=absent):
                path = self.worktree('next-desk-' + str(absent))
                self.merge(path)
                self.register_desk(path)
                if absent:
                    self.g(self.repo, 'worktree', 'remove', str(path))
                refs = self.g(self.repo, 'show-ref')
                result = self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
                self.assertEqual(result['failures'], [])
                self.assertEqual(len(result['retired']), 1)
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [])
                self.assertEqual(receipt.read_bytes(), original_receipt)
                self.assertEqual(self.g(self.repo, 'show-ref'), refs)
                for ref in plan['recoveryRefs'].values():
                    self.g(self.repo, 'rev-parse', '--verify', ref)

    def test_absent_desk_without_delivery_or_available_parent_keeps_its_record(self):
        path = self.worktree('undelivered-desk')
        desk = self.register_desk(path)
        self.g(self.repo, 'worktree', 'remove', str(path))
        before = self.snapshot()
        plan = self.engine.plan(False)
        held = next(i for i in plan['held'] if i['path'] == str(path))
        self.assertEqual(held['code'], 'delivery_unknown')
        self.assertTrue(held['remedy'])
        self.assertEqual(self.engine.retire_delivered_worktrees(plan, fetch=False)['retired'], [])
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [desk])
        second = self.worktree('unmounted-desk', path=path.parent / 'volume' / 'desk')
        self.merge(second)
        second_record = self.register_desk(second)
        self.g(self.repo, 'worktree', 'remove', str(second))
        second.parent.rename(self.tmp / 'unavailable-volume')
        before = self.snapshot()
        plan = self.engine.plan(False)
        held = next(i for i in plan['held'] if i['path'] == str(second))
        self.assertEqual(held['code'], 'parent_unavailable')
        self.assertTrue(held['remedy'])
        self.assertEqual(self.engine.retire_delivered_worktrees(plan, fetch=False)['retired'], [])
        self.assertEqual(self.snapshot(), before)
        self.assertIn(second_record, api.load_governed_worktree_registry(self.repo)[0]['desks'])

    def test_absent_desk_moved_locked_and_prunable_registrations_are_held(self):
        import shutil
        path = self.worktree('registered-desk')
        self.merge(path)
        desk = self.register_desk(path)
        moved = path.parent / 'moved-desk'
        self.g(self.repo, 'worktree', 'move', str(path), str(moved))
        for state in ('moved', 'locked', 'prunable'):
            with self.subTest(state=state):
                if state == 'locked':
                    self.g(self.repo, 'worktree', 'lock', '--reason', 'foreign', str(moved))
                    shutil.rmtree(moved)
                elif state == 'prunable':
                    self.g(self.repo, 'worktree', 'unlock', str(moved))
                before = self.snapshot()
                plan = self.engine.plan(False)
                held = next(i for i in plan['held'] if i['path'] == str(path))
                self.assertEqual(held['code'], 'registration_present')
                self.assertEqual(self.engine.retire_delivered_worktrees(plan, fetch=False)['retired'], [])
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [desk])

    def test_registered_desk_partial_match_and_pending_release_hold(self):
        path = self.worktree()
        proof = self.merge(path)
        desk = self.register_desk(path)
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['desks'][0]['identity'] = [0, 0]
        api.save_governed_worktree_registry(self.repo, registry)
        self.assert_hold(path, 'desk_registration_mismatch')
        registry['desks'][0] = desk
        api.save_governed_worktree_registry(self.repo, registry)
        plan = {'stack': desk['stack'], 'manifest': desk['manifest'], 'sourceRef': 'refs/heads/' + desk['branch']}
        digest = api.canonical_json_digest(plan)
        kinds = ('tip', 'index', 'staged', 'working', 'receipt')
        plan.update(planDigest=digest, recoveryRefs={k: f"refs/syncwheel/desk-recovery/{desk['stack']}/{digest}/{k}" for k in kinds})
        directory = api._desk_lifecycle(self.repo).intent_directory()
        directory.mkdir()
        (directory / (digest + '.json')).write_text(json.dumps({'plan': plan, 'objects': {k: proof['head'] for k in kinds}}))
        self.assert_hold(path, 'desk_release_pending')
        self.g(self.repo, 'worktree', 'remove', str(path))
        observed = self.engine.plan(False)
        self.assertIn('desk_release_pending', [i['code'] for i in observed['held'] if i['path'] == str(path)])

    def test_absent_desk_not_delivered_branch_moved_admin_parent_and_lane_overlap_hold(self):
        path = self.worktree()
        proof = self.merge(path)
        desk = self.register_desk(path)
        self.g(self.repo, 'worktree', 'remove', str(path))
        self.g(self.repo, 'update-ref', 'refs/heads/' + desk['branch'], self.base)
        plan = self.engine.plan(False)
        self.assertIn('delivery_unknown', [i['code'] for i in plan['held'] if i['path'] == str(path)])
        self.g(self.repo, 'update-ref', 'refs/heads/' + desk['branch'], proof['head'])
        Path(desk['admin']).mkdir(parents=True)
        plan = self.engine.plan(False)
        self.assertIn('registration_present', [i['code'] for i in plan['held'] if i['path'] == str(path)])
        Path(desk['admin']).rmdir()
        registry, _ = api.load_governed_worktree_registry(self.repo)
        registry['lanes'].append({'id': 'overlap', 'owner': 'fixture', 'path': str(path), 'branch': desk['branch'],
                                  'state': 'active', 'full': False, 'base': self.base,
                                  'created_at': '2020-01-01T00:00:00Z', 'lease_expires_at': '2020-01-02T00:00:00Z'})
        api.save_governed_worktree_registry(self.repo, registry)
        plan = self.engine.plan(False)
        self.assertIn('desk_registration_mismatch', [i['code'] for i in plan['held'] if i['path'] == str(path)])

    def test_desk_crash_resume_present_and_missing(self):
        for absent in (False, True):
            for stage in ('after_intent', 'before_remove', 'after_remove', 'after_terminal', 'after_registry'):
                with self.subTest(absent=absent, stage=stage):
                    path = self.worktree('desk-' + str(absent) + '-' + stage)
                    self.merge(path)
                    self.register_desk(path)
                    if absent:
                        self.g(self.repo, 'worktree', 'remove', str(path))
                    def crash(name):
                        if name == 'delivered_' + stage:
                            raise RuntimeError('death')
                    with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=crash):
                        with self.assertRaises(RuntimeError):
                            self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)
                    self.assertEqual(self.engine.retire_delivered_worktrees(self.engine.plan(False), fetch=False)['failures'], [])
                    self.assertEqual(api.load_governed_worktree_registry(self.repo)[0].get('desks'), [])

    def test_forge_and_target_fetches_are_batched_once_before_apply_lock(self):
        proofs = []
        for index in range(3):
            path = self.worktree('batch-' + str(index))
            proofs.append(self.merge(path, receipt=False))
        profile = {'github_pr_merge': {'repository': 'example/project'}}
        real_git = delivered.git
        with mock.patch.object(api, 'github_pr_merge_local_profile', return_value=profile), \
             mock.patch.object(api, 'github_adapter_request', return_value={'repository': 'example/project', 'deliveries': proofs}) as forge, \
             mock.patch.object(delivered, 'git', wraps=real_git) as calls:
            plan = self.engine.plan(True)
            result = self.engine.retire_delivered_worktrees(plan, fetch=True)
        self.assertEqual(len(result['retired']), 3)
        self.assertEqual(result['failures'], [])
        self.assertEqual(forge.call_count, 1)
        self.assertEqual(sum(call.args[1] == 'fetch' for call in calls.call_args_list if len(call.args) > 1), 1)

    def test_status_with_receipts_and_many_plain_worktrees_has_bounded_git_calls(self):
        path, lane, proof = self.missing_lane()
        args = api.build_parser().parse_args(['status', '--json', '--repo', str(self.repo)])
        def observe():
            with mock.patch.object(api, 'run', wraps=api.run) as calls, \
                 mock.patch.object(delivered.DeliveredWorktrees, 'plan', side_effect=AssertionError('status must not plan gc')), \
                 contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                api.command_status(args)
            return sum(call.args and call.args[0][0] == 'git' for call in calls.call_args_list)
        before = observe()
        for index in range(12):
            self.worktree('status-' + str(index))
        after = observe()
        self.assertLessEqual(after, before + 2)

    def test_hidden_submodule_git_data_and_worktree_refs_hold(self):
        path = self.worktree()
        child = self.submodule(path)
        self.merge(path)
        module_admin = Path(self.g(child, 'rev-parse', '--absolute-git-dir'))
        self.g(path, 'submodule', 'deinit', '-f', 'module')
        self.assert_hold(path, 'submodule_recovery_required')
        (module_admin / 'HEAD').rename(module_admin / 'HEAD.saved')
        self.assert_hold(path, 'submodule_recovery_required')
        other = self.worktree('own-ref')
        proof = self.merge(other)
        self.g(other, 'update-ref', 'refs/worktree/private', proof['head'])
        self.assert_hold(other, 'worktree_refs')
        self.g(other, 'update-ref', '-d', 'refs/worktree/private')
        self.g(other, 'update-ref', 'refs/bisect/private', proof['head'])
        self.assert_hold(other, 'worktree_refs')

    def test_plain_gc_main_keeps_pending_adoption_and_manifest_recovery_checks(self):
        for name in ('stack_adoption_preflight', 'recover_control_manifest_before_command'):
            with self.subTest(check=name), \
                 mock.patch.object(api, name, side_effect=api.SyncwheelError('pending sentinel')) as check, \
                 mock.patch.object(sys, 'argv', ['syncwheel', 'gc', '--apply', '--no-fetch', '--repo', str(self.repo)]), \
                 contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(api.main(), 2)
                self.assertTrue(check.called)

    def test_unavailable_ledger_only_omits_advisory_hints(self):
        path = self.worktree()
        self.lane(path)
        with mock.patch.object(api, 'load_ledger_events', side_effect=api.SyncwheelError('incomplete tail')):
            diagnostics = api.governed_worktree_diagnostics(self.repo, self.manifest, self.manifest_path)
        self.assertEqual(diagnostics['lanes'][0]['id'], path.name)

    def test_journal_gc_ledger_is_excluded_without_configured_excludes(self):
        manifest = {'version': 1, 'repository_mode': 'journal', 'syncwheel_tracking': 'git-tracked',
                    'syncwheel_worktree_root': 'var/syncwheel',
                    'journal': {'branch': 'main', 'remote': 'origin', 'include': ['**'],
                                'exclude': [], 'max_file_bytes': 1000000}}
        self.manifest_path.write_text(json.dumps(manifest))
        for absent in (False, True):
            with self.subTest(absent=absent):
                path = self.worktree('journal-desk-' + str(absent))
                self.merge(path)
                self.register_desk(path)
                if absent:
                    self.g(self.repo, 'worktree', 'remove', str(path))
                result = json.loads(self.cli('gc', '--apply', '--no-fetch', '--json'))
                self.assertEqual(result['delivered_worktrees']['failures'], [])
                self.assertEqual(len(result['delivered_worktrees']['retired']), 1)
                self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [])
        ignore = self.repo / '.gitignore'
        ignore.write_text(ignore.read_text().replace('.syncwheel/ledger/\n', ''))
        admission = api.journal_admission(self.repo, manifest['journal'])
        self.assertFalse(any(i['path'].startswith('.syncwheel/ledger/') for i in admission[0]))
        self.assertTrue(any(i['path'].startswith('.syncwheel/ledger/') for i in admission[1]))


class DeliveredAdapterTest(unittest.TestCase):
    def test_bounded_request_exact_heads_and_complete_connections(self):
        sha = 'a' * 40
        request = {'repository': 'example/project', 'heads': [sha]}
        pr = {'state': 'MERGED', 'headRefOid': sha, 'headRefName': 'feature', 'baseRefName': 'main', 'number': 1,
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
