"""Regression scenarios for independent retirement review findings."""

import contextlib
import io
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest import mock

import test_delivered_worktrees as fixtures
import syncwheel as api
import syncwheel_delivered as retirement

OLD = {'GIT_COMMITTER_DATE': '2020-01-01T00:00:00Z'}


class RetirementReviewTest(unittest.TestCase):
    def setUp(self):
        self.case = fixtures.DeliveredTest()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def retire(self, plan=None):
        c = self.case
        return c.engine.retire_delivered_worktrees(plan or c.engine.plan(False), fetch=False)

    def reuse(self, path, branch='second', detached=False):
        c = self.case
        c.g(c.repo, 'worktree', 'add', '-q', '-b', branch, str(path), c.base, env=OLD)
        (path / branch).write_text(branch)
        c.g(path, 'add', branch)
        c.g(path, 'commit', '-qm', branch, env=OLD)
        if detached:
            c.g(path, 'checkout', '-q', '--detach', env=OLD)
            c.g(c.repo, 'branch', '-D', branch)
        return c.g(path, 'rev-parse', 'HEAD')

    def test_completed_terminal_is_not_reused_for_detached_path(self):
        c = self.case
        path = c.worktree('desk', detached=True)
        first = c.merge(path)
        old = self.retire()['retired'][0]
        head = self.reuse(path, detached=True)
        c.merge(path)
        new = self.retire()['retired'][0]
        self.assertNotEqual(old['operation'], new['operation'])
        self.assertEqual(new['head'], head)
        self.assertEqual(c.g(c.repo, 'rev-parse', new['recovery_ref']), head)
        self.assertEqual(c.g(c.repo, 'rev-parse', old['recovery_ref']), first['head'])
        self.assertEqual(retirement.DeliveredWorktrees.pending(api.load_ledger_events(c.repo, c.manifest_path)), {})

    def test_changed_head_starts_new_intent_and_transfers_only_its_owned_lock(self):
        c = self.case
        path = c.worktree('locked', detached=True)
        c.merge(path)
        def stop(stage):
            if stage == 'delivered_after_lock':
                raise RuntimeError('death')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.retire()
        old = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        (path / 'new').write_text('new')
        c.g(path, 'add', 'new'); c.g(path, 'commit', '-qm', 'new', env=OLD)
        head = c.g(path, 'rev-parse', 'HEAD'); c.merge(path)
        result = self.retire()['retired'][0]
        self.assertNotEqual(result['operation'], old['operation'])
        self.assertEqual(result['head'], head)
        self.assertEqual(c.g(c.repo, 'rev-parse', result['recovery_ref']), head)

    def test_completed_terminal_is_not_reused_for_governed_generation(self):
        c = self.case
        path = c.worktree('desk')
        c.merge(path)
        c.lane(path)
        old = self.retire()['retired'][0]
        head = self.reuse(path)
        c.merge(path)
        c.lane(path)
        new = self.retire()['retired'][0]
        self.assertNotEqual(new['operation'], old['operation'])
        self.assertEqual(new['head'], head)
        self.assertEqual(new['branch'], 'second')
        self.assertEqual(api.load_governed_worktree_registry(c.repo)[0]['lanes'], [])

    def test_unfinished_intent_does_not_anchor_an_old_head(self):
        c = self.case
        path = c.worktree('desk', detached=True)
        c.merge(path)
        def dirty(stage):
            if stage == 'delivered_before_remove':
                (path / 'new').write_text('new')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=dirty):
            self.assertTrue(self.retire()['failures'])
        old = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        c.g(path, 'add', 'new')
        c.g(path, 'commit', '-qm', 'new', env=OLD)
        head = c.g(path, 'rev-parse', 'HEAD')
        c.merge(path)
        result = self.retire()['retired'][0]
        self.assertEqual(result['head'], head)
        self.assertNotEqual(result['operation'], old['operation'])
        self.assertEqual(c.g(c.repo, 'rev-parse', result['recovery_ref']), head)

    def test_reopened_absent_lane_does_not_inherit_creation_exception(self):
        c = self.case
        path = c.worktree('desk')
        c.merge(path)
        c.lane(path)
        self.retire()
        c.g(c.repo, 'worktree', 'add', '-q', str(path), 'desk')
        c.lane(path, created_at='2090-01-01T00:00:00Z')
        c.g(c.repo, 'worktree', 'remove', str(path))
        plan = c.engine.plan(False)
        self.assertIn('created_after_merge', [x['code'] for x in plan['held'] if x['path'] == str(path)])
        self.assertEqual(plan['pending'], [])
        self.assertEqual(self.retire(plan)['retired'], [])

    def test_old_terminal_does_not_suppress_unrelated_expired_lane(self):
        c = self.case
        path = c.worktree('desk')
        c.merge(path)
        c.lane(path)
        self.retire()
        self.reuse(path)
        lane = c.lane(path)
        for absent in (False, True):
            if absent:
                c.g(c.repo, 'worktree', 'remove', str(path))
            baseline = api.governed_worktree_cleanup_candidates(c.repo, c.manifest)
            preview = c.command_gc()
            self.assertEqual([x['id'] for x in preview['governed_worktree_candidates']], [x['id'] for x in baseline])
            self.assertIn(lane['id'], [x['id'] for x in baseline])
            self.assertEqual(preview['delivered_worktrees']['pending'], [])
            self.assertNotIn(lane['id'], preview['delivered_worktrees']['protected_lanes'])

    def test_nested_repositories_are_held_in_tracked_and_cache_directories(self):
        c = self.case
        for index, name in enumerate(('tracked', 'node_modules/pkg', '.pytest_cache/pkg')):
            path = c.worktree('nested-' + str(index))
            child = path / name
            child.mkdir(parents=True)
            if name == 'tracked':
                (child / 'file').write_text('tracked')
                c.g(path, 'add', 'tracked/file')
                c.g(path, 'commit', '-qm', 'tracked', env=OLD)
            c.g(child, 'init', '-q')
            c.merge(path)
            self.assertIn('nested_repository', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(path)])
            self.assertTrue((child / '.git').exists())

    def test_legacy_state_or_unfinished_legacy_intent_holds_present_and_missing_lane(self):
        import syncwheel_worktrees as governed
        c = self.case
        for state in ('active', 'captured_pending_cleanup', 'reaped'):
            path = c.worktree('legacy-' + state)
            proof = c.merge(path)
            lane = c.lane(path, state=state)
            if state == 'active':
                governed.prepare_governed_worktree_cleanup(lane, 'governed_worktree_reaped', 'expired', proof['head'])
                c.engine.service.append_governed_worktree_cleanup_intent(lane, c.manifest_path)
            for absent in (False, True):
                if absent:
                    c.g(c.repo, 'worktree', 'remove', str(path))
                held = c.engine.plan(False)['held']
                self.assertIn('legacy_cleanup_pending', [i['code'] for i in held if i['path'] == str(path)])

    def test_delivery_hint_does_not_replace_dirty_gate_or_remedy(self):
        c = self.case
        path = c.worktree('desk')
        proof = c.merge(path)
        c.manifest['stacks'] = [{'id': 'desk', 'branch': 'desk', 'base': 'origin/main',
                                 'target_remote': 'origin', 'target_branch': 'main', 'commits': [proof['head']]}]
        c.manifest['integration']['stacks'] = ['desk']
        c.manifest_path.write_text(json.dumps(c.manifest))
        c.lane(path, target='desk', lease_expires_at='2090-01-01T00:00:00Z')
        (path / 'feature').write_text('precious edit')
        with mock.patch.object(api, 'delivered_worktree_hints'):
            baseline = api.governed_worktree_diagnostics(c.repo, c.manifest, c.manifest_path)['lanes'][0]
        observed = api.governed_worktree_diagnostics(c.repo, c.manifest, c.manifest_path)['lanes'][0]
        self.assertEqual((observed['code'], observed['remedy']), (baseline['code'], baseline['remedy']))
        self.assertEqual(observed['code'], 'dirty')
        self.assertIn('gc --delivered', observed['delivery_hint']['remedy'])
        for command in (['sync'], ['stack', 'close', 'desk']):
            args = api.build_parser().parse_args([*command, '--repo', str(c.repo)])
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(api.SyncwheelError):
                api.governed_worktree_preflight(args)

    def test_active_lease_requires_same_pr_head_branch(self):
        c = self.case
        path = c.worktree('feature')
        other = path.parent / 'next'
        c.g(c.repo, 'worktree', 'add', '-qb', 'next-task', str(other), 'feature', env=OLD)
        c.lane(other, lease_expires_at='2090-01-01T00:00:00Z')
        c.merge(path)
        self.assertIn('delivery_branch_mismatch', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(other)])
        registry, _ = api.load_governed_worktree_registry(c.repo)
        registry['lanes'][0]['lease_expires_at'] = '2020-01-01T00:00:00Z'
        api.save_governed_worktree_registry(c.repo, registry)
        c.candidate(other)
        same = c.lane(path, lease_expires_at='2090-01-01T00:00:00Z')
        c.candidate(path)

    def test_default_target_uses_canonical_remote_in_fork_layout(self):
        import subprocess
        c = self.case
        upstream = c.tmp / 'upstream.git'
        c.g(c.tmp, 'clone', '--bare', '-q', str(c.remote), str(upstream))
        c.g(c.repo, 'remote', 'rename', 'origin', 'fork')
        c.g(c.repo, 'remote', 'add', 'origin', str(upstream))
        c.manifest['defaults'].update(canonical_remote='origin', publication_remote='fork')
        path = c.worktree()
        head = c.g(path, 'rev-parse', 'HEAD')
        c.g(c.repo, 'merge', '--squash', head)
        c.g(c.repo, 'commit', '-qm', 'fork delivery')
        merged = c.g(c.repo, 'rev-parse', 'HEAD')
        c.g(c.repo, 'push', '-q', 'fork', 'main')
        api.append_ledger_event(c.repo, 'github_pr_merge_prepared', {'plan': {'operationId': head, 'branch': path.name,
            'baseBranch': 'main', 'repository': 'example/project'}}, c.manifest_path)
        api.append_ledger_event(c.repo, 'github_pr_merge_receipt', {'operationId': head, 'status': 'succeeded',
            'headSha': head, 'mergeCommit': merged, 'pullRequest': {'number': 7},
            'mergedAt': '2026-12-14T23:59:59Z'}, c.manifest_path)
        self.assertEqual(c.engine.target(None), ('origin', 'main'))
        self.assertFalse(c.engine.plan(True)['candidates'])

    def test_batch_continues_after_partial_removal_and_reports_orphan_folder(self):
        import subprocess
        c = self.case
        paths = [c.worktree(name) for name in ('a', 'b', 'c')]
        for path in paths:
            c.g(path, 'rm', '-q', 'feature')
            (path / ('unique-' + path.name)).write_text(path.name)
            c.g(path, 'add', '.')
            c.g(path, 'commit', '-qm', 'unique', env=OLD)
            c.merge(path)
            c.lane(path)
        broken = str(paths[1])
        real = retirement.git
        def fail(path, *args, **kwargs):
            if args[:2] == ('worktree', 'remove') and args[-1] == broken:
                real(path, *args, **kwargs)
                Path(broken).mkdir()
                (Path(broken) / 'left').write_text('preserve')
                return subprocess.CompletedProcess(args, 1, '', 'partial removal failure')
            return real(path, *args, **kwargs)
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False,
                               apply=True, delivered=True, lanes=None, json=True)
        output = io.StringIO()
        with mock.patch.object(retirement, 'git', side_effect=fail), contextlib.redirect_stdout(output):
            self.assertEqual(api.command_gc(args), 1)
        result = json.loads(output.getvalue())['delivered_worktrees']
        self.assertEqual(len(result['retired']), 2)
        self.assertEqual(result['failures'][0]['code'], 'retirement_folder_remaining')
        self.assertEqual((Path(broken) / 'left').read_text(), 'preserve')
        self.assertIn('retirement_folder_remaining', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == broken])

    def test_normal_removal_is_not_forced_and_late_dirt_is_preserved(self):
        c = self.case
        path = c.worktree()
        c.merge(path)
        real = retirement.git
        armed = False
        def mutate(root, *args, **kwargs):
            if armed and args[:2] == ('rev-parse', '--verify'):
                (path / 'late').write_text('keep')
            return real(root, *args, **kwargs)
        def arm(stage):
            nonlocal armed
            if stage == 'delivered_before_remove':
                armed = True
        plan = c.engine.plan(False)
        with mock.patch.object(retirement, 'git', side_effect=mutate), mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=arm):
            result = self.retire(plan)
        self.assertTrue(result['failures'])
        self.assertEqual((path / 'late').read_text(), 'keep')
        (path / 'late').unlink()
        result = self.retire()
        self.assertFalse(result['retired'][0]['removal']['force'])

    def test_process_check_is_repeated_at_the_final_probe(self):
        c = self.case
        path = c.worktree()
        c.merge(path)
        armed = False
        def arm(stage):
            nonlocal armed
            if stage == 'delivered_before_final_probe':
                armed = True
        def usage(folder):
            return {'code': 'visible_process', 'remedy': 'stop writer', 'unreadable_others': set()} if armed else {'code': None}
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=arm), \
             mock.patch.object(retirement, 'require_no_visible_lane_users', side_effect=usage):
            result = self.retire()
        self.assertEqual(result['failures'][0]['code'], 'visible_process')
        self.assertTrue(path.exists())

    def test_rewritten_refs_and_reflog_only_work_are_held_including_submodules(self):
        c = self.case
        path = c.worktree()
        c.merge(path)
        c.g(path, 'update-ref', 'refs/rewritten/onto', c.base)
        self.assertIn('worktree_refs', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(path)])
        c.g(path, 'update-ref', '-d', 'refs/rewritten/onto')
        c.g(path, 'checkout', '-q', '--detach', env=OLD)
        (path / 'private').write_text('private')
        c.g(path, 'add', 'private')
        c.g(path, 'commit', '-qm', 'private', env=OLD)
        c.g(path, 'checkout', '-q', 'feature', env=OLD)
        self.assertTrue(c.candidate(path)['reflog_commits'])
        second = c.worktree('submodule')
        child = c.submodule(second)
        c.merge(second)
        c.g(child, 'branch', 'config')
        c.candidate(second)
        c.g(child, 'config', 'user.name', 'Fixture')
        c.g(child, 'config', 'user.email', 'fixture@example.invalid')
        c.g(child, 'checkout', '-q', '--detach')
        (child / 'module').write_text('private')
        c.g(child, 'commit', '-qam', 'private')
        c.g(child, 'checkout', '-q', 'main')
        self.assertIn('submodule_recovery_required', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(second)])

    def test_failed_worktree_list_is_unknown(self):
        import subprocess
        c = self.case
        c.missing_lane()
        real = api.git
        def unavailable(root, *args, **kwargs):
            if args[:2] == ('worktree', 'list'):
                return subprocess.CompletedProcess(args, 1, '', 'unavailable')
            return real(root, *args, **kwargs)
        with mock.patch.object(api, 'git', side_effect=unavailable):
            plan = c.engine.plan(False)
        self.assertEqual(plan['candidates'], [])
        self.assertEqual(plan['unknown'][0]['code'], 'worktree_list_unknown')

    def test_base_mismatch_reflog_head_mismatch_and_moved_branch_are_refused(self):
        c = self.case
        path = c.worktree()
        proof = c.merge(path, base='integration')
        c.g(c.repo, 'push', '-q', 'origin', 'main')
        c.g(c.repo, 'merge-base', '--is-ancestor', proof['mergeCommit'], 'origin/main')
        self.assertFalse(c.engine.plan(False)['candidates'])
        good = c.worktree('good')
        c.merge(good)
        admin = Path(c.g(good, 'rev-parse', '--absolute-git-dir'))
        log = admin / 'logs/HEAD'
        lines = log.read_text().splitlines()
        fields = lines[-1].split(' ', 2)
        lines[-1] = ' '.join((fields[0], c.base, fields[2]))
        log.write_text('\n'.join(lines) + '\n')
        self.assertIn('reflog_unavailable', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(good)])
        missing, lane, _ = c.missing_lane('branch-moved')
        plan = c.engine.plan(False)
        c.g(c.repo, 'update-ref', 'refs/heads/' + lane['branch'], c.base)
        self.assertIn('branch_changed', [i['code'] for i in self.retire(plan)['failures'] if i['path'] == str(missing)])

    def test_operation_markers_and_absent_locked_or_leased_lanes_hold(self):
        import shutil
        c = self.case
        path = c.worktree()
        proof = c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        for marker in ('MERGE_HEAD', 'rebase-merge', 'REVERT_HEAD', 'BISECT_LOG'):
            location = admin / marker
            if marker == 'rebase-merge':
                location.mkdir()
            else:
                location.write_text(proof['head'])
            self.assertIn('operation_in_progress', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(path)])
            location.rmdir() if location.is_dir() else location.unlink()
        c.lane(path)
        c.g(c.repo, 'worktree', 'lock', '--reason', 'foreign', str(path))
        shutil.rmtree(path)
        self.assertIn('registration_present', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(path)])
        leased, _, _ = c.missing_lane('leased')
        registry, _ = api.load_governed_worktree_registry(c.repo)
        registry['lanes'][-1].update(owner='unknown@remote:1', lease_expires_at='2090-01-01T00:00:00Z')
        api.save_governed_worktree_registry(c.repo, registry)
        self.assertIn('unverified_owner', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(leased)])

    def test_plain_gc_recovers_legacy_ledger_and_prunes_stale_lock_behaviorally(self):
        import syncwheel_worktrees as governed
        c = self.case
        path = c.worktree('recover')
        head = c.g(path, 'rev-parse', 'HEAD')
        lane = c.lane(path, state='captured_pending_cleanup', pending_reason='reaping',
                      cleanup_tip=head, recovery_ref='refs/syncwheel/recovery/fixture')
        governed.prepare_governed_worktree_cleanup(lane, 'governed_worktree_reaped', 'expired', head)
        c.engine.service.append_governed_worktree_cleanup_intent(lane, c.manifest_path)
        api.save_governed_worktree_registry(c.repo, {'version': 1, 'lanes': []})
        (path / 'precious').write_text('preserve')
        stale = c.engine.service.governed_worktree_lock_path().with_name('governed-worktrees.lock.stale-fixture')
        stale.write_text('stale')
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False, apply=True,
                               delivered=False, lanes=None, json=True)
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(api.command_gc(args), 1)
        registry, _ = api.load_governed_worktree_registry(c.repo)
        self.assertEqual([i['id'] for i in registry['lanes']], ['recover'])
        self.assertFalse(stale.exists())
        self.assertEqual(c.g(c.repo, 'rev-parse', 'recover'), head)
        self.assertEqual((path / 'precious').read_text(), 'preserve')

    def test_delivered_branches_are_excluded_from_tombstones_and_backups(self):
        c = self.case
        path = c.worktree()
        proof = c.merge(path)
        backup = 'backup/feature-before-syncwheel-20200101T000000000000Z'
        c.g(c.repo, 'branch', backup, proof['head'])
        excluded = api.delivered_branch_exclusions(c.repo, c.manifest, c.manifest_path)
        self.assertIn('feature', excluded)
        self.assertIn(backup, excluded)
        config = {'mode': 'active-active', 'remote': 'origin', 'gc': {
            'worktree_grace_days': 0, 'backup_retention_days': 0, 'backup_keep': 0}}
        state = {'tip': proof['mergeCommit'], 'state': {'tombstones': [{
            'stack': 'gone', 'branch': 'feature', 'remote_tip': proof['head'], 'reason': 'merged',
            'closed_at': '2020-01-01T00:00:00Z'}]}}
        before = c.g(c.repo, 'show-ref')
        with mock.patch.object(api, 'coordination_config', return_value=config), \
             mock.patch.object(api, 'remote_ref_tips', return_value={'refs/heads/feature': proof['head']}):
            baseline = api.coordination_gc_plan(c.repo, c.manifest, fetch=False, state_info=state)
            self.assertTrue(any(i.get('branch') == backup for i in baseline['candidates']))
            self.assertTrue(any(i.get('branch') == 'feature' for i in baseline['candidates']))
            for implicit in (False, True):
                with self.subTest(implicit=implicit):
                    applied = api.run_coordination_gc(c.repo, c.manifest, apply=True, fetch=False,
                                                       state_info=state, implicit=implicit, exclude_branches=excluded)
                    self.assertEqual(applied['applied_candidates'], [])
        self.assertTrue(path.exists())
        self.assertEqual(c.g(c.repo, 'show-ref'), before)
        # Captured, immutable forge facts remain usable without turning a terminal into an intent.
        first = self.retire()['retired'][0]
        facts = retirement.receipt_evidence(api.load_ledger_events(c.repo, c.manifest_path))
        self.assertTrue(any(i['head'] == first['head'] for i in facts))


    def test_review3_kept_branch_survives_two_real_gc_calls_with_old_tombstone(self):
        c = self.case
        config = {'mode': 'active-active', 'remote': 'origin', 'gc': {
            'worktree_grace_days': 0, 'backup_retention_days': 30, 'backup_keep': 9}}
        real = api.run_coordination_gc
        for delivered_first in (False, True):
            with self.subTest(delivered_first=delivered_first):
                path = c.worktree('kept-' + str(delivered_first))
                proof = c.merge(path)
                c.g(c.repo, 'push', '-q', 'origin', path.name)
                state = {'tip': proof['mergeCommit'], 'state': {'tombstones': [{
                    'stack': 'gone', 'branch': path.name, 'remote_tip': proof['head'], 'reason': 'merged',
                    'closed_at': '2020-01-01T00:00:00Z'}]}}
                def run(root, manifest, **kwargs):
                    return real(root, manifest, **{**kwargs, 'state_info': state})
                remote = c.g(c.remote, 'show-ref')
                with mock.patch.object(api, 'coordination_config', return_value=config), \
                     mock.patch.object(api, 'remote_ref_tips', return_value={'refs/heads/' + path.name: proof['head']}), \
                     mock.patch.object(api, 'run_coordination_gc', side_effect=run):
                    first = c.command_gc('apply', *(['delivered'] if delivered_first else []))
                    self.assertEqual(len(first['delivered_worktrees']['retired']), 1)
                    for flags in (('apply',), ('apply', 'delivered'), ('apply',)):
                        result = c.command_gc(*flags)
                        self.assertEqual(result.get('applied_candidates', []), [])
                        self.assertEqual(c.g(c.repo, 'rev-parse', path.name), proof['head'])
                        self.assertEqual(c.g(c.remote, 'show-ref'), remote)

    def test_review3_sync_and_publish_pass_delivery_exclusions_to_real_gc(self):
        c = self.case
        path = c.worktree('kept')
        proof = c.merge(path)
        c.g(c.repo, 'worktree', 'remove', str(path))
        c.g(c.repo, 'push', '-q', 'origin', path.name)
        config = {'mode': 'active-active', 'remote': 'origin', 'gc': {
            'worktree_grace_days': 0, 'backup_retention_days': 30, 'backup_keep': 9}}
        state = {'tip': proof['mergeCommit'], 'state': {'tombstones': [{
            'stack': 'gone', 'branch': path.name, 'remote_tip': proof['head'], 'reason': 'merged',
            'closed_at': '2020-01-01T00:00:00Z'}]}}
        real = api.run_coordination_gc
        def run(root, manifest, **kwargs):
            return real(root, manifest, **{**kwargs, 'fetch': False, 'state_info': state})
        with contextlib.ExitStack() as patches:
            replacements = {
                'coordination_config': config, 'coordination_is_active': True,
                'coordination_remote_is_reachable': True, 'validate_manifest': {'errors': []},
                'integration_sync_report': {}, 'reconcile_actions': [],
                'integration_commit_diagnostics': [], 'collect_repo_snapshot': {},
                'pending_coordination_publications': [], 'pending_coordination_publication_for_scope': None,
                'resolve_pending_coordination_publications': None, 'local_manifest_projection_is_convergent': True,
                'begin_coordination_publication': {'expected_coordination_state_tip': None, 'operation_token': 'fixture'},
                'coordinated_publish': {'state_tip': 'fixture', 'status': 'published'},
                'complete_coordination_publication': None, 'print_reconcile_report': None,
            }
            for name, value in replacements.items():
                patches.enter_context(mock.patch.object(api, name, return_value=value))
            patches.enter_context(mock.patch.object(api, 'remote_ref_tips', return_value={'refs/heads/kept': proof['head']}))
            calls = patches.enter_context(mock.patch.object(api, 'run_coordination_gc', side_effect=run))
            for command in ('sync', 'publish'):
                with self.subTest(command=command), contextlib.redirect_stdout(io.StringIO()):
                    args = api.build_parser().parse_args([command, '--no-fetch', '--repo', str(c.repo)])
                    args.git_args = []
                    self.assertEqual(getattr(api, 'command_' + command)(args), 0)
                    self.assertIn('kept', calls.call_args.kwargs['exclude_branches'])
                    self.assertEqual(c.g(c.repo, 'rev-parse', 'kept'), proof['head'])
            self.assertEqual(calls.call_count, 2)

    def test_review3_amend_rebase_and_detached_experiment_preserve_reflog_commits(self):
        c = self.case
        for method in ('amend', 'rebase', 'detached'):
            with self.subTest(method=method):
                path = c.worktree('reflog-' + method)
                original = c.g(path, 'rev-parse', 'HEAD')
                if method == 'amend':
                    c.g(path, 'commit', '-q', '--amend', '-m', 'amended', env=OLD)
                elif method == 'rebase':
                    (c.repo / 'upstream').write_text('upstream')
                    c.g(c.repo, 'add', 'upstream'); c.g(c.repo, 'commit', '-qm', 'upstream')
                    c.g(path, 'rebase', '-q', 'main', env=OLD)
                else:
                    c.g(path, 'checkout', '-q', '--detach', env=OLD)
                    (path / 'experiment').write_text('private experiment')
                    c.g(path, 'add', 'experiment'); c.g(path, 'commit', '-qm', 'experiment', env=OLD)
                    original = c.g(path, 'rev-parse', 'HEAD')
                    c.g(path, 'checkout', '-q', path.name, env=OLD)
                c.merge(path)
                plan = c.engine.plan(False)
                item = c.candidate(path, plan)
                self.assertEqual(bool(item['reflog_commits']), method == 'detached')
                result = self.retire(plan)
                self.assertEqual(result['failures'], [])
                terminal = next(i for i in result['retired'] if i['path'] == str(path))
                if method == 'detached':
                    ref = terminal['reflog_recovery_refs'][original]
                    self.assertEqual(c.g(c.repo, 'rev-parse', ref), original)
                else:
                    self.assertIn(original, c.g(c.repo, 'reflog', 'show', '--format=%H', path.name).splitlines())
                c.g(c.repo, 'cat-file', '-e', original + '^{commit}')

    def test_review3_failed_reflog_anchor_holds_and_releases_owned_lock(self):
        c = self.case
        path = c.worktree()
        c.g(path, 'checkout', '-q', '--detach', env=OLD)
        (path / 'experiment').write_text('keep')
        c.g(path, 'add', 'experiment'); c.g(path, 'commit', '-qm', 'experiment', env=OLD)
        c.g(path, 'checkout', '-q', path.name, env=OLD); c.merge(path)
        with mock.patch.object(c.engine.service, 'ensure_governed_worktree_recovery_ref', side_effect=api.SyncwheelError('fixture failure')):
            result = self.retire()
        self.assertEqual(result['failures'][0]['code'], 'head_reflog_recovery_required')
        self.assertTrue(path.exists())
        self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        self.assertEqual(self.retire()['failures'], [])

    def test_review3_missing_folder_stack_lock_is_a_hold(self):
        c = self.case
        path, lane, _ = c.missing_lane()
        registry, _ = api.load_governed_worktree_registry(c.repo)
        registry['lanes'][0]['target'] = 'selected'
        api.save_governed_worktree_registry(c.repo, registry)
        before = c.snapshot()
        with mock.patch.object(api, 'coordination_profile', return_value=({}, {'locks': {'selected': {}}})):
            plan = c.engine.plan(False)
        self.assertIn('stack_locked', [i['code'] for i in plan['held'] if i['path'] == str(path)])
        self.assertEqual(c.snapshot(), before)

    def test_review3_submodule_branch_reflog_is_not_retained_with_the_parent(self):
        c = self.case
        path = c.worktree()
        child = c.submodule(path)
        c.g(child, 'config', 'user.name', 'Fixture')
        c.g(child, 'config', 'user.email', 'fixture@example.invalid')
        c.g(child, 'checkout', '-q', 'main')
        original = c.g(child, 'rev-parse', 'HEAD')
        c.g(child, 'commit', '-q', '--amend', '-m', 'amended module')
        c.g(child, 'push', '-q', '--force', 'origin', 'main')
        c.g(path, 'add', 'module'); c.g(path, 'commit', '-qm', 'published module amendment', env=OLD)
        c.merge(path)
        self.assertIn(original, c.g(child, 'reflog', 'show', '--format=%H', 'main').splitlines())
        self.assertIn('submodule_recovery_required', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(path)])

    def test_review3_reflog_anchor_receipt_survives_interruption(self):
        c = self.case
        path = c.worktree()
        head = c.g(path, 'rev-parse', 'HEAD')
        c.g(path, 'checkout', '-q', '--detach', env=OLD)
        (path / 'experiment').write_text('keep')
        c.g(path, 'add', 'experiment'); c.g(path, 'commit', '-qm', 'experiment', env=OLD)
        experiment = c.g(path, 'rev-parse', 'HEAD')
        c.g(path, 'checkout', '-q', '--detach', head, env=OLD)
        c.g(c.repo, 'branch', '-D', path.name)
        c.merge(path)
        real = c.engine.append_retirement_event
        def stop(kind, *args):
            result = real(kind, *args)
            if kind == retirement.REFLOG_ANCHORED:
                raise RuntimeError('interrupted after durable anchor')
            return result
        with mock.patch.object(c.engine, 'append_retirement_event', side_effect=stop):
            with self.assertRaises(RuntimeError): self.retire()
        result = self.retire()
        self.assertEqual(result['failures'], [])
        self.assertEqual(c.g(c.repo, 'rev-parse', result['retired'][0]['recovery_ref']), head)
        ref = result['retired'][0]['reflog_recovery_refs'][experiment]
        self.assertEqual(c.g(c.repo, 'rev-parse', ref), experiment)

    def test_review3_non_utf8_paths_and_subject_errors_do_not_abort_gc(self):
        import os
        c = self.case
        broken = c.worktree('bad'); c.merge(broken)
        good = c.worktree('good'); c.merge(good)
        raw_path = Path(os.fsdecode(os.fsencode(c.repo / 'var/syncwheel') + b'/caf\xe9'))
        binary = c.worktree('binary-path', path=raw_path)
        c.merge(binary)
        fd = os.open(os.fsencode(broken) + b'/caf\xe9', os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
        for flags in ((), ('delivered',)):
            plan = c.command_gc(*flags)
            self.assertIn(str(broken), [i['path'] for i in plan['delivered_worktrees']['held']])
            self.assertIn(str(good), [i['path'] for i in plan['delivered_worktrees']['candidates']])
            self.assertIn(str(binary), [i['path'] for i in plan['delivered_worktrees']['candidates']])
        real = c.engine.prove_local
        def fail(item, *args, **kwargs):
            if item['path'] == str(broken):
                raise OSError('fixture observation failure')
            return real(item, *args, **kwargs)
        with mock.patch.object(c.engine, 'prove_local', side_effect=fail):
            plan = c.engine.plan(False)
        self.assertIn('planning_unavailable', [i['code'] for i in plan['held'] if i['path'] == str(broken)])
        self.assertIn(str(good), [i['path'] for i in plan['candidates']])
        for flags in (('apply', 'delivered'), ('apply',)):
            result = c.command_gc(*flags)
            self.assertEqual(result['delivered_worktrees']['failures'], [])
            self.assertTrue(broken.exists())
        self.assertFalse(good.exists())
        self.assertFalse(binary.exists())

    def test_review3_late_ignored_files_and_nested_bare_cache_hold(self):
        c = self.case
        path = c.worktree(); c.merge(path)
        def late(stage):
            if stage == 'delivered_before_final_probe':
                (path / 'late.secret').write_text('keep')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=late):
            result = self.retire()
        self.assertEqual(result['failures'][0]['code'], 'ignored_content')
        self.assertTrue((path / 'late.secret').exists())
        (path / 'late.secret').unlink()
        c.g(c.repo, 'init', '--bare', '-q', str(path / 'node_modules/private.git'))
        self.assertIn('nested_repository', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == str(path)])

    def test_review3_force_proof_hold_releases_owned_lock(self):
        c = self.case
        path = c.worktree(); c.submodule(path); c.merge(path)
        plan = c.engine.plan(False)
        real = c.engine.prove_local
        calls = 0
        def refuse(*args, **kwargs):
            nonlocal calls
            calls += 1
            return retirement.hold('dirty', 'fixture refusal') if calls == 3 else real(*args, **kwargs)
        with mock.patch.object(c.engine, 'prove_local', side_effect=refuse):
            result = self.retire(plan)
        self.assertEqual(result['failures'][0]['code'], 'dirty')
        self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        self.assertTrue(path.exists())
        self.assertEqual(self.retire()['failures'], [])


    def test_review4_writes_during_final_scan_survive_plain_and_forced_removal(self):
        c = self.case
        for submodule in (False, True):
            with self.subTest(submodule=submodule):
                path = c.worktree('last-window-' + str(submodule))
                if submodule:
                    c.submodule(path)
                c.merge(path)
                plan = c.engine.plan(False)
                force, scans = False, 0
                real = c.engine.append_retirement_event
                def event(kind, payload, key):
                    nonlocal force
                    if key.endswith(':force-removal'):
                        force = True
                    return real(kind, payload, key)
                name = 'late-untracked' if submodule else 'late.secret'
                def scan(folder):
                    nonlocal scans
                    scans += 1
                    if not submodule or force:
                        (path / name).write_text('preserve the final writer')
                    return {'code': None}
                with mock.patch.object(retirement, 'require_no_visible_lane_users', side_effect=scan), \
                     mock.patch.object(c.engine, 'append_retirement_event', side_effect=event):
                    result = self.retire(plan)
                self.assertEqual(result['retired'], [])
                self.assertEqual(result['failures'][0]['code'], 'dirty' if submodule else 'ignored_content')
                self.assertEqual((path / name).read_text(), 'preserve the final writer')
                self.assertEqual(scans, 2 if submodule else 1)

    def test_review4_plan_batches_processes_and_apply_scans_only_before_removal(self):
        c = self.case
        paths = []
        for name in ('one', 'two', 'three'):
            path = c.worktree(name); c.merge(path); paths.append(str(path))
        with mock.patch.object(retirement, 'inspect_retirement_users', side_effect=lambda folders: {
                str(folder): {'code': None} for folder in folders}) as batch, \
             mock.patch.object(retirement, 'require_no_visible_lane_users', return_value={'code': None}) as scan:
            plan = c.engine.plan(False)
            self.assertEqual(batch.call_count, 1)
            self.assertEqual(set(batch.call_args.args[0]), set(paths))
            self.assertEqual(scan.call_count, 0)
            result = self.retire(plan)
            self.assertEqual(result['failures'], [])
            self.assertEqual(len(result['retired']), 3)
            self.assertEqual(batch.call_count, 1)
            self.assertEqual(scan.call_count, 3)

    def test_review4_ref_event_gap_recovers_only_tips_and_prints_every_ref(self):
        c = self.case
        path = c.worktree()
        c.g(path, 'checkout', '-q', '--detach', env=OLD)
        commits = []
        for number in range(2):
            (path / 'experiment').write_text(str(number))
            c.g(path, 'add', 'experiment'); c.g(path, 'commit', '-qm', 'experiment ' + str(number), env=OLD)
            commits.append(c.g(path, 'rev-parse', 'HEAD'))
        c.g(path, 'checkout', '-q', path.name, env=OLD); c.merge(path)
        real = c.engine.append_retirement_event
        def interrupt(kind, payload, key):
            if kind == retirement.REFLOG_ANCHORED:
                raise KeyboardInterrupt('between ref creation and event')
            return real(kind, payload, key)
        with mock.patch.object(c.engine, 'append_retirement_event', side_effect=interrupt):
            with self.assertRaises(KeyboardInterrupt): self.retire()
        pending = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        prefix = 'refs/syncwheel/recovery/delivered-reflog/' + pending['operation'] + '/'
        refs = c.g(c.repo, 'for-each-ref', '--format=%(refname)', prefix).splitlines()
        self.assertEqual(refs, [prefix + commits[-1]])
        output = io.StringIO()
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False,
                               apply=True, delivered=True, lanes=None, json=False)
        with contextlib.redirect_stdout(output):
            self.assertEqual(api.command_gc(args), 0)
        terminal = [e['payload'] for e in api.load_ledger_events(c.repo, c.manifest_path)
                    if e['type'] == retirement.TERMINAL][-1]
        self.assertEqual(terminal['reflog_recovery_refs'], {commits[-1]: refs[0]})
        self.assertIn('recovery ref: ' + refs[0], output.getvalue())
        c.g(c.repo, 'merge-base', '--is-ancestor', commits[0], refs[0])

    def test_review4_every_error_releases_own_lock_and_held_apply_cleans_stale_token(self):
        c = self.case
        path = c.worktree(detached=True); c.merge(path)
        with mock.patch.object(c.engine.service, 'ensure_governed_worktree_recovery_ref', side_effect=api.SyncwheelError('anchor failed')):
            self.assertTrue(self.retire()['failures'])
        self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        real, calls = c.engine.prove_local, 0
        def bad_proof(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise api.SyncwheelError('second proof failed')
            return real(*args, **kwargs)
        plan = c.engine.plan(False)
        with mock.patch.object(c.engine, 'prove_local', side_effect=bad_proof):
            self.assertTrue(self.retire(plan)['failures'])
        self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        # Model the durable state left by SIGKILL, which cannot run finally.
        c.g(c.repo, 'worktree', 'lock', '--reason', intent['lock'], str(path))
        (path / 'precious').write_text('keep')
        before = c.snapshot()
        plan = c.engine.plan(False)
        self.assertEqual(c.snapshot(), before)
        result = self.retire(plan)
        self.assertEqual(result['retired'], [])
        self.assertEqual(result['unlocked_pending'][0]['operation'], intent['operation'])
        self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        self.assertEqual((path / 'precious').read_text(), 'keep')
        c.g(c.repo, 'worktree', 'lock', '--reason', 'syncwheel-delivered:foreign', str(path))
        self.retire(c.engine.plan(False))
        self.assertIn('locked syncwheel-delivered:foreign', c.g(c.repo, 'worktree', 'list', '--porcelain'))

    def test_review4_strict_utf8_text_escapes_undecodable_gc_and_status_paths(self):
        import os
        c = self.case
        path = c.worktree('encoded', path=Path(os.fsdecode(os.fsencode(c.repo / 'var/syncwheel') + b'/caf\xe9')))
        c.merge(path); c.lane(path)
        (path / 'precious').write_text('keep')
        raw_output, raw_errors = io.BytesIO(), io.BytesIO()
        stdout = io.TextIOWrapper(raw_output, encoding='utf-8', errors='strict', write_through=True)
        stderr = io.TextIOWrapper(raw_errors, encoding='utf-8', errors='strict', write_through=True)
        try:
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                for apply in (False, True):
                    args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False,
                                           apply=apply, delivered=True, lanes=None, json=False)
                    self.assertEqual(api.command_gc(args), 0)
                args = api.build_parser().parse_args(['status', '--repo', str(c.repo)])
                api.command_status(args)
                api.emit_governed_worktree_warnings(c.repo, c.manifest, manifest_path=c.manifest_path)
            self.assertIn('caf\\udce9', raw_output.getvalue().decode('utf-8'))
            self.assertIn('caf\\udce9', raw_errors.getvalue().decode('utf-8'))
        finally:
            stdout.detach(); stderr.detach()
        self.assertEqual((path / 'precious').read_text(), 'keep')


    def test_review5_final_scan_rechecks_every_mutable_local_proof(self):
        cases = [(kind, submodule, submodule) for submodule in (False, True)
                 for kind in ('nested', 'skip', 'assume', 'head', 'reflog', 'reflog-tip')]
        cases += [(kind, True, forced) for forced in (False, True)
                  for kind in ('sub-ignored', 'sub-stash', 'sub-private', 'sub-skip')]
        for kind, submodule, forced in cases:
            with self.subTest(kind=kind, submodule=submodule, forced=forced):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree()
                    child = c.submodule(path) if submodule else None
                    c.merge(path)
                    plan = c.engine.plan(False)
                    force, acted, scans = False, False, 0
                    real = c.engine.append_retirement_event
                    def event(event_kind, payload, key):
                        nonlocal force
                        if key.endswith(':force-removal'): force = True
                        return real(event_kind, payload, key)
                    def mutate():
                        if kind == 'nested':
                            nested = path / 'node_modules/private'
                            nested.mkdir(parents=True)
                            c.g(nested, 'init', '-q')
                            (nested / 'valuable').write_text('private repository')
                        elif kind in ('skip', 'assume', 'sub-skip'):
                            root, file = (child, 'module') if kind == 'sub-skip' else (path, 'feature')
                            flag = '--assume-unchanged' if kind == 'assume' else '--skip-worktree'
                            c.g(root, 'update-index', flag, file)
                            (root / file).write_text('hidden working edits')
                        elif kind == 'reflog-tip':
                            admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
                            log = admin / 'logs/HEAD'
                            lines = log.read_text().splitlines()
                            fields = lines[-1].split(' ', 2); fields[1] = c.base
                            lines[-1] = ' '.join(fields); log.write_text('\n'.join(lines) + '\n')
                        elif kind in ('head', 'reflog'):
                            if kind == 'reflog': c.g(path, 'checkout', '-q', '--detach', env=OLD)
                            (path / 'experiment').write_text('private commit')
                            c.g(path, 'add', 'experiment'); c.g(path, 'commit', '-qm', 'late commit', env=OLD)
                            if kind == 'reflog': c.g(path, 'checkout', '-q', path.name, env=OLD)
                        elif kind == 'sub-ignored':
                            admin = Path(c.g(child, 'rev-parse', '--absolute-git-dir'))
                            (admin / 'info').mkdir(exist_ok=True)
                            (admin / 'info/exclude').write_text('*.key\n')
                            (child / 'private.key').write_text('ignored private content')
                        elif kind == 'sub-stash':
                            (child / 'module').write_text('stashed private content')
                            c.g(child, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                                'stash', 'push', '-qm', 'late stash')
                        elif kind == 'sub-private':
                            head = c.g(child, 'rev-parse', 'HEAD')
                            c.g(child, 'checkout', '-qb', 'private')
                            (child / 'private').write_text('unpublished commit')
                            c.g(child, 'add', 'private')
                            c.g(child, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                                'commit', '-qm', 'late private commit')
                            c.g(child, 'checkout', '-q', '--detach', head)
                    def scan(folder):
                        nonlocal acted, scans
                        scans += 1
                        if not acted and (not forced or force):
                            mutate(); acted = True
                        return {'code': None}
                    with mock.patch.object(retirement, 'require_no_visible_lane_users', side_effect=scan), \
                         mock.patch.object(c.engine, 'append_retirement_event', side_effect=event):
                        result = c.engine.retire_delivered_worktrees(plan, fetch=False)
                    self.assertTrue(acted)
                    self.assertEqual(result['retired'], [])
                    self.assertEqual(len(result['failures']), 1)
                    self.assertTrue(path.exists())
                    self.assertEqual(scans, 2 if forced else 1)
                    self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
                finally:
                    c.doCleanups()

    def test_review5_unknown_delivery_releases_only_matching_pending_lock(self):
        c = self.case
        path = c.worktree(); c.merge(path)
        def stop(stage):
            if stage == 'delivered_after_lock': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.retire()
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        c.g(c.repo, 'worktree', 'lock', '--reason', intent['lock'], str(path))
        c.g(c.repo, 'update-ref', 'refs/remotes/origin/main', c.base)
        before = c.snapshot()
        plan = c.engine.plan(False)
        self.assertIn(str(path), [item['path'] for item in plan['unknown']])
        self.assertEqual(c.snapshot(), before)
        result = self.retire(plan)
        self.assertEqual(result['retired'], [])
        self.assertEqual(result['unlocked_pending'][0]['operation'], intent['operation'])
        self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        c.g(c.repo, 'worktree', 'lock', '--reason', 'foreign', str(path))
        self.retire(c.engine.plan(False))
        self.assertIn('locked foreign', c.g(c.repo, 'worktree', 'list', '--porcelain'))

    def test_review5_completed_records_isolate_planning_errors_and_report_apply_refusals(self):
        c = self.case
        paths = []
        for name in ('completed-a', 'completed-b'):
            path = c.worktree(name); c.merge(path); c.lane(path); paths.append(path)
            def stop(stage):
                if stage == 'delivered_after_terminal': raise RuntimeError('before registry')
            with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
                with self.assertRaises(RuntimeError):
                    c.engine.retire_delivered_worktrees(c.engine.plan(False), lanes=[name], fetch=False)
        real = c.engine.prove_local
        def unreadable(item, *args, **kwargs):
            if item['path'] == str(paths[0]): raise OSError('unreadable completed evidence')
            return real(item, *args, **kwargs)
        with mock.patch.object(c.engine, 'prove_local', side_effect=unreadable):
            plan = c.engine.plan(False)
        self.assertEqual([item['path'] for item in plan['completed']], [str(paths[1])])
        self.assertIn('planning_unavailable', [item['code'] for item in plan['held'] if item['path'] == str(paths[0])])
        plan = c.engine.plan(False)
        def refuse(item, *args, **kwargs):
            if item['path'] == str(paths[0]): return retirement.hold('coordination_lease', 'wait for writer')
            return real(item, *args, **kwargs)
        with mock.patch.object(c.engine, 'prove_local', side_effect=refuse):
            result = self.retire(plan)
        self.assertEqual([item['path'] for item in result['retired']], [str(paths[1])])
        self.assertEqual(result['failures'][0]['code'], 'coordination_lease')
        self.assertEqual([lane['path'] for lane in api.load_governed_worktree_registry(c.repo)[0]['lanes']], [str(paths[0])])
        plan = c.engine.plan(False)
        with mock.patch.object(c.engine, 'prove_local', side_effect=unreadable):
            result = self.retire(plan)
        self.assertEqual(result['failures'][0]['code'], 'retirement_failed')
        self.assertEqual(len(self.retire()['retired']), 1)

    def test_review5_absent_and_completed_records_require_the_fresh_process_scan(self):
        for completed in (False, True):
            with self.subTest(completed=completed):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    if completed:
                        path = c.worktree(); c.merge(path); lane = c.lane(path)
                        def stop(stage):
                            if stage == 'delivered_after_terminal': raise RuntimeError('before registry')
                        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
                            with self.assertRaises(RuntimeError): c.engine.retire_delivered_worktrees(c.engine.plan(False), fetch=False)
                    else:
                        path, lane, _ = c.missing_lane()
                    plan = c.engine.plan(False)
                    refs = c.g(c.repo, 'show-ref')
                    with mock.patch.object(retirement, 'require_no_visible_lane_users', return_value={
                            'code': 'visible_process', 'remedy': 'late process using deleted folder'}) as scan:
                        result = c.engine.retire_delivered_worktrees(plan, fetch=False)
                    self.assertEqual(scan.call_count, 1)
                    self.assertEqual(result['retired'], [])
                    self.assertEqual(result['failures'][0]['code'], 'visible_process')
                    self.assertEqual(api.load_governed_worktree_registry(c.repo)[0]['lanes'], [lane])
                    self.assertEqual(c.g(c.repo, 'show-ref'), refs)
                finally:
                    c.doCleanups()

    def test_review5_remaining_final_proof_window_and_last_git_observations(self):
        import time
        windows = {'plain': [], 'submodule': []}
        for submodule in (False, True):
            for sample in range(3):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree()
                    if submodule: c.submodule(path)
                    c.merge(path)
                    plan = c.engine.plan(False)
                    scan_end, commands, durations = None, [], []
                    def scan(folder):
                        nonlocal scan_end
                        scan_end = time.perf_counter(); commands.clear()
                        return {'code': None}
                    real = retirement.git
                    def observe(root, *args, **kwargs):
                        if args[:2] == ('worktree', 'remove'):
                            durations.append(time.perf_counter() - scan_end)
                            self.assertEqual(commands[-2:], ['ls-files', 'status'])
                        if scan_end is not None: commands.append(args[0])
                        return real(root, *args, **kwargs)
                    with mock.patch.object(retirement, 'require_no_visible_lane_users', side_effect=scan), \
                         mock.patch.object(retirement, 'git', side_effect=observe):
                        result = c.engine.retire_delivered_worktrees(plan, fetch=False)
                    self.assertEqual(result['failures'], [])
                    self.assertEqual(len(result['retired']), 1)
                    self.assertEqual(len(durations), 2 if submodule else 1)
                    windows['submodule' if submodule else 'plain'].append(durations[-1])
                finally:
                    c.doCleanups()
        print('\nFINAL_PROOF_WINDOW_SECONDS ' + json.dumps(windows), flush=True)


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
