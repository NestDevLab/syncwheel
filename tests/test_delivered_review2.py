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
        remaining = None
        def fail(path, *args, **kwargs):
            nonlocal remaining
            if args[:2] == ('worktree', 'remove'):
                pending = c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path))
                intent = pending.get(broken)
                if intent and args[-1] == intent.get('destination'):
                    remaining = Path(args[-1])
                    real(path, *args, **kwargs)
                    remaining.mkdir()
                    (remaining / 'left').write_text('preserve')
                    return subprocess.CompletedProcess(args, 1, '', 'partial removal failure')
            return real(path, *args, **kwargs)
        args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False,
                               apply=True, delivered=True, lanes=None, json=True)
        output = io.StringIO()
        with mock.patch.object(retirement, 'git', side_effect=fail), contextlib.redirect_stdout(output):
            self.assertEqual(api.command_gc(args), 1)
        result = json.loads(output.getvalue())['delivered_worktrees']
        self.assertEqual(len(result['retired']), 2)
        self.assertEqual(result['failures'][0]['code'], 'retirement_moved')
        self.assertEqual((remaining / 'left').read_text(), 'preserve')
        self.assertIn(str(remaining), result['failures'][0]['remedy'])
        self.assertIn('retirement_moved', [i['code'] for i in c.engine.plan(False)['held'] if i['path'] == broken])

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
        c.assert_hold(second, 'submodule_recovery_required')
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

    def test_review4_writes_during_original_scan_survive(self):
        c = self.case
        path = c.worktree(); c.merge(path)
        def scan(folder):
            (Path(folder) / 'late.secret').write_text('preserve the final writer')
            return {'code': None}
        with mock.patch.object(retirement, 'require_no_visible_lane_users', side_effect=scan):
            result = self.retire()
        self.assertEqual(result['retired'], [])
        self.assertEqual(result['failures'][0]['code'], 'ignored_content')
        self.assertEqual((path / 'late.secret').read_text(), 'preserve the final writer')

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
            self.assertEqual(scan.call_count, 6)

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
        for kind in ('nested', 'skip', 'assume', 'head', 'reflog', 'reflog-tip'):
            with self.subTest(kind=kind):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path); plan = c.engine.plan(False)
                    def scan(folder):
                        if kind == 'nested':
                            nested = path / 'node_modules/private'
                            nested.mkdir(parents=True); c.g(nested, 'init', '-q')
                            (nested / 'valuable').write_text('private repository')
                        elif kind in ('skip', 'assume'):
                            c.g(path, 'update-index', '--assume-unchanged' if kind == 'assume' else '--skip-worktree', 'feature')
                            (path / 'feature').write_text('hidden working edits')
                        elif kind == 'reflog-tip':
                            log = Path(c.g(path, 'rev-parse', '--absolute-git-dir')) / 'logs/HEAD'
                            lines = log.read_text().splitlines(); fields = lines[-1].split(' ', 2)
                            fields[1] = c.base; lines[-1] = ' '.join(fields)
                            log.write_text('\n'.join(lines) + '\n')
                        else:
                            if kind == 'reflog': c.g(path, 'checkout', '-q', '--detach', env=OLD)
                            (path / 'experiment').write_text('private commit')
                            c.g(path, 'add', 'experiment'); c.g(path, 'commit', '-qm', 'late commit', env=OLD)
                            if kind == 'reflog': c.g(path, 'checkout', '-q', path.name, env=OLD)
                        return {'code': None}
                    with mock.patch.object(retirement, 'require_no_visible_lane_users', side_effect=scan):
                        result = c.engine.retire_delivered_worktrees(plan, fetch=False)
                    self.assertEqual(result['retired'], [])
                    self.assertEqual(len(result['failures']), 1)
                    self.assertTrue(path.exists())
                    self.assertNotIn('locked', c.g(c.repo, 'worktree', 'list', '--porcelain'))
                finally: c.doCleanups()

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


    def test_review6_ignored_private_examples_preview_and_apply(self):
        c = self.case
        for index, name in enumerate(('node_modules/private/.env', 'node_modules/data.db',
                                      '__pycache__/notes.txt', 'node_modules/package/.env')):
            path = c.worktree('private-' + str(index))
            target = path / name; target.parent.mkdir(parents=True)
            if 'package/' in name:
                (target.parent / 'package.json').write_text('{}')
            target.write_text('valuable ignored content')
            if name.startswith('__pycache__'):
                (path / '.gitignore').write_text((path / '.gitignore').read_text() + '__pycache__/\n')
                c.g(path, 'add', '.gitignore'); c.g(path, 'commit', '-qm', 'ignore cache', env=OLD)
            c.merge(path)
            plan = c.engine.plan(False)
            item = next(i for i in plan['held'] if i['path'] == str(path))
            self.assertEqual(item['code'], 'ignored_content')
            self.assertIn(name, item['remedy'])
            self.assertIn('total 2' if name == 'node_modules/private/.env' else 'total 1', item['remedy'])
            for as_json in (False, True):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False,
                                           apply=False, delivered=True, lanes=None, json=as_json)
                    api.command_gc(args)
                self.assertIn(name, output.getvalue()); self.assertIn('ignored_content', output.getvalue())
            self.retire(plan)
            self.assertEqual(target.read_text(), 'valuable ignored content')

    def test_review6_generated_inventory_is_visible_and_persisted_and_changed_cache_holds(self):
        import py_compile
        c = self.case; path = c.worktree()
        (path / 'source.py').write_text('pass\n')
        c.g(path, 'add', 'source.py'); c.g(path, 'commit', '-qm', 'source', env=OLD)
        py_compile.compile(str(path / 'source.py'))
        package = path / 'node_modules/@scope/package'; package.mkdir(parents=True)
        (package / 'package.json').write_text('{}'); (package / 'index.js').write_text('generated')
        external = c.tmp / 'outside'; external.write_text('never follow or delete')
        (package / 'external').symlink_to(external)
        c.merge(path)
        plan = c.engine.plan(False); inventory = c.candidate(path, plan)['ignored_inventory']
        self.assertEqual({i['path'] for i in inventory}, {'__pycache__', 'node_modules'})
        for entry in inventory:
            self.assertGreater(entry['files'], 0); self.assertGreater(entry['bytes'], 0)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            args = SimpleNamespace(repo=str(c.repo), manifest=None, personal=None, fetch=False,
                                   apply=False, delivered=True, lanes=None, json=False)
            api.command_gc(args)
        self.assertIn('cache node_modules:', output.getvalue())
        def change(stage):
            if stage == 'delivered_after_move':
                intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                (Path(intent['destination']) / 'node_modules/@scope/package/index.js').write_text('new generated bytes')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=change):
            result = self.retire(plan)
        self.assertEqual(result['retired'], []); self.assertEqual(result['failures'][0]['code'], 'ignored_inventory_changed', result)
        self.assertEqual((package / 'index.js').read_text(), 'new generated bytes')
        result = self.retire()
        self.assertEqual(len(result['retired']), 1)
        terminal = result['retired'][0]
        self.assertEqual({i['path'] for i in terminal['ignored_inventory']}, {'__pycache__', 'node_modules'})
        self.assertEqual(external.read_text(), 'never follow or delete')

    def test_review6_submodule_side_branch_reflog_and_deinitialized_data_survive(self):
        c = self.case; path = c.worktree(); child = c.submodule(path)
        head = c.g(child, 'rev-parse', 'HEAD')
        commit = c.g(child, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                     'commit-tree', head + '^{tree}', '-p', head, '-m', 'private draft')
        c.g(child, 'update-ref', '--create-reflog', 'refs/heads/experiment', commit)
        c.g(child, 'update-ref', 'refs/heads/experiment', head)
        c.merge(path)
        c.assert_hold(path, 'submodule_recovery_required')
        self.retire(); self.assertEqual(c.g(child, 'rev-parse', 'experiment@{1}'), commit)
        admin = Path(c.g(child, 'rev-parse', '--absolute-git-dir'))
        c.g(path, 'submodule', 'deinit', '-f', 'module')
        c.assert_hold(path, 'submodule_recovery_required'); self.retire()
        self.assertTrue((admin / 'logs/refs/heads/experiment').exists())

    def test_review6_worktree_configuration_is_preserved(self):
        c = self.case; path = c.worktree(); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        (admin / 'config.worktree').write_text('[custom]\n\tvalue = private\n')
        c.assert_hold(path, 'worktree_configuration'); self.retire()
        self.assertTrue((admin / 'config.worktree').exists())

    def test_review6_unique_pseudoref_and_orphan_ref_log_hold(self):
        c = self.case; path = c.worktree(); c.merge(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        head = c.g(path, 'rev-parse', 'HEAD')
        draft = c.g(path, 'commit-tree', head + '^{tree}', '-p', head, '-m', 'private draft')
        for name in ('ORIG_HEAD', 'FETCH_HEAD'):
            (admin / name).write_text(draft + '\n')
            c.assert_hold(path, 'worktree_pseudoref')
            (admin / name).unlink()
        c.g(path, 'read-tree', '--empty')
        tree = c.g(path, 'write-tree')
        c.g(path, 'read-tree', 'HEAD')
        (admin / 'AUTO_MERGE').write_text(tree + '\n')
        c.assert_hold(path, 'worktree_pseudoref')
        (admin / 'AUTO_MERGE').unlink()
        logs = admin / 'logs/refs/worktree'
        logs.mkdir(parents=True)
        (logs / 'private').write_text('private reflog without a live ref')
        c.assert_hold(path, 'worktree_refs')

    def test_review6_exact_git_boundary_writes_survive_original_path_and_open_directory(self):
        for through_handle in (False, True):
            for kind in ('ignored', 'tracked', 'staged', 'untracked', 'detached', 'attached'):
                with self.subTest(handle=through_handle, kind=kind):
                    c = fixtures.DeliveredTest(); c.setUp()
                    try:
                        path = c.worktree(); c.merge(path); plan = c.engine.plan(False)
                        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
                        acted = False; late_commit = None; real = c.engine.rename_retirement_folder
                        def mutate(source, destination):
                            nonlocal acted, late_commit
                            if not acted and Path(source) == path:
                                acted = True
                                result = real(source, destination) if through_handle else None
                                location = Path('/proc/self/fd') / str(fd) if through_handle else path
                                name = 'late.secret' if kind == 'ignored' else 'feature' if kind == 'tracked' else 'late'
                                with open(location / name, 'w') as stream: stream.write('precious late work')
                                if kind in ('staged', 'detached', 'attached'):
                                    if kind == 'detached': c.g(location, 'checkout', '-q', '--detach', env=OLD)
                                    c.g(location, 'add', name)
                                    if kind != 'staged':
                                        c.g(location, 'commit', '-qm', 'late commit', env=OLD)
                                        late_commit = c.g(location, 'rev-parse', 'HEAD')
                                return result if through_handle else real(source, destination)
                            return real(source, destination)
                        try:
                            with mock.patch.object(c.engine, 'rename_retirement_folder', side_effect=mutate):
                                result = c.engine.retire_delivered_worktrees(plan, fetch=False)
                        finally: os.close(fd)
                        self.assertTrue(acted); self.assertEqual(result['retired'], []); self.assertTrue(result['failures'])
                        self.assertTrue(path.exists()); self.assertIn(str(path), result['failures'][0]['remedy'])
                        name = 'late.secret' if kind == 'ignored' else 'feature' if kind == 'tracked' else 'late'
                        self.assertEqual((path / name).read_text(), 'precious late work')
                        if late_commit: self.assertEqual(c.g(path, 'rev-parse', 'HEAD'), late_commit)
                    finally: c.doCleanups()

    def test_review6_move_interruptions_restore_only_on_explicit_apply_and_report_aliases(self):
        for stage in ('before_move', 'after_rename', 'after_move', 'during_moved_checks', 'before_moved_remove', 'after_moved_unlock'):
            with self.subTest(stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(); c.merge(path); c.lane(path)
                    def stop(name):
                        if name == 'delivered_' + stage: raise RuntimeError('interrupted')
                    with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
                        with self.assertRaises(RuntimeError): c.engine.retire_delivered_worktrees(c.engine.plan(False), fetch=False)
                    plan = c.engine.plan(False)
                    if stage == 'before_move':
                        self.assertTrue(path.exists())
                    else:
                        intent = plan['moved_pending'][0]; destination = Path(intent['destination'])
                        self.assertTrue(destination.exists()); self.assertFalse(path.exists())
                        c.engine.retire_delivered_worktrees(plan, fetch=False, recover_moved=False)
                        self.assertTrue(destination.exists()); self.assertFalse(path.exists())
                        diagnostics = api.governed_worktree_diagnostics(c.repo, c.manifest, c.manifest_path)['lanes']
                        entry = next(i for i in diagnostics if i['path'] == str(path))
                        self.assertEqual(entry['code'], 'retirement_moved')
                        self.assertIn(str(destination), entry['remedy'])
                        c.engine.retire_delivered_worktrees(plan, fetch=False)
                        self.assertTrue(path.exists()); self.assertFalse(destination.exists())
                    result = c.engine.retire_delivered_worktrees(c.engine.plan(False), fetch=False)
                    self.assertEqual(len(result['retired']), 1)
                finally: c.doCleanups()

    def test_review6_half_moved_git_registration_is_recoverable(self):
        c = self.case; path = c.worktree(); c.merge(path); plan = c.engine.plan(False)
        def half_move(source, destination):
            os.rename(source, destination)
            raise RuntimeError('Git stopped between rename and registration')
        with mock.patch.object(c.engine, 'rename_retirement_folder', side_effect=half_move):
            with self.assertRaises(RuntimeError): self.retire(plan)
        plan = c.engine.plan(False); intent = plan['moved_pending'][0]
        result = self.retire(c.engine.plan(False))
        self.assertEqual(result['failures'][0]['code'], 'retirement_restored')
        self.assertTrue(path.exists()); self.assertEqual(c.g(path, 'rev-parse', 'HEAD'), intent['head'])

    def test_review6_original_reappears_both_locations_survive_and_are_reported(self):
        c = self.case; path = c.worktree(); c.merge(path)
        def reappear(stage):
            if stage == 'delivered_before_moved_remove':
                path.mkdir(); (path / 'late.secret').write_text('new original folder')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=reappear): result = self.retire()
        self.assertEqual(result['failures'][0]['code'], 'retirement_moved')
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        self.assertTrue(Path(intent['destination']).exists())
        self.assertEqual((path / 'late.secret').read_text(), 'new original folder')
        self.assertIn(intent['destination'], result['failures'][0]['remedy'])
        self.retire(c.engine.plan(False))
        self.assertTrue(Path(intent['destination']).exists())
        self.assertEqual((path / 'late.secret').read_text(), 'new original folder')

    def test_review6_foreign_lock_at_move_and_cross_device_destination_hold(self):
        c = self.case; path = c.worktree(); c.merge(path)
        def foreign(stage):
            if stage == 'delivered_before_move':
                admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
                (admin / 'locked').write_text('foreign\n')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=foreign): result = self.retire()
        self.assertEqual(result['retired'], []); self.assertTrue(path.exists())
        self.assertIn('locked foreign', c.g(c.repo, 'worktree', 'list', '--porcelain'))
        c.g(c.repo, 'worktree', 'unlock', str(path))
        def other_device(source, destination):
            raise OSError(18, 'Invalid cross-device link')
        with mock.patch.object(c.engine, 'rename_retirement_folder', side_effect=other_device): result = self.retire()
        self.assertEqual(result['retired'], []); self.assertTrue(path.exists())


    def test_review6_prune_keeps_late_detached_reflog_at_every_retained_checkpoint(self):
        stages = ('after_lock', 'before_move', 'after_rename', 'after_move',
                  'during_moved_checks', 'before_moved_remove', 'after_moved_unlock')
        for stage in stages:
            with self.subTest(stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(detached=True); c.merge(path)
                    late = None; location = None
                    def interrupt(name):
                        nonlocal late, location
                        if name != 'delivered_' + stage: return
                        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                        location = Path(intent['destination']) if Path(intent['destination']).exists() else path
                        if name == 'delivered_after_rename':
                            # Native registration still points at the old name.
                            # Use the operation's own admin, as a pre-open writer does.
                            head = c.g(c.repo, '--git-dir=' + intent['admin'], 'rev-parse', 'HEAD')
                            late = c.g(c.repo, 'commit-tree', head + '^{tree}', '-p', head, '-m', 'late draft')
                            c.g(c.repo, '--git-dir=' + intent['admin'], 'update-ref', '--no-deref', 'HEAD', late)
                        else:
                            c.g(location, 'checkout', '-q', '--detach', env=OLD)
                            (location / 'late').write_text('late detached content')
                            c.g(location, 'add', 'late'); c.g(location, 'commit', '-qm', 'late draft', env=OLD)
                            late = c.g(location, 'rev-parse', 'HEAD')
                        c.g(c.repo, 'worktree', 'prune', '--expire=now')
                        self.assertTrue(Path(intent['admin']).is_dir())
                        observed = c.g(c.repo, '--git-dir=' + intent['admin'], 'reflog', 'show', '--format=%H', 'HEAD')
                        self.assertIn(late, observed.splitlines())
                        raise RuntimeError('pruned while interrupted')
                    with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=interrupt):
                        with self.assertRaises(RuntimeError): c.engine.retire_delivered_worktrees(c.engine.plan(False), fetch=False)
                    plan = c.engine.plan(False)
                    c.engine.retire_delivered_worktrees(plan, fetch=False)
                    self.assertTrue(path.exists())
                    self.assertEqual(c.g(path, 'rev-parse', 'HEAD'), late)
                    self.assertIn(late, c.g(path, 'reflog', 'show', '--format=%H', 'HEAD').splitlines())
                finally: c.doCleanups()

    def test_review6_inaccessible_moved_path_is_reported_from_retained_administration(self):
        c = self.case; path = c.worktree(); c.merge(path)
        def stop(stage):
            if stage == 'delivered_after_move': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.retire()
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        real = os.path.lexists
        def inaccessible(name):
            return False if str(name) == intent['destination'] else real(name)
        with mock.patch.object(os.path, 'lexists', side_effect=inaccessible):
            plan = c.engine.plan(False)
            self.assertEqual(len(plan['moved_pending']), 1)
            item = next(i for i in plan['held'] if i['path'] == str(path))
            self.assertIn(intent['destination'], item['remedy'])
            self.assertIn(str(path), item['remedy'])
        self.assertTrue(Path(intent['destination']).exists())

    def test_review6_unrelated_release_uses_the_explicit_manifest_for_moved_intents(self):
        c = self.case; path = c.worktree(); c.merge(path); lane = c.lane(path)
        def stop(stage):
            if stage == 'delivered_after_moved_unlock': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.retire()
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        ledger = c.engine.service.ledger
        real = ledger.load_ledger_events
        def explicit(root, manifest_path=None):
            return real(root, manifest_path) if manifest_path == c.manifest_path else []
        with mock.patch.object(ledger, 'load_ledger_events', side_effect=explicit):
            released, status = c.engine.service.reap_governed_worktree_lane(c.manifest, lane, manifest_path=c.manifest_path)
        self.assertFalse(released)
        self.assertEqual(status['code'], 'retirement_moved')
        self.assertTrue(Path(intent['destination']).exists())

    def test_review6_relative_git_pointer_repairs_or_returns_unchanged(self):
        c = self.case; path = c.worktree(); c.merge(path)
        admin = c.g(path, 'rev-parse', '--absolute-git-dir')
        pointer = path / '.git'
        pointer.write_text('gitdir: ' + os.path.relpath(admin, path) + '\n')
        original = pointer.read_bytes()
        result = self.retire()
        if result['retired']:
            self.assertFalse(path.exists())
        else:
            self.assertTrue(path.exists(), result)
            self.assertEqual(pointer.read_bytes(), original)
            self.assertEqual(c.g(path, 'rev-parse', '--absolute-git-dir'), admin)
            self.assertIn(str(path), result['failures'][0]['remedy'])

    def test_review6_missing_admin_never_rebuilds_or_deletes_the_moved_folder(self):
        import shutil
        c = self.case; path = c.worktree(); c.merge(path)
        def stop(stage):
            if stage == 'delivered_after_rename': raise RuntimeError('interrupted')
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=stop):
            with self.assertRaises(RuntimeError): self.retire()
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        shutil.rmtree(intent['admin'])  # Only this disposable fixture's administration.
        destination = Path(intent['destination']); before = (destination / 'feature').read_bytes()
        result = self.retire()
        self.assertEqual(result['retired'], []); self.assertFalse(Path(intent['admin']).exists())
        self.assertEqual((destination / 'feature').read_bytes(), before)
        self.assertIn('administration', result['failures'][0]['remedy'])
        self.assertIn(str(destination), result['failures'][0]['remedy'])

    def test_review6_reappeared_empty_original_is_not_replaced_at_rollback_syscall(self):
        c = self.case; path = c.worktree(); c.merge(path)
        real = retirement.rename_retirement_new
        created = None
        def collision(source_fd, source, destination_fd, destination):
            nonlocal created
            if destination == path.name and os.readlink('/proc/self/fd/' + str(destination_fd)) == str(path.parent):
                path.mkdir(); created = path.stat().st_ino
            return real(source_fd, source, destination_fd, destination)
        def changed(stage):
            if stage == 'delivered_after_move':
                intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                (Path(intent['destination']) / 'feature').write_text('late work')
        with mock.patch.object(retirement, 'rename_retirement_new', side_effect=collision), \
             mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=changed):
            result = self.retire()
        self.assertIsNotNone(created)
        self.assertEqual(path.stat().st_ino, created)
        self.assertEqual(result['retired'], [])
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        self.assertEqual((Path(intent['destination']) / 'feature').read_text(), 'late work')
        self.assertIn(str(path), result['failures'][0]['remedy'])
        self.assertIn(intent['destination'], result['failures'][0]['remedy'])

    def test_review6_foreign_lock_after_own_unlock_is_not_overridden(self):
        c = self.case; path = c.worktree(); c.merge(path)
        def foreign(stage):
            if stage == 'delivered_after_moved_unlock':
                intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                c.g(c.repo, 'worktree', 'lock', '--reason', 'foreign', intent['destination'])
        with mock.patch.object(api, 'governed_worktree_cleanup_checkpoint', side_effect=foreign): result = self.retire()
        self.assertEqual(result['retired'], [])
        intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
        self.assertTrue(Path(intent['destination']).is_dir())
        self.assertIn('locked foreign', c.g(c.repo, 'worktree', 'list', '--porcelain'))

    def test_review6_package_layouts_templates_and_orphan_bytecode(self):
        import py_compile
        from syncwheel_delivered_inventory import ignored_inventory
        c = self.case; path = c.worktree()
        (path / '.gitignore').write_text((path / '.gitignore').read_text() + '.pytest_cache/\n.mypy_cache/\n.ruff_cache/\n')
        c.g(path, 'add', '.gitignore'); c.g(path, 'commit', '-qm', 'tool caches', env=OLD)
        (path / 'node_modules').mkdir()
        empty, failure = ignored_inventory(path, retirement.git)
        self.assertIsNone(failure)
        self.assertEqual([(i['path'], i['files'], i['bytes']) for i in empty], [('node_modules', 0, 0)])
        for name in ('node_modules/pkg', 'node_modules/@scope/pkg', 'node_modules/.pnpm/pkg@1/node_modules/pkg'):
            package = path / name; package.mkdir(parents=True)
            (package / 'package.json').write_text('{}'); (package / '.env.example').write_text('TOKEN=example')
        for name in ('.pytest_cache/v/cache/nodeids', '.mypy_cache/3.12/pkg.data.json', '.ruff_cache/0.8.0/1234abcd'):
            file = path / name; file.parent.mkdir(parents=True); file.write_text('[]')
        (path / 'source.py').write_text('pass\n'); c.g(path, 'add', 'source.py'); c.g(path, 'commit', '-qm', 'source', env=OLD)
        py_compile.compile(str(path / 'source.py'), cfile=str(path / 'source.pyc'))
        self.assertIsNone(ignored_inventory(path, retirement.git)[1])
        (path / 'source.pyc').rename(path / 'orphan.pyc')
        self.assertEqual(ignored_inventory(path, retirement.git)[1]['code'], 'ignored_content')
        (path / 'orphan.pyc').unlink()
        for name in ('node_modules/loose.txt', 'node_modules/no-package/notes.txt', '.pytest_cache/notes.txt', '.mypy_cache/3.12/notes.txt', '.ruff_cache/0.8.0/notes.txt'):
            file = path / name; file.parent.mkdir(parents=True, exist_ok=True); file.write_text('private notes')
            self.assertIn(name, ignored_inventory(path, retirement.git)[1]['remedy'])
            file.unlink()


    def test_review6_sigkill_at_move_boundaries_keeps_lock_and_reflog_during_prune(self):
        code = """
import json, os, signal, sys
from pathlib import Path
import syncwheel as api
import syncwheel_delivered as retirement
retirement.require_no_visible_lane_users = lambda path: {'code': None}
retirement.inspect_retirement_users = lambda paths: {str(path): {'code': None} for path in paths}
root, stage = Path(sys.argv[1]), sys.argv[2]
def crash(name):
    if name == 'delivered_' + stage: os.kill(os.getpid(), signal.SIGKILL)
api.governed_worktree_cleanup_checkpoint = crash
manifest = root / '.syncwheel/manifest.json'
engine = retirement.DeliveredWorktrees(api, root, json.loads(manifest.read_text()), manifest)
engine.retire_delivered_worktrees(engine.plan(False), fetch=False)
"""
        import sys
        for stage in ('before_move', 'after_rename', 'after_move', 'during_moved_checks', 'before_moved_remove', 'after_moved_unlock'):
            with self.subTest(stage=stage):
                c = fixtures.DeliveredTest(); c.setUp()
                try:
                    path = c.worktree(detached=True); c.merge(path)
                    child = subprocess.run([sys.executable, '-c', code, str(c.repo), stage], cwd=c.tmp,
                                           capture_output=True, text=True, timeout=60,
                                           env={**os.environ, 'PYTHONPATH': str(Path(api.__file__).parent)})
                    self.assertEqual(child.returncode, -9, child.stderr)
                    intent = next(iter(c.engine.pending(api.load_ledger_events(c.repo, c.manifest_path)).values()))
                    admin = intent['admin']
                    head = c.g(c.repo, '--git-dir=' + admin, 'rev-parse', 'HEAD')
                    late = c.g(c.repo, 'commit-tree', head + '^{tree}', '-p', head, '-m', 'late draft')
                    c.g(c.repo, '--git-dir=' + admin, 'update-ref', '--no-deref', 'HEAD', late)
                    c.g(c.repo, 'worktree', 'prune', '--expire=now')
                    self.assertTrue(Path(admin).exists())
                    c.engine.retire_delivered_worktrees(c.engine.plan(False), fetch=False)
                    self.assertTrue(path.exists())
                    self.assertIn(late, c.g(path, 'reflog', 'show', '--format=%H', 'HEAD').splitlines())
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
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, str(root.parent), '/workspace')]), {str(root)})
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, str(root / 'child'), '/workspace')]), {str(root)})
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, '/', '/')]), set())
            self.assertEqual(processes.namespace_mount_users([str(root)], host, [(dev, '/', '/host')]), {str(root)})
