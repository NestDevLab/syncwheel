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


    def test_recreated_original_is_preserved(self):
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside()
        path.mkdir(); (path / 'autosave').write_text('new original')
        with self.assertRaises(api.SyncwheelError): c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'autosave').read_text(), 'new original')
        self.assertTrue(Path(operation['destination']).exists())


    def test_missing_folder_with_administration_names_repair(self):
        import shutil
        c = self.case; path = c.worktree(); c.merge(path); c.lane(path)
        admin = Path(c.g(path, 'rev-parse', '--absolute-git-dir'))
        shutil.rmtree(path)
        plan = c.engine.plan(False)
        refusal = next(item for item in plan['held'] if item['path'] == str(path))
        self.assertEqual(refusal['code'], 'registration_present')
        self.assertIn('worktree repair', refusal['remedy']); self.assertTrue(admin.exists())


    def test_new_work_inside_aside_is_retained_and_restored(self):
        c = self.case; path = c.worktree(); c.merge(path); operation = c.aside()
        (Path(operation['destination']) / 'late.secret').write_text('late output')
        c.command_gc('apply', 'delivered')
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'late.secret').read_text(), 'late output')

    def test_lossy_filter_and_hidden_edits_remain_restorable(self):
        c = self.case; path = c.worktree()
        c.g(path, 'config', 'filter.strip.clean', "sed '/^OUTPUT/d'")
        (path / '.gitattributes').write_text('*.nb filter=strip\n')
        (path / 'result.nb').write_text('cell\nOUTPUT expensive\n')
        c.g(path, 'add', '.'); c.g(path, 'commit', '-qm', 'notebook', env=OLD); c.merge(path)
        c.g(path, 'update-index', '--skip-worktree', 'feature')
        (path / 'feature').write_text('hidden work')
        operation = c.aside()
        c.command_gc('apply', 'delivered')
        c.engine.restore_retired(operation['operation'], apply=True)
        self.assertEqual((path / 'feature').read_text(), 'hidden work')
        self.assertEqual((path / 'result.nb').read_text(), 'cell\nOUTPUT expensive\n')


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
