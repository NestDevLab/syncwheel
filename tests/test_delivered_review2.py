"""Regression scenarios for independent retirement review findings."""

import contextlib
import io
import os
import subprocess
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

import test_delivered_worktrees as fixtures
import syncwheel as api
import syncwheel_delivered as retirement

OLD = {'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'}


class DeferredLifecycleReviewTest(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.DeliveredTest(); self.case.setUp(); self.addCleanup(self.case.doCleanups)

    def test_phase_one_does_not_run_strict_content_proofs(self):
        import syncwheel_delivered_checks as checks
        import syncwheel_retired_inventory as inventory
        c = self.case; path = c.worktree(); c.merge(path)
        (path / 'private.secret').write_text('kept')
        with mock.patch.object(checks, 'administration_hold', side_effect=AssertionError('phase two only')), \
             mock.patch.object(inventory, 'ignored_inventory', side_effect=AssertionError('phase two only')):
            operation = c.aside()
        self.assertTrue(Path(operation['destination']).exists())

    def test_changed_aside_holds_and_restore_preserves_new_work(self):
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        (Path(operation['destination']) / 'late.secret').write_text('late output')
        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertTrue(result['failures']); self.assertIn('restore-retired', result['failures'][0]['remedy'])
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'late.secret').read_text(), 'late output')

    def test_recreated_original_is_preserved(self):
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside()
        path.mkdir(); (path / 'autosave').write_text('new original')
        with self.assertRaises(api.SyncwheelError): c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'autosave').read_text(), 'new original')
        self.assertTrue(Path(operation['destination']).exists())

    def test_lossy_filter_and_hidden_edits_are_kept_in_phase_one(self):
        c = self.case; path = c.worktree()
        c.g(path, 'config', 'filter.strip.clean', "sed '/^OUTPUT/d'")
        (path / '.gitattributes').write_text('*.nb filter=strip\n'); (path / 'result.nb').write_text('cell\nOUTPUT expensive\n')
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'notebook', env=OLD); c.merge(path)
        operation = c.aside(grace=0)
        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'][0]['code'], 'filtered_working_bytes')
        self.assertEqual((Path(operation['destination']) / 'result.nb').read_text(), 'cell\nOUTPUT expensive\n')

    def test_hidden_index_edits_are_kept_then_hold_deletion(self):
        c = self.case; path = c.worktree(); c.merge(path)
        c.g(path, 'update-index', '--skip-worktree', 'feature')
        (path / 'feature').write_text('hidden work')
        operation = c.aside(grace=0)
        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'][0]['code'], 'hidden_working_edits')
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'feature').read_text(), 'hidden work')

    def test_missing_folder_with_administration_names_repair(self):
        import shutil
        c = self.case; path = c.worktree(); c.merge(path); c.lane(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        shutil.rmtree(path)
        plan = c.engine.plan(False)
        refusal = next(item for item in plan['held'] if item['path'] == str(path))
        self.assertEqual(refusal['code'], 'registration_present')
        self.assertIn('worktree repair', refusal['remedy']); self.assertTrue(admin.exists())

    def test_partial_deletion_without_git_pointer_only_goes_forward(self):
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_during_delete':
                partial = Path(operation['destination']).with_name('proven-deleting')
                (partial / '.git').unlink(); (partial / 'feature').unlink()
                raise RuntimeError('interrupted removal')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        before = c.g(c.repo, 'status', '--porcelain'); real = retirement.git
        def no_git_inside_partial(root, *args, **kwargs):
            self.assertNotEqual(Path(root).name, 'proven-deleting')
            return real(root, *args, **kwargs)
        with mock.patch.object(retirement, 'git', side_effect=no_git_inside_partial):
            result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(len(result['deleted']), 1); self.assertFalse(path.exists())
        self.assertEqual(c.g(c.repo, 'status', '--porcelain'), before)

    def test_pre_deletion_interruptions_are_restorable(self):
        # Written for later full validation; no interruption series is run during the host limit.
        for stage in ('after_intent', 'before_move', 'after_rename', 'after_repair', 'after_detach', 'after_set_aside', 'after_registry'):
            with self.subTest(stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path)
                    def stop(name):
                        if name == 'delivered_' + stage: raise RuntimeError('interrupted')
                    with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
                        with self.assertRaises(RuntimeError): c.aside()
                    operation = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                    c.engine.restore_retired(operation['operation'], apply=True)
                    self.assertTrue(path.exists()); self.assertEqual((path / 'feature').read_text(), 'feature\n')
                finally: c.doCleanups()

    def test_phase_two_interruptions_resume_forward(self):
        for stage in ('after_delete_started', 'during_delete', 'after_folder_deleted', 'after_admin_deleted'):
            with self.subTest(stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path); c.aside(grace=0)
                    def stop(name):
                        if name == 'delivered_' + stage: raise RuntimeError('interrupted')
                    with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
                        with self.assertRaises(RuntimeError): c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                    result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                    self.assertEqual(result['failures'], [], result); self.assertEqual(len(result['deleted']), 1)
                finally: c.doCleanups()


    def test_real_sigkill_process_groups_and_large_partial_removal(self):
        """Deferred heavy validation: real group death, including inside rmtree."""
        import signal
        import sys
        import time
        stages = [('aside', stage) for stage in ('after_intent', 'before_move', 'after_rename', 'after_repair',
                  'after_detach', 'after_snapshot', 'after_set_aside', 'after_registry')]
        stages += [('restore', stage) for stage in ('before_restore_move', 'after_restore_move', 'before_restore_unlock', 'after_restore_unlock')]
        stages += [('check', stage) for stage in ('before_delete_rename', 'after_delete_rename', 'after_final_stat')]
        stages += [('delete', stage) for stage in ('after_delete_started', 'during_delete',
                   'inside_rmtree', 'after_folder_deleted', 'after_admin_rename', 'during_admin_delete', 'inside_admin_rmtree', 'after_admin_deleted')]
        for action, stage in stages:
            with self.subTest(action=action, stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path)
                    if stage == 'inside_rmtree':
                        package = path / 'node_modules/example'; package.mkdir(parents=True)
                        (package / 'package.json').write_text('{}')
                        for index in range(3000): (package / ('file-' + str(index))).write_text('generated')
                    if action != 'aside': operation = c.aside(grace=0)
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
if {stage!r} in {{'inside_rmtree', 'inside_admin_rmtree'}}:
    real_unlink = os.unlink
    removed = 0
    def unlink(*args, **kwargs):
        global removed
        result = real_unlink(*args, **kwargs)
        removed += 1
        if {stage!r} == 'inside_rmtree' and removed == 500: checkpoint('delivered_inside_rmtree')
        if {stage!r} == 'inside_admin_rmtree' and kwargs.get('dir_fd') is not None and '.admin' in os.readlink('/proc/self/fd/' + str(kwargs.get('dir_fd'))):
            checkpoint('delivered_inside_admin_rmtree')
        return result
    os.unlink = unlink
if {action!r} == 'restore':
    identifier = next(iter(engine.pending(api.load_ledger_events(root, manifest_path))))
    engine.restore_retired(identifier, apply=True)
else:
    engine.retire_delivered_worktrees(engine.plan(False, grace_days=0), delete_retired=True)
'''
                    with subprocess.Popen([sys.executable, '-c', source], env={**os.environ,
                            'PYTHONPATH': str(Path(api.__file__).parent)}, cwd=c.tmp,
                            start_new_session=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as child:
                        deadline = time.monotonic() + 90
                        while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
                            time.sleep(.02)
                        if not marker.exists():
                            os.killpg(child.pid, signal.SIGINT)
                            out, err = child.communicate(timeout=10)
                            self.fail(f'checkpoint {stage} not reached: {out!r} {err!r}')
                        os.killpg(child.pid, signal.SIGKILL)
                        child.communicate(timeout=10)
                        self.assertEqual(child.returncode, -signal.SIGKILL)
                    # Native prune must retain the locked administration even halfway through rename.
                    c.g(c.repo, 'worktree', 'prune', '--expire', 'now')
                    c.g(c.repo, 'gc')
                    c.cli('status', '--json')
                    c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=False)
                    active = c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path))
                    if action == 'delete':
                        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                        if result['failures']:
                            from syncwheel_retired_snapshot import snapshot_path
                            current = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                            private = snapshot_path(current).with_suffix('.admin')
                            self.assertTrue(private.exists())
                            self.assertIn('ownership is unproven', result['failures'][0]['remedy'])
                            retained = private.with_suffix('.unverified-admin'); private.rename(retained)
                            result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                            self.assertTrue(retained.exists())
                        self.assertEqual(result['failures'], [], result)
                        self.assertFalse(path.exists())
                    else:
                        if active: c.engine.restore_retired(next(iter(active)), apply=True)
                        self.assertEqual((path / 'feature').read_text(), 'feature\n')
                    self.assertEqual(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)), {})
                finally: c.doCleanups()

    def test_ordinary_javascript_and_python_caches_pass_both_phases(self):
        import py_compile
        c = self.case; path = c.worktree()
        (path / 'app.py').write_text('pass\n')
        c.g(path, 'add', 'app.py'); c.g(path, 'commit', '-qm', 'python source', env=OLD); c.merge(path)
        package = path / 'node_modules/example'; package.mkdir(parents=True)
        (package / 'package.json').write_text('{}')
        (package / 'nested/node_modules/fixture').mkdir(parents=True)
        (package / 'nested/node_modules/fixture/data.txt').write_text('shipped fixture')
        (path / 'node_modules/.yarn-state.yml').write_text('state')
        py_compile.compile(str(path / 'app.py'), cfile=str(path / 'app.pyc'), doraise=True)
        c.aside(grace=0)
        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'], [], result)
        self.assertEqual(len(result['deleted']), 1)

    def test_private_package_names_are_restorable_and_never_deleted(self):
        c = self.case; path = c.worktree(); c.merge(path)
        package = path / 'node_modules/example'; package.mkdir(parents=True)
        (package / 'package.json').write_text('{}')
        for name in ('credentials.local', 'secrets.backup', '.npmrc', '.envrc', 'id_rsa.backup'):
            (package / name).write_text('private')
        operation = c.aside(grace=0)
        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'][0]['code'], 'ignored_content')
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((package / 'credentials.local').read_text(), 'private')


class RetirementSnapshotReviewTest(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.DeliveredTest(); self.case.setUp(); self.addCleanup(self.case.doCleanups)

    def test_large_retirement_restore_and_delete_keep_all_ledger_events_small(self):
        from syncwheel_retired_snapshot import snapshot_path
        c = self.case; path = c.worktree(); c.merge(path)
        package = path / 'node_modules/example'; package.mkdir(parents=True)
        (package / 'package.json').write_text('{}')
        for number in range(3000): (package / ('generated-' + str(number))).write_text('small')
        first = c.aside(grace=0); file = snapshot_path(first)
        self.assertEqual(file.stat().st_mode & 0o777, 0o600)
        self.assertFalse(file.is_relative_to(Path(first['destination'])))
        self.assertFalse(file.is_relative_to(Path(first['admin'])))
        c.engine.restore_retired(first['operation'], apply=True)
        self.assertFalse(file.exists())
        second = c.aside(grace=0, selected=[first['operation']])
        result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'], [], result); self.assertEqual(len(result['deleted']), 1)
        self.assertFalse(snapshot_path(second).exists())
        events = api.load_ledger_events(c.repo, c.manifest_path)
        self.assertLess(sum(len(json.dumps(event).encode()) for event in events), 64 * 1024)
        for event in events:
            if event['type'] in {retirement.TERMINAL, retirement.RESTORING, retirement.RESTORED,
                                  retirement.CHECKING, retirement.DELETING, retirement.DELETED}:
                self.assertTrue({'saved_lane', 'saved_desk', 'ignored_inventory', 'folder_fingerprint',
                                 'admin_fingerprint'}.isdisjoint(event['payload']))

    def test_missing_corrupt_or_unreadable_snapshot_holds_but_restore_does_not_need_it(self):
        from syncwheel_retired_snapshot import snapshot_path
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        file = snapshot_path(operation); original = file.read_bytes()
        for mutation in ('missing', 'corrupt', 'unreadable'):
            file.write_bytes(original); file.chmod(0o600)
            if mutation == 'missing': file.unlink()
            elif mutation == 'corrupt': file.write_bytes(original + b' ')
            else: file.chmod(0o000)
            with self.subTest(mutation=mutation):
                result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                self.assertTrue(result['failures']); self.assertIn('fingerprint', result['failures'][0]['remedy'])
                self.assertTrue(Path(operation['destination']).exists())
            if file.exists(): file.chmod(0o600)
        file.unlink()
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertTrue(path.exists())

    def test_cleanup_after_terminal_interruption_is_retried_for_the_same_operation(self):
        from syncwheel_retired_snapshot import snapshot_path
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        def stop(stage):
            if stage == 'delivered_after_restored': raise RuntimeError('interrupted after durable restore')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): c.engine.restore_retired(operation['operation'], apply=True)
        self.assertTrue(snapshot_path(operation).exists())
        result = c.engine.restore_retired(operation['operation'], apply=True)
        self.assertTrue(result['already_restored']); self.assertFalse(snapshot_path(operation).exists())
        operation = c.aside(grace=0, selected=[operation['operation']])
        def stop_deleted(stage):
            if stage == 'delivered_after_deleted': raise RuntimeError('interrupted after durable deletion')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop_deleted):
            with self.assertRaises(RuntimeError):
                c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertTrue(snapshot_path(operation).exists())
        c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertFalse(snapshot_path(operation).exists())

    def test_expired_saved_lane_restores_without_implicit_reaping(self):
        c = self.case; path = c.worktree(); c.merge(path); lane = c.lane(path)
        operation = c.aside()
        restored = json.loads(c.cli('worktree', 'restore-retired', operation['operation'], '--apply', '--json'))
        self.assertTrue(restored['reattached']); self.assertTrue(path.exists())
        saved = api.load_governed_worktree_registry(c.repo)[0]['lanes'][0]
        self.assertGreater(saved['lease_expires_at'], lane['lease_expires_at'])
        self.assertEqual({key: value for key, value in saved.items() if key != 'lease_expires_at'},
                         {key: value for key, value in lane.items() if key != 'lease_expires_at'})
        status = api.governed_worktree_lane_status(c.repo, c.manifest, saved)
        self.assertIsNone(status['code'])
        self.assertTrue(path.exists())


class PackagePrivateNamesReviewTest(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.DeliveredTest(); self.case.setUp(); self.addCleanup(self.case.doCleanups)
        self.path = self.case.worktree()
        self.root = self.path / 'node_modules'; self.package = self.root / 'example'
        self.package.mkdir(parents=True); (self.package / 'package.json').write_text('{}')
        self.credential = self.package / 'lib/credentials/fixture.key'
        self.credential.parent.mkdir(parents=True); self.credential.write_text('shipped fixture')
        self.metadata = self.root / '.package-lock.json'; self.metadata.write_text('{}')
        os.utime(self.credential, ns=(1_000_000_000, 1_000_000_000))
        os.utime(self.credential.parent, ns=(1_000_000_000, 1_000_000_000))
        os.utime(self.metadata, ns=(2_000_000_000, 2_000_000_000))

    def test_shipped_credentials_and_fixture_keys_older_than_metadata_are_allowed(self):
        from syncwheel_retired_inventory import ignored_inventory
        self.assertIsNone(ignored_inventory(self.path, retirement.git)[1])
        for name in ('.env.example', '.npmrc', '.envrc', 'id_custom.backup', 'data.sqlite', 'data.dump'):
            with self.subTest(always_private=name):
                file = self.package / name; file.write_text('never disposable')
                os.utime(file, ns=(1_000_000_000, 1_000_000_000))
                failure = ignored_inventory(self.path, retirement.git)[1]
                self.assertIn(name, failure['remedy'])
                file.unlink()

    def test_newer_or_unqualified_package_credentials_hold_and_name_the_file(self):
        from syncwheel_retired_inventory import ignored_inventory
        self.credential.write_text('new work')
        failure = ignored_inventory(self.path, retirement.git)[1]
        self.assertIn('lib/credentials/fixture.key', failure['remedy'])
        os.utime(self.credential, ns=(1_000_000_000, 1_000_000_000)); self.metadata.unlink()
        self.assertIn('lib/credentials/fixture.key', ignored_inventory(self.path, retirement.git)[1]['remedy'])


class FinalRenameReviewTest(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.DeliveredTest(); self.case.setUp(); self.addCleanup(self.case.doCleanups)

    def test_write_after_final_rename_holds_before_deletion_and_can_restore(self):
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
        saved = Path(operation['destination']).with_name('proven-deleting')
        def write_late(stage):
            if stage == 'delivered_after_delete_rename': (saved / 'feature').write_text('late work')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=write_late):
            result = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
        self.assertEqual(result['failures'][0]['code'], 'retired_content_changed')
        self.assertIn('feature', result['failures'][0]['remedy'])
        events = api.load_ledger_events(c.repo, c.manifest_path)
        self.assertFalse(any(event['type'] == retirement.DELETING for event in events))
        self.assertEqual(c.engine.pending(events)[operation['operation']]['state'], 'checking_delete')
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'feature').read_text(), 'late work')

    def test_interrupted_final_stat_stage_remains_restorable(self):
        for stage in ('before_delete_rename', 'after_delete_rename', 'after_final_stat'):
            with self.subTest(stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path); operation = c.aside(grace=0)
                    def stop(name):
                        if name == 'delivered_' + stage: raise RuntimeError('interrupted before deletion')
                    with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
                        with self.assertRaises(RuntimeError):
                            c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                    resumed = c.engine.retire_delivered_worktrees(c.engine.plan(False, grace_days=0), delete_retired=True)
                    self.assertTrue(resumed['failures']); self.assertEqual(resumed['deleted'], [])
                    path.mkdir()
                    with self.assertRaises(api.SyncwheelError): c.engine.restore_retired(operation['operation'])
                    path.rmdir()
                    c.engine.restore_retired(operation['operation'], apply=True)
                    self.assertEqual((path / 'feature').read_text(), 'feature\n')
                finally: c.doCleanups()


class ForgeBatchReviewTest(unittest.TestCase):
    def graph(self):
        sha = 'a' * 40
        pr = {'state': 'MERGED', 'headRefOid': sha, 'headRefName': 'feature', 'baseRefName': 'main', 'number': 7,
              'mergedAt': '2026-01-01T00:00:00Z', 'mergeCommit': {'oid': 'c' * 40},
              'baseRepository': {'nameWithOwner': 'example/project'}}
        return {'repository': 'example/project', 'heads': [sha, 'b' * 40]}, {
            'data': {'repository': {'nameWithOwner': 'example/project', 'h0': {'oid': sha,
                'associatedPullRequests': {'pageInfo': {'hasNextPage': False}, 'nodes': [pr]}}, 'h1': None}}}

    def test_null_head_is_isolated_and_malformed_or_partial_answers_are_unknown(self):
        import copy
        import syncwheel_github as adapter
        request, graph = self.graph()
        with mock.patch.object(adapter, 'run_json', return_value={'value': graph}):
            result = adapter.delivered_heads(request, None)
        self.assertEqual(len(result['deliveries']), 1)
        variants = []
        errors = copy.deepcopy(graph); errors['errors'] = [{'message': 'denied'}]; variants.append(errors)
        malformed = copy.deepcopy(graph); malformed['data']['repository']['h1'] = []; variants.append(malformed)
        partial = copy.deepcopy(graph); partial['data']['repository']['h0']['associatedPullRequests']['pageInfo']['hasNextPage'] = True; variants.append(partial)
        for variant in variants:
            with mock.patch.object(adapter, 'run_json', return_value={'value': variant}), self.assertRaises(adapter.AdapterError):
                adapter.delivered_heads(request, None)

    def test_state_head_and_base_repository_filters(self):
        import copy
        import syncwheel_github as adapter
        request, graph = self.graph()
        for key, value in (('state', 'OPEN'), ('headRefOid', 'd' * 40),
                           ('baseRepository', {'nameWithOwner': 'other/project'})):
            changed = copy.deepcopy(graph)
            changed['data']['repository']['h0']['associatedPullRequests']['nodes'][0][key] = value
            with mock.patch.object(adapter, 'run_json', return_value={'value': changed}):
                self.assertEqual(adapter.delivered_heads(request, None)['deliveries'], [])

    def test_primary_head_is_never_sent_to_the_forge(self):
        c = fixtures.DeliveredTest(); c.setUp(); self.addCleanup(c.doCleanups)
        path = c.worktree(); proof = c.merge(path)
        primary = c.g(c.repo, 'rev-parse', 'HEAD')
        with mock.patch.object(api, 'github_pr_merge_local_profile', return_value={'github_pr_merge': {'repository': 'example/project'}}), \
             mock.patch.object(api, 'github_adapter_request', return_value={'repository': 'example/project', 'deliveries': [proof]}) as adapter:
            c.engine.plan(True)
        self.assertTrue(adapter.called)
        self.assertNotIn(primary, {head for call in adapter.call_args_list for head in call.args[1]['heads']})

class ProcessVisibilityReviewTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory(prefix='syncwheel-process-view-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.worktree = self.root / 'worktree'; self.worktree.mkdir()
        self.proc = self.root / 'proc'; self.proc.mkdir()
        self.process = self.proc / '123'; self.process.mkdir()
        (self.process / 'stat').write_text('123 (fixture) S 0')
        (self.process / 'cwd').symlink_to(self.root)
        (self.process / 'root').symlink_to('/')
        (self.process / 'fd').mkdir()

    def inspect(self):
        import syncwheel_retire_copy as processes
        return processes.inspect_lane_users(self.worktree, self.proc)

    def test_review3_real_proc_unused_folder_and_real_child_cwd_or_descriptor(self):
        import subprocess
        import sys
        import syncwheel_retire_copy as processes
        # This test deliberately uses the real /proc, without the shared substitute.
        self.assertIsNone(processes.inspect_lane_users(self.worktree)['code'])
        file = self.worktree / 'open-file'
        file.write_text('fixture')
        for kind in ('cwd', 'descriptor'):
            with self.subTest(kind=kind):
                code = 'import sys; '
                if kind == 'descriptor':
                    code += 'f=open(sys.argv[1]); '
                code += 'print("ready",flush=True); sys.stdin.read()'
                child = subprocess.Popen([sys.executable, '-c', code, str(file)],
                                         cwd=self.worktree if kind == 'cwd' else self.root,
                                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                try:
                    self.assertEqual(child.stdout.readline().strip(), 'ready')
                    result = processes.inspect_lane_users(self.worktree)
                    self.assertEqual(result['code'], 'visible_process')
                    self.assertIn(str(child.pid), result['remedy'])
                finally:
                    child.communicate(timeout=10)
        self.assertIsNone(processes.inspect_lane_users(self.worktree)['code'])

    def test_cwd_root_and_open_descriptors_are_checked(self):
        for name in ('cwd', 'root', 'fd/1'):
            link = self.process / name
            previous = link.readlink() if link.exists() else None
            if previous is not None: link.unlink()
            link.symlink_to(self.worktree / 'file' if name == 'fd/1' else self.worktree)
            self.assertEqual(self.inspect()['code'], 'visible_process')
            link.unlink()
            if previous is not None: link.symlink_to(previous)

    def test_review4_batch_matches_component_boundaries_and_multiple_roots(self):
        import syncwheel_retire_copy as processes
        other = self.root / 'other'
        other.mkdir()
        (self.process / 'cwd').unlink()
        (self.process / 'cwd').symlink_to(str(self.worktree) + '-neighbor')
        (self.process / 'fd/1').symlink_to(other / 'open-file')
        result = processes.inspect_lane_users_many([self.worktree, other], self.proc)
        self.assertIsNone(result[str(self.worktree)]['code'])
        self.assertEqual(result[str(other)]['code'], 'visible_process')
        (self.process / 'cwd').unlink()
        (self.process / 'cwd').symlink_to(self.worktree / 'nested')
        result = processes.inspect_lane_users_many([self.worktree, other], self.proc)
        self.assertTrue(all(item['code'] == 'visible_process' for item in result.values()))

    def test_denied_cwd_does_not_hide_a_positive_root_match(self):
        import syncwheel_retire_copy as processes
        (self.process / 'root').unlink()
        (self.process / 'root').symlink_to(self.worktree)
        real = processes.os.readlink
        def deny(path, *args, **kwargs):
            if str(path) == str(self.process / 'cwd'):
                raise PermissionError('fixture')
            return real(path, *args, **kwargs)
        with mock.patch.object(processes.os, 'readlink', side_effect=deny):
            self.assertEqual(self.inspect()['code'], 'visible_process')
            self.assertEqual(self.inspect()['unreadable'], {123})

    def test_permission_denied_any_user_is_counted_and_missing_proc_holds(self):
        import os
        import syncwheel_retire_copy as processes
        original = processes.os.readlink
        def deny(path, *args, **kwargs):
            if str(path) == str(self.process / 'cwd'):
                raise PermissionError('fixture')
            return original(path, *args, **kwargs)
        with mock.patch.object(processes.os, 'readlink', side_effect=deny):
            self.assertIsNone(self.inspect()['code'])
            self.assertEqual(self.inspect()['unreadable'], {123})
            with mock.patch.object(processes.os, 'geteuid', return_value=os.geteuid() + 1):
                result = self.inspect()
                self.assertIsNone(result['code'])
                self.assertEqual(result['unreadable_others'], {123})
            self.assertIsNone(self.inspect()['code'])
        self.assertEqual(processes.inspect_lane_users(self.worktree, self.root / 'absent')['code'], 'in_use_unknown')

    def test_disappearing_process_links_and_descriptors_are_skipped(self):
        import syncwheel_retire_copy as processes
        (self.process / 'fd/0').symlink_to('/dev/null')
        real = processes.os.readlink
        for suffix in ('/cwd', '/root', '/fd/0'):
            def deny(path, *args, **kwargs):
                if str(path) == str(self.process / suffix.lstrip('/')):
                    raise FileNotFoundError('descriptor vanished while owner is alive')
                return real(path, *args, **kwargs)
            with mock.patch.object(processes.os, 'readlink', side_effect=deny):
                self.assertIsNone(self.inspect()['code'])
                self.assertEqual(self.inspect()['unreadable'], set())
        real_scandir = processes.os.scandir
        def deny_descriptors(path, *args, **kwargs):
            if str(path) == str(self.process / 'fd'):
                raise PermissionError('unreadable descriptors')
            return real_scandir(path, *args, **kwargs)
        with mock.patch.object(processes.os, 'scandir', side_effect=deny_descriptors):
            self.assertEqual(list(self.proc.iterdir()), [self.process])
            self.assertIsNone(self.inspect()['code'])
            self.assertEqual(self.inspect()['unreadable'], {123})

    def test_review5_vanished_cwd_still_checks_positive_root_and_descriptor(self):
        import syncwheel_retire_copy as processes
        real = processes.os.readlink
        def vanished(path, *args, **kwargs):
            if str(path) == str(self.process / 'cwd'):
                raise FileNotFoundError('cwd disappeared during inspection')
            return real(path, *args, **kwargs)
        for name in ('root', 'fd/1'):
            with self.subTest(name=name):
                link = self.process / name
                previous = link.readlink() if link.exists() else None
                if previous is not None: link.unlink()
                link.symlink_to(self.worktree)
                with mock.patch.object(processes.os, 'readlink', side_effect=vanished):
                    result = self.inspect()
                self.assertEqual(result['code'], 'visible_process')
                self.assertEqual(result['unreadable'], set())
                link.unlink()
                if previous is not None: link.symlink_to(previous)

    def test_review5_existing_empty_process_root_is_unknown(self):
        import shutil
        shutil.rmtree(self.process)
        self.assertTrue(self.proc.is_dir())
        self.assertEqual(list(self.proc.iterdir()), [])
        self.assertEqual(self.inspect()['code'], 'in_use_unknown')

    def test_foreign_visibility_limit_is_reported_once_per_run(self):
        c = fixtures.DeliveredTest(); c.setUp(); self.addCleanup(c.doCleanups)
        for name in ('one', 'two'):
            path = c.worktree(name); c.merge(path)
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False, apply=False,
                               delivered=True, lanes=None, json=False)
        output = io.StringIO()
        with mock.patch.object(retirement, 'inspect_retirement_users', side_effect=lambda paths: {
                str(path): {'code': None, 'unreadable_others': {999}} for path in paths}), \
             contextlib.redirect_stdout(output):
            api.command_gc(args)
        self.assertEqual(output.getvalue().count('visibility limited:'), 1)

    def test_review6_memory_mappings_match_without_a_live_descriptor(self):
        import syncwheel_retire_copy as processes
        mapping = self.worktree / 'mapped file'
        (self.process / 'maps').write_text('1000-2000 rw-s 00000000 00:01 123 ' + str(mapping).replace(' ', '\\040') + '\n')
        self.assertEqual(self.inspect()['code'], 'visible_process')
        (self.process / 'maps').write_text('1000-2000 rw-s 00000000 00:01 123 ' + str(self.worktree) + '-neighbor/file\n')
        self.assertIsNone(self.inspect()['code'])

    def test_review6_process_scan_overhead_including_mappings(self):
        import time
        import syncwheel_retire_copy as processes
        timings = []
        for _ in range(3):
            started = time.monotonic()
            result = processes.inspect_lane_users(self.worktree)
            timings.append(time.monotonic() - started)
            self.assertIsNone(result['code'])
        print('\nMAPPED_PROCESS_SCAN_SECONDS ' + json.dumps(timings), flush=True)

    def test_review6_real_handles_cwd_and_mapping_follow_atomic_rename(self):
        import sys
        import syncwheel_retire_copy as processes
        file = self.worktree / 'mapped file'; file.write_bytes(b'fixture')
        for kind in ('cwd', 'descriptor', 'mapping'):
            code = 'import sys,os,mmap; '
            if kind == 'descriptor': code += 'f=open(sys.argv[1]); '
            if kind == 'mapping':
                code += 'f=open(sys.argv[1],"r+b"); m=mmap.mmap(f.fileno(),0); f.close(); exec("for n in os.listdir(\'/proc/self/fd\'):\\n if int(n)>2:\\n  try: os.close(int(n))\\n  except OSError: pass"); '
            code += 'print("ready",flush=True); sys.stdin.read()'
            child = subprocess.Popen([sys.executable, '-c', code, str(file)],
                                     cwd=self.worktree if kind == 'cwd' else self.root,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            destination = self.root / 'moved'
            try:
                self.assertEqual(child.stdout.readline().strip(), 'ready')
                os.rename(self.worktree, destination)
                result = processes.inspect_lane_users(destination)
                self.assertEqual(result['code'], 'visible_process')
                self.assertIn(str(child.pid), result['remedy'])
                if kind == 'mapping': self.assertIn('unmap', result['remedy'])
            finally:
                child.communicate(timeout=10)
                if destination.exists(): os.rename(destination, self.worktree)

class DeferredDeletionChecksTest(unittest.TestCase):
    """Small proof tests; no lifecycle or heavy validation is started here."""

    def setUp(self):
        self.case = fixtures.DeliveredTest()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def test_unknown_administration_entries_are_named(self):
        from syncwheel_delivered_checks import administration_hold
        c = self.case; path = c.worktree(); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        head = c.g(path, 'rev-parse', 'HEAD')
        draft = c.g(path, 'commit-tree', head + '^{tree}', '-p', head, '-m', 'private saved draft')
        for name in ('SAVED_HEAD', 'lint-staged_unstaged.patch', 'NOTES_MERGE_WORKTREE'):
            entry = admin / name
            entry.write_text(draft + '\n' if name == 'SAVED_HEAD' else 'unique work')
            failure = administration_hold(path, admin, retirement.git, retained_root=c.repo)
            self.assertEqual(failure['code'], 'administration_unknown')
            self.assertIn(name, failure['remedy'])
            entry.unlink()

    def test_only_relevant_git_locks_hold(self):
        from syncwheel_delivered_checks import administration_hold
        c = self.case; path = c.worktree(); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        unrelated = c.repo / '.git/unrelated-tool.lock'; unrelated.write_text('')
        self.assertIsNone(administration_hold(path, admin, retirement.git, retained_root=c.repo))
        relevant = c.repo / '.git/packed-refs.lock'; relevant.write_text('')
        self.assertEqual(administration_hold(path, admin, retirement.git, retained_root=c.repo)['code'], 'git_lock')

    def test_current_mypy_database_and_forged_cache_layout(self):
        import sqlite3
        from syncwheel_retired_inventory import ignored_inventory
        c = self.case; path = c.worktree()
        (path / '.gitignore').write_text((path / '.gitignore').read_text() + '.mypy_cache/\n')
        cache = path / '.mypy_cache/3.12'; cache.mkdir(parents=True)
        with sqlite3.connect(cache / 'cache.db') as database:
            database.execute('create table fixture (value text)')
        self.assertIsNone(ignored_inventory(path, retirement.git)[1])
        notes = cache / 'important/notes.data.json'; notes.parent.mkdir(); notes.write_text('WORK')
        self.assertIn('notes.data.json', ignored_inventory(path, retirement.git)[1]['remedy'])

    def test_history_retained_in_common_branch_reflog_is_not_unique(self):
        from syncwheel_delivered_checks import administration_hold
        c = self.case; path = c.worktree()
        original = c.g(path, 'rev-parse', 'HEAD')
        c.g(path, 'commit', '-q', '--amend', '-m', 'amended', env=OLD); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        self.assertIn(original, c.g(path, 'reflog', 'show', '--format=%H', 'refs/heads/feature'))
        self.assertIsNone(administration_hold(path, admin, retirement.git, retained_root=c.repo))

    def test_lossy_clean_filter_compares_checkout_bytes(self):
        from syncwheel_delivered_checks import checkout_bytes_hold
        c = self.case; path = c.worktree()
        c.g(path, 'config', 'filter.strip.clean', "sed '/^OUTPUT/d'")
        (path / '.gitattributes').write_text('*.nb filter=strip\n')
        (path / 'experiment.nb').write_text('cell\nOUTPUT expensive result\n')
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'filtered notebook', env=OLD)
        self.assertEqual(c.g(path, 'status', '--porcelain'), '')
        failure = checkout_bytes_hold(path, retirement.git)
        self.assertEqual(failure['code'], 'filtered_working_bytes')
        self.assertIn('experiment.nb', failure['remedy'])
        (path / 'experiment.nb').write_text('cell\n')
        self.assertIsNone(checkout_bytes_hold(path, retirement.git))

    def test_fetch_head_and_sparse_configuration_do_not_hold(self):
        from syncwheel_delivered_checks import administration_hold
        c = self.case; path = c.worktree(); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'FETCH_HEAD').write_text('obsolete fetch observation\n')
        (admin / 'config.worktree').write_text('[core]\n sparseCheckout = true\n sparseCheckoutCone = false\n[index]\n sparse = false\n')
        self.assertIsNone(administration_hold(path, admin, retirement.git, retained_root=c.repo))
        (admin / 'config.worktree').write_text('[custom]\n saved = private\n')
        failure = administration_hold(path, admin, retirement.git, retained_root=c.repo)
        self.assertIn('custom.saved', failure['remedy'])

    def test_nested_packages_and_newer_files_are_inventory_evidence(self):
        from syncwheel_retired_inventory import ignored_inventory
        c = self.case; path = c.worktree()
        root = path / 'node_modules'; root.mkdir()
        marker = root / '.package-lock.json'; marker.write_text('{}')
        os.utime(marker, ns=(1_000_000_000, 1_000_000_000))
        (root / '.yarn-state.yml').write_text('metadata')
        for name in ('lib/package.json', 'lib/node_modules/shipped-fixture.txt',
                     '.vite/deps/react.js', '.prisma/client/package.json'):
            file = root / name; file.parent.mkdir(parents=True, exist_ok=True); file.write_text('{}')
        inventory, failure = ignored_inventory(path, retirement.git)
        self.assertIsNone(failure)
        self.assertEqual([entry['path'] for entry in inventory], ['node_modules'])
        self.assertIn('node_modules/lib/node_modules/shipped-fixture.txt', inventory[0]['newer_files'])
        for name in ('credentials.json', 'secrets.yaml', '.npmrc', '.envrc', 'id_rsa.bak', 'private.key~'):
            file = root / 'lib' / name; file.write_text('keep')
            _, failure = ignored_inventory(path, retirement.git)
            self.assertIn(name, failure['remedy'])
            file.unlink()

class DeferredFingerprintTest(unittest.TestCase):
    def test_stat_fingerprint_detects_changes_without_following_links(self):
        import tempfile
        from syncwheel_delivered_checks import fingerprint, fingerprint_changes
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'work'; root.mkdir()
            outside = Path(directory) / 'outside'; outside.mkdir(); (outside / 'private').write_text('keep')
            (root / 'link').symlink_to(outside, target_is_directory=True)
            (root / 'file').write_text('before')
            before = fingerprint(root)
            self.assertNotIn('link/private', before['entries'])
            (root / 'file').write_text('after work')
            changes = fingerprint_changes(before, fingerprint(root))
            self.assertIn('file', changes['paths'])

    def test_process_scanner_reads_foreign_namespace_mount_coordinates(self):
        import tempfile
        import syncwheel_retire_copy as processes
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory); root = base / 'work tree'; root.mkdir()
            proc = base / 'proc'; process = proc / '123'
            (process / 'ns').mkdir(parents=True); (process / 'fd').mkdir()
            (proc / 'self/ns').mkdir(parents=True)
            (proc / 'self/ns/mnt').symlink_to('mnt:[1]')
            (process / 'ns/mnt').symlink_to('mnt:[2]')
            (process / 'cwd').symlink_to('/workspace')
            (process / 'root').symlink_to('/')
            info = root.stat(); dev = f'{os.major(info.st_dev)}:{os.minor(info.st_dev)}'
            (proc / 'self/mountinfo').write_text(f'1 0 {dev} / / rw - ext4 fixture rw\n')
            (process / 'mountinfo').write_text(f'1 0 {dev} / / rw - ext4 fixture rw\n')
            self.assertIsNone(processes.inspect_lane_users(root, proc)['code'])
            escaped = str(root).replace(' ', '\\040')
            (process / 'mountinfo').write_text(f'2 1 {dev} {escaped} /workspace rw - ext4 fixture rw\n')
            result = processes.inspect_lane_users(root, proc)
            self.assertEqual(result['code'], 'visible_process')
            self.assertIn('123', result['remedy'])

    def test_unwritable_directory_is_found_by_the_stat_pass(self):
        import tempfile
        from syncwheel_delivered_checks import fingerprint
        if os.geteuid() == 0:
            self.skipTest('root can write through mode permissions')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'work'; root.mkdir()
            protected = root / 'generated'; protected.mkdir(); protected.chmod(0o555)
            try:
                with self.assertRaises(PermissionError): fingerprint(root, writable=True)
            finally: protected.chmod(0o755)

    def test_namespace_specific_bind_mount_is_use_but_shared_host_root_is_not(self):
        import tempfile
        import syncwheel_retire_copy as processes
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'work'; root.mkdir()
            info = root.stat(); dev = f'{os.major(info.st_dev)}:{os.minor(info.st_dev)}'
            host = [(dev, '/', '/')]
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, str(root), '/workspace')]), {str(root)})
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, str(root.parent), '/workspace')]), set())
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, str(root / 'child'), '/workspace')]), {str(root)})
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, '/', '/')]), set())
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, '/', '/host')]), set())
