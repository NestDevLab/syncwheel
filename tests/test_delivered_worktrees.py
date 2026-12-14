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
                                                'SYNCWHEEL_UPDATE_SETTINGS_PATH': str(self.tmp / 'settings.json'), 'SYNCWHEEL_UPDATE_MODE': 'off', 'SYNCWHEEL_LANE_OWNER': 'fixture'})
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

    def command_gc(self, *flags):
        args = SimpleNamespace(repo=str(self.repo), manifest=None, personal=None,
                               fetch=False, apply='apply' in flags, delivered='delivered' in flags,
                               lanes=None, json=True)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = api.command_gc(args)
        self.assertEqual(result, 0, output.getvalue())
        return json.loads(output.getvalue())

    def cli(self, *args):
        bootstrap = "import sys,runpy; from pathlib import Path; script=sys.argv.pop(1); sys.path.insert(0,str(Path(script).parent)); import syncwheel_delivered as d; d.require_no_visible_lane_users=lambda path: {'code':None,'unreadable_others':set()}; d.inspect_retirement_users=lambda paths: {str(path): {'code':None,'unreadable_others':set()} for path in paths}; sys.argv[0]=script; runpy.run_path(script,run_name='__main__')"
        result = subprocess.run([sys.executable, '-c', bootstrap, str(Path(api.__file__)), *args, '--repo', str(self.repo)],
                                cwd=self.tmp, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        return result.stdout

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

    def aside(self, path=None, grace=None, selected=()):
        plan = self.engine.plan(False, grace_days=grace, selected_lanes=selected)
        result = self.engine.retire_delivered_worktrees(plan, lanes=selected, fetch=False, delete_retired=True)
        self.assertEqual(result['failures'], [], result)
        return result['newly_set_aside'][0]

    def test_phase_one_preserves_complete_folder_and_administration(self):
        path = self.worktree(); self.merge(path); lane = self.lane(path)
        (path / 'private.secret').write_text('private result')
        admin = Path(self.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'SAVED_HEAD').write_text(self.g(path, 'rev-parse', 'HEAD') + '\n')
        before_refs = self.g(self.repo, 'show-ref')
        operation = self.aside(grace=0)
        self.assertFalse(path.exists())
        self.assertEqual((Path(operation['destination']) / 'private.secret').read_text(), 'private result')
        self.assertTrue(admin.exists()); self.assertTrue((admin / 'SAVED_HEAD').exists())
        self.assertIn('syncwheel-retired:', self.g(self.repo, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.g(self.repo, 'show-ref'), before_refs)
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])
        self.assertEqual(self.g(self.repo, 'status', '--porcelain'), '')

    def test_clean_worktree_requires_a_later_explicit_run_to_delete(self):
        path = self.worktree(); self.merge(path)
        operation = self.aside(grace=0)
        self.assertTrue(Path(operation['destination']).exists())
        result = self.engine.retire_delivered_worktrees(self.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'], [], result)
        self.assertEqual(len(result['deleted']), 1)
        self.assertFalse(Path(operation['destination']).exists())
        self.assertEqual(self.g(self.repo, 'rev-parse', 'feature'), operation['head'])

    def test_private_files_hold_only_phase_two_and_remain_restorable(self):
        path = self.worktree(); self.merge(path)
        (path / 'private.secret').write_text('keep')
        operation = self.aside(grace=0)
        result = self.engine.retire_delivered_worktrees(self.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'][0]['code'], 'ignored_content')
        self.assertIn('restore-retired', result['failures'][0]['remedy'])
        self.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'private.secret').read_text(), 'keep')

    def test_restore_keeps_files_index_history_and_stash(self):
        path = self.worktree(); self.merge(path); self.lane(path)
        admin = Path(self.g(path, 'rev-parse', '--absolute-git-dir'))
        (path / 'feature').write_text('stashed work')
        self.g(path, 'stash', 'push', '-qm', 'retained stash')
        stash = self.g(path, 'rev-parse', 'refs/stash')
        self.g(path, 'update-ref', 'refs/worktree/keep', 'HEAD')
        (admin / 'SAVED_HEAD').write_text('opaque administration data')
        index, log = (admin / 'index').read_bytes(), (admin / 'logs/HEAD').read_bytes()
        (path / 'private.secret').write_text('complete data')
        operation = self.aside()
        before = self.snapshot()
        preview = self.engine.restore_retired(operation['operation'])
        self.assertFalse(preview['applied']); self.assertEqual(before, self.snapshot())
        restored = self.engine.restore_retired(operation['operation'], apply=True)
        self.assertTrue(restored['reattached']); self.assertEqual((admin / 'index').read_bytes(), index)
        self.assertEqual((admin / 'logs/HEAD').read_bytes(), log)
        self.assertEqual((path / 'private.secret').read_text(), 'complete data')
        self.assertEqual(self.g(path, 'branch', '--show-current'), 'feature')
        self.assertEqual(self.g(path, 'rev-parse', 'refs/stash'), stash)
        self.assertEqual((admin / 'SAVED_HEAD').read_text(), 'opaque administration data')
        self.assertEqual(self.g(path, 'rev-parse', 'refs/worktree/keep'), restored['head'])

    def test_branch_can_be_reused_and_restore_stays_detached(self):
        path = self.worktree(); self.merge(path); operation = self.aside()
        other = self.repo / 'var/syncwheel/other'
        self.g(self.repo, 'worktree', 'add', '-q', str(other), 'feature')
        (other / 'next').write_text('next'); self.g(other, 'add', 'next'); self.g(other, 'commit', '-qm', 'next')
        result = self.engine.restore_retired(operation['operation'], apply=True)
        self.assertFalse(result['reattached']); self.assertEqual(self.g(path, 'rev-parse', 'HEAD'), operation['head'])
        self.assertEqual(self.g(path, 'branch', '--show-current'), '')

    def test_plain_gc_never_deletes_an_existing_aside(self):
        path = self.worktree(); self.merge(path); operation = self.aside(grace=0)
        self.engine.retire_delivered_worktrees(self.engine.plan(False, grace_days=0), delete_retired=False)
        self.assertTrue(Path(operation['destination']).exists())

    def test_grace_period_preference_override_and_clock_rollback(self):
        path = self.worktree(); self.merge(path); operation = self.aside()
        started = datetime.datetime.fromisoformat(operation['set_aside_at'])
        with mock.patch.object(self.engine, 'now', return_value=started + datetime.timedelta(days=6)):
            self.assertFalse(self.engine.plan(False)['set_aside'][0]['eligible'])
        with mock.patch.object(api, 'retirement_grace_days', return_value=14), mock.patch.object(self.engine, 'now', return_value=started + datetime.timedelta(days=8)):
            self.assertFalse(self.engine.plan(False)['set_aside'][0]['eligible'])
        with mock.patch.object(self.engine, 'now', return_value=started - datetime.timedelta(seconds=1)):
            self.assertFalse(self.engine.plan(False, grace_days=0)['set_aside'][0]['eligible'])
        with mock.patch.object(self.engine, 'now', return_value=started + datetime.timedelta(days=7)):
            self.assertTrue(self.engine.plan(False)['set_aside'][0]['eligible'])

    def test_missing_lane_closes_only_its_record(self):
        path, lane, _ = self.missing_lane()
        result = self.engine.retire_delivered_worktrees(self.engine.plan(False))
        self.assertEqual(result['failures'], [], result)
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['lanes'], [])
        self.assertTrue(self.g(self.repo, 'rev-parse', lane['branch']))

    def test_registered_desk_is_closed_when_aside(self):
        path = self.worktree(); self.merge(path); self.register_desk(path)
        operation = self.aside()
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [])
        self.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual(len(api.load_governed_worktree_registry(self.repo)[0]['desks']), 1)

    def test_missing_registered_desk_closes_just_its_record(self):
        path = self.worktree(); self.merge(path); self.register_desk(path)
        before = self.g(self.repo, 'show-ref')
        self.g(self.repo, 'worktree', 'remove', str(path))
        result = self.engine.retire_delivered_worktrees(self.engine.plan(False))
        self.assertEqual(result['failures'], [], result)
        self.assertEqual(api.load_governed_worktree_registry(self.repo)[0]['desks'], [])
        self.assertEqual(self.g(self.repo, 'show-ref'), before)

    def test_operation_and_initialized_submodule_hold_phase_one(self):
        path = self.worktree(); module = self.submodule(path); self.merge(path)
        self.assert_hold(path, 'submodule_initialized')
        self.g(path, 'submodule', 'deinit', '-f', 'module')
        admin = Path(self.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'NOTES_MERGE_WORKTREE').mkdir()
        self.assert_hold(path, 'operation_in_progress')
        self.assertTrue(module.exists())

    def test_delivery_owner_locks_and_dirty_status_are_phase_one_gates(self):
        path = self.worktree(); self.merge(path)
        self.g(self.repo, 'worktree', 'lock', '--reason', 'foreign', str(path))
        self.assert_hold(path, 'worktree_locked')
        self.g(self.repo, 'worktree', 'unlock', str(path))
        (path / 'feature').write_text('changed')
        self.assert_hold(path, 'dirty')

    def test_grace_preference_and_restore_cli_are_preview_first(self):
        path = self.worktree(); self.merge(path); operation = self.aside()
        preview = json.loads(self.cli('worktree', 'restore-retired', operation['operation'], '--json'))
        self.assertFalse(preview['applied'])
        self.assertTrue(Path(operation['destination']).exists())
        self.assertEqual(json.loads(self.cli('worktree', 'list', '--json'))['retired'][0]['operation'], operation['operation'])
        result = json.loads(self.cli('worktree', 'restore-retired', operation['operation'], '--apply', '--json'))
        self.assertTrue(result['applied']); self.assertTrue(path.exists())
