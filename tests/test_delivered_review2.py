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
