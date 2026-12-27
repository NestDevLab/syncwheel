"""Multi-ref repair qualification using isolated coordination fixtures."""

import copy
import json
import io
from types import SimpleNamespace
import subprocess
import unittest
import uuid
from unittest import mock

import test_coordination as fixtures


class MultiRefRepairTest(unittest.TestCase):
    def setUp(self):
        self.coordination = fixtures.ActiveActiveCoordinationTest('runTest')
        self.coordination.setUp()
        self.addCleanup(self.coordination.doCleanups)
        self.addCleanup(self.coordination.tearDown)

    def fixture(self, name='multi-repair', count=2, drift_count=None):
        origin = self.coordination.create_remote(name)
        repo = self.coordination.clone(origin, name)
        self.coordination.init_coordinated(repo)
        stacks = ['selected', 'unrelated'][:count - 1]
        for stack in stacks:
            source = self.coordination.commit_on_branch(repo, 'pr/' + stack, stack + '.txt')
            self.coordination.run_cli(repo, 'stack', 'create', stack, source, '--branch', 'pr/' + stack)
        self.coordination.run_cli(repo, 'int', 'push')
        for stack in stacks:
            self.coordination.run_cli(repo, 'stack', 'push', stack)
        self.coordination.run_cli(repo, 'int', 'push')
        module = self.coordination.load_module()
        manifest, _ = module.load_manifest(repo)
        parent_tip, parent = self.coordination.remote_state(origin)
        refs = ['refs/heads/integration/shared', *['refs/heads/pr/' + stack for stack in stacks]]
        result = dict(origin=origin, repo=repo, module=module, manifest=manifest,
                      parent_tip=parent_tip, parent=parent, refs=refs, observed={})
        for ref in refs[:count if drift_count is None else drift_count]:
            result['observed'][ref] = self.advance(result, ref)
        return result

    def advance(self, fixture, ref, local=True):
        repo = fixture['repo']
        old = fixture['observed'].get(ref, fixture['parent']['managed_refs'][ref])
        tree = self.coordination.git(repo, 'rev-parse', old + '^{tree}').stdout.strip()
        tip = self.coordination.git(repo, 'commit-tree', tree, '-p', old, '-m', 'test: reviewed ref advance').stdout.strip()
        self.coordination.git(repo, 'push', '--no-verify', 'origin', tip + ':' + ref)
        if local:
            self.coordination.git(repo, 'update-ref', ref, tip, old)
        return tip

    def plan(self, fixture, refs=None, backend='fast-forward-state-cas'):
        return fixture['module'].coordination_repair_plan(
            fixture['repo'], fixture['manifest'], refs or fixture['refs'], backend,
        )[0]

    def local_state(self, fixture):
        repo = fixture['repo']
        profile = repo / '.syncwheel/profile.local.json'
        return (self.coordination.git(repo, 'for-each-ref', '--format=%(refname) %(objectname)', 'refs/heads').stdout,
                (repo / '.git/index').read_bytes(), (repo / '.syncwheel/manifest.json').read_bytes(),
                profile.read_bytes() if profile.exists() else None)

    def test_multi_ref_repair_joint_state_child_and_following_real_stack_push(self):
        fixture = self.fixture(count=3, drift_count=2)
        module, repo, refs = fixture['module'], fixture['repo'], fixture['refs'][:2]
        for ref in refs:
            with self.assertRaisesRegex(module.SyncwheelError, 'drifted managed refs') as error:
                self.plan(fixture, [ref])
            for drifted in refs:
                self.assertIn(drifted, str(error.exception))
        arguments = ['coordination', 'repair', '--freeze-backend', 'fast-forward-state-cas']
        for ref in reversed(refs):
            arguments += ['--ref', ref]
        plan = json.loads(self.coordination.run_cli(repo, *arguments).stdout)
        self.assertEqual(plan['schemaVersion'], 2)
        self.assertEqual(plan['repairedRefs'], sorted(refs))
        self.assertNotIn('repairedRef', plan)
        pushes = []
        push = module.run_authorized_push
        def capture(*args, **kwargs):
            pushes.append(args[3])
            return push(*args, **kwargs)
        with mock.patch.object(module, 'run_authorized_push', side_effect=capture):
            result = module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        self.assertEqual(pushes, [[plan['stateRef']]])
        tip, child = self.coordination.remote_state(fixture['origin'])
        self.assertEqual(tip, result['state_tip'])
        self.assertEqual(self.coordination.git(repo, 'rev-list', '--parents', '-n', '1', tip).stdout.split()[1:], [fixture['parent_tip']])
        expected = dict(fixture['parent']['managed_refs'])
        expected.update(fixture['observed'])
        self.assertEqual(child['managed_refs'], expected)
        self.assertEqual(child['changed_refs'], {})
        self.assertEqual(child['publication_scope'], 'repair-evidence-set:v2')
        self.assertEqual(child['repair_evidence'], module.coordination_multi_repair_evidence(plan))
        changed = {'publication_id', 'parent_state', 'created_at', 'syncwheel_version', 'installation_id',
                   'managed_refs', 'changed_refs', 'publication_scope', 'repair_evidence'}
        for key in set(child) | set(fixture['parent']):
            if key not in changed:
                self.assertEqual(child.get(key), fixture['parent'].get(key), key)
        self.assertEqual(self.coordination.git(repo, 'rev-list', '--count', fixture['parent_tip'] + '..' + tip).stdout.strip(), '1')
        self.coordination.run_cli(repo, 'stack', 'push', 'selected', '--dry-run')
        self.coordination.run_cli(repo, 'stack', 'push', 'selected')
        published_tip, published = self.coordination.remote_state(fixture['origin'])
        self.assertNotEqual(published_tip, tip)
        self.assertEqual(published['publication_scope'], 'stack:selected')
        self.assertNotIn('repair_evidence', published)
        self.assertEqual(module.pending_coordination_publications(repo, repo / '.syncwheel/manifest.json'), [])

    def test_multi_ref_repair_non_fast_forward_leaves_state_refs_and_local_state_unchanged(self):
        fixture = self.fixture()
        module, repo, ref = fixture['module'], fixture['repo'], fixture['refs'][-1]
        tree = self.coordination.git(repo, 'rev-parse', fixture['parent']['managed_refs'][ref] + '^{tree}').stdout.strip()
        tip = self.coordination.git(repo, 'commit-tree', tree, '-m', 'test: unrelated root').stdout.strip()
        self.coordination.git(repo, 'push', '--no-verify', 'origin', '+' + tip + ':' + ref)
        before, remote = self.local_state(fixture), self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout
        with mock.patch.object(module, 'run_authorized_push') as push:
            with self.assertRaisesRegex(module.SyncwheelError, 'not a descendant'):
                self.plan(fixture)
            push.assert_not_called()
        self.assertEqual(self.local_state(fixture), before)
        self.assertEqual(self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout, remote)

    def test_multi_ref_repair_three_drifted_two_named_lists_all_three(self):
        fixture = self.fixture(count=3)
        with self.assertRaisesRegex(fixture['module'].SyncwheelError, 'drifted managed refs') as error:
            self.plan(fixture, fixture['refs'][:2])
        for ref in fixture['refs']:
            self.assertIn(ref, str(error.exception))
        self.assertIn('; name all of them with --ref', str(error.exception))
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], fixture['parent_tip'])

    def test_multi_ref_repair_aligned_duplicates_backends_and_missing_are_refused(self):
        fixture = self.fixture(count=3, drift_count=2)
        module, repo, refs = fixture['module'], fixture['repo'], fixture['refs']
        cases = [(refs, 'fast-forward-state-cas', 'have not drifted'),
                 (refs[:2] + [refs[0]], 'fast-forward-state-cas', 'duplicate')]
        for backend in ('github-lock', 'tree-equivalent-state-cas', 'state-digest-migration',
                        'state-digest-heal', 'missing-ref-create-cas'):
            cases.append((refs[:2], backend, 'multiple refs require'))
        before = self.local_state(fixture)
        for selected, backend, message in cases:
            with self.subTest(backend=backend, selected=selected):
                with self.assertRaisesRegex(module.SyncwheelError, message):
                    self.plan(fixture, selected, backend)
                self.assertEqual(self.local_state(fixture), before)
        self.coordination.git(repo, 'push', '--no-verify', 'origin', ':' + refs[1])
        with self.assertRaisesRegex(module.SyncwheelError, 'missing-ref restore remains single-ref'):
            self.plan(fixture, refs[:2])

    def test_multi_ref_repair_stale_ref_state_and_tampered_proof_refused_without_writes(self):
        for action in ('ref', 'state', 'proof'):
            with self.subTest(action=action):
                fixture = self.fixture('multi-stale-' + action)
                module, repo, refs = fixture['module'], fixture['repo'], fixture['refs']
                plan = self.plan(fixture)
                if action == 'ref':
                    self.advance(fixture, refs[-1], local=False)
                elif action == 'state':
                    child = copy.deepcopy(fixture['parent'])
                    child.update(parent_state=fixture['parent_tip'], publication_id=str(uuid.uuid4()))
                    tip = module.create_coordination_state_commit(repo, child, fixture['parent_tip'])
                    self.coordination.git(repo, 'push', '--no-verify', 'origin', tip + ':' + plan['stateRef'])
                else:
                    plan['refProofs'][refs[-1]]['expectedRemoteTree'] = 'f' * 40
                    plan['planDigest'] = module.canonical_json_digest({k: v for k, v in plan.items() if k != 'planDigest'})
                before, remote = self.local_state(fixture), self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout
                with mock.patch.object(module, 'run_authorized_push') as push:
                    with self.assertRaisesRegex(module.SyncwheelError, 'reviewed plan drifted'):
                        module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                    push.assert_not_called()
                self.assertEqual(self.local_state(fixture), before)
                self.assertEqual(self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout, remote)

    def test_multi_ref_repair_validates_evidence_and_allows_later_scalar_repair(self):
        fixture = self.fixture()
        module, repo, refs = fixture['module'], fixture['repo'], fixture['refs']
        module.apply_coordination_repair_plan(repo, fixture['manifest'], self.plan(fixture))
        _tip, child = self.coordination.remote_state(fixture['origin'])
        for tamper in ('tip', 'count', 'refs'):
            changed = copy.deepcopy(child)
            if tamper == 'tip':
                changed['repair_evidence']['refs'][refs[0]]['observedTip'] = 'e' * 40
            elif tamper == 'count':
                changed['repair_evidence']['refs'][refs[0]]['advanceCommitCount'] = True
            else:
                del changed['repair_evidence']['refs'][refs[0]]
            with self.subTest(tamper=tamper), self.assertRaises(module.SyncwheelError):
                module.validate_coordination_state(changed)
        # A subsequent scalar repair replaces the set evidence with the legacy shape.
        self.advance(fixture, refs[0], local=False)
        scalar = self.plan(fixture, [refs[0]])
        module.apply_coordination_repair_plan(repo, fixture['manifest'], scalar)
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[1]['repair_evidence']['schemaVersion'], 1)

    def test_multi_ref_repair_evidence_is_inert_outside_its_publication_scope(self):
        fixture = self.fixture('inert-history')
        module, repo = fixture['module'], fixture['repo']
        module.apply_coordination_repair_plan(repo, fixture['manifest'], self.plan(fixture))
        _tip, child = self.coordination.remote_state(fixture['origin'])
        for scope in ('claims-backfill', 'stack:selected', 'repair-evidence:scalar', '', None):
            historical = copy.deepcopy(child)
            historical['publication_scope'] = scope
            historical['repair_evidence'] = {'schemaVersion': 2, 'refs': 'inert historical data'}
            with self.subTest(scope=scope):
                self.assertIs(module.validate_coordination_state(historical), historical)
        child['repair_evidence'] = {'schemaVersion': 2, 'refs': 'invalid active proof'}
        with self.assertRaises(module.SyncwheelError):
            module.validate_coordination_state(child)

    def legacy_backfill_child(self, fixture):
        """Model the 0.53.22 writer's copy-parent behaviour without running it."""
        module, repo = fixture['module'], fixture['repo']
        parent_tip, parent = self.coordination.remote_state(fixture['origin'])
        source_ref = fixture['refs'][-1]
        claim_ref = module.coordination_claim_ref(source_ref)
        self.coordination.git(repo, 'push', '--no-verify', 'origin', ':' + claim_ref)
        token = str(uuid.uuid4())
        with mock.patch.object(module, 'VERSION', '0.53.22'):
            claim = module.create_coordination_claim_commit(
                repo, source_ref, 'default', token, None, publication_scope='claims-backfill',
            )
        child = copy.deepcopy(parent)
        child.update(publication_id=str(uuid.uuid4()), parent_state=parent_tip,
                     created_at=module.iso_utc_now(), syncwheel_version='0.53.22',
                     installation_id='legacy-fixture', changed_refs={},
                     publication_scope='claims-backfill', operation_token=token)
        child['claims'][source_ref] = claim
        self.assertEqual(child['repair_evidence'], parent['repair_evidence'])
        tip = module.create_coordination_state_commit(repo, child, parent_tip)
        state_ref = module.coordination_state_ref(module.coordination_config(fixture['manifest']))
        self.coordination.git(repo, 'push', '--no-verify', '--atomic',
                 '--force-with-lease=' + state_ref + ':' + parent_tip,
                 '--force-with-lease=' + claim_ref + ':', 'origin',
                 claim + ':' + claim_ref, tip + ':' + state_ref)
        return tip, child

    def test_multi_ref_repair_legacy_backfill_child_allows_publication_and_scalar_repair(self):
        for action in ('publish', 'repair'):
            with self.subTest(action=action):
                fixture = self.fixture('legacy-history-' + action)
                module, repo = fixture['module'], fixture['repo']
                module.apply_coordination_repair_plan(repo, fixture['manifest'], self.plan(fixture))
                legacy_tip, legacy = self.legacy_backfill_child(fixture)
                config = module.coordination_config(fixture['manifest'])
                observed = module.read_remote_coordination_state(repo, config, fetch=True)
                self.assertEqual(observed['tip'], legacy_tip)
                self.assertEqual(observed['state'], legacy)
                if action == 'publish':
                    self.coordination.run_cli(repo, 'stack', 'push', 'selected')
                    tip, published = self.coordination.remote_state(fixture['origin'])
                    self.assertNotEqual(tip, legacy_tip)
                    self.assertEqual(published['publication_scope'], 'stack:selected')
                    self.assertNotIn('repair_evidence', published)
                else:
                    ref = fixture['refs'][0]
                    self.advance(fixture, ref, local=False)
                    plan = self.plan(fixture, [ref])
                    self.assertEqual(plan['expectedRecordedTip'], legacy['managed_refs'][ref])
                    self.assertNotEqual(plan['expectedRecordedTip'], legacy['repair_evidence']['refs'][ref]['recordedTip'])
                    module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                    _tip, repaired = self.coordination.remote_state(fixture['origin'])
                    self.assertEqual(repaired['repair_evidence']['schemaVersion'], 1)
                    self.assertEqual(repaired['parent_state'], legacy_tip)
                self.assertEqual(module.coordination_state_from_commit(repo, legacy_tip), legacy)

    def test_multi_ref_repair_preserves_digest_then_migrates_or_heals_separately(self):
        for backend in ('state-digest-migration', 'state-digest-heal'):
            with self.subTest(backend=backend):
                fixture = self.fixture('multi-' + backend)
                module, repo = fixture['module'], fixture['repo']
                parent = copy.deepcopy(fixture['parent'])
                digest = (self.coordination.legacy_state_manifest_digest(repo, parent)
                          if backend == 'state-digest-migration' else '0' * 64)
                parent.update(manifest_digest=digest, parent_state=fixture['parent_tip'], publication_id=str(uuid.uuid4()))
                state_tip = module.create_coordination_state_commit(repo, parent, fixture['parent_tip'])
                config = module.coordination_config(fixture['manifest'])
                self.coordination.git(repo, 'push', '--no-verify', 'origin', state_tip + ':' + module.coordination_state_ref(config))
                plan = self.plan(fixture)
                self.assertNotIn('expectedManifestDigest', plan)
                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                repair_tip, repaired = self.coordination.remote_state(fixture['origin'])
                self.assertEqual(repaired['manifest_digest'], digest)
                self.assertEqual(repaired['parent_state'], state_tip)
                scalar = self.plan(fixture, [fixture['refs'][0]], backend)
                self.assertEqual(scalar['schemaVersion'], 1)
                module.apply_coordination_repair_plan(repo, fixture['manifest'], scalar)
                _tip, healed = self.coordination.remote_state(fixture['origin'])
                self.assertEqual(healed['manifest_digest'], scalar['expectedManifestDigest'])
                self.assertEqual(healed['parent_state'], repair_tip)
                self.assertEqual(healed['managed_refs'], repaired['managed_refs'])
                self.assertEqual(healed['manifest'], repaired['manifest'])

    def test_multi_ref_repair_keeps_distinct_per_ref_trees_counts_and_interval_digests(self):
        fixture = self.coordination.prepare_fast_forward_repair('multi-distinct-proofs', peer='published')
        module, repo, peer = fixture['module'], fixture['repo'], fixture['peer_ref']
        recorded = fixture['parent']['managed_refs'][peer]
        tree = self.coordination.git(repo, 'rev-parse', recorded + '^{tree}').stdout.strip()
        tip = self.coordination.git(repo, 'commit-tree', tree, '-p', recorded, '-m', 'test: peer advance').stdout.strip()
        self.coordination.git(repo, 'push', '--no-verify', 'origin', tip + ':' + peer)
        plan, _ = module.coordination_repair_plan(repo, fixture['manifest'], [fixture['ref'], peer], 'fast-forward-state-cas')
        first, second = plan['refProofs'][fixture['ref']], plan['refProofs'][peer]
        self.assertNotEqual(first['expectedRecordedTree'], first['expectedRemoteTree'])
        self.assertEqual(first['expectedAdvanceCommitCount'], 2)
        self.assertEqual(second['expectedAdvanceCommitCount'], 1)
        self.assertNotEqual(first['expectedAdvanceCommitsDigest'], second['expectedAdvanceCommitsDigest'])
        module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        evidence = self.coordination.remote_state(fixture['origin'])[1]['repair_evidence']['refs']
        for ref, proof in plan['refProofs'].items():
            self.assertEqual(evidence[ref]['advanceCommitsDigest'], proof['expectedAdvanceCommitsDigest'])
            self.assertEqual(evidence[ref]['observedTree'], proof['expectedRemoteTree'])

    def test_single_ref_repair_keeps_legacy_plan_and_evidence_shape(self):
        fixture = self.coordination.prepare_fast_forward_repair('legacy-plan-compatible')
        module, repo, plan = fixture['module'], fixture['repo'], fixture['plan']
        self.assertEqual(set(plan), {
            'schemaVersion', 'operation', 'coordinationId', 'remote', 'stateRef', 'expectedStateTip',
            'repairedRef', 'expectedRecordedTip', 'expectedRemoteTip', 'guardedRefs', 'localManifestDigest',
            'status', 'precondition', 'freezeBackend', 'repairClass', 'expectedRecordedTree',
            'expectedRemoteTree', 'expectedAdvanceCommits', 'expectedAdvanceCommitCount',
            'expectedAdvanceCommitsDigest', 'proof', 'planDigest',
        })
        self.assertEqual(plan['schemaVersion'], 1)
        path = self.coordination.tmp / 'reviewed-scalar-plan.json'
        path.write_text(json.dumps(plan))
        self.coordination.run_cli(repo, 'coordination', 'repair', '--ref', plan['repairedRef'],
                     '--freeze-backend', 'fast-forward-state-cas', '--apply', '--plan-file', str(path))
        _tip, child = self.coordination.remote_state(fixture['origin'])
        self.assertEqual(child['publication_scope'], 'repair-evidence:' + plan['repairedRef'])
        self.assertEqual(set(child['repair_evidence']), {
            'schemaVersion', 'planDigest', 'proof', 'ref', 'recordedTip', 'observedTip',
            'recordedTree', 'observedTree', 'advanceCommitCount', 'advanceCommitsDigest',
        })
        self.assertEqual(child['repair_evidence']['schemaVersion'], 1)

    def test_multi_ref_repair_guards_refs_before_cas_and_after_publication(self):
        for phase in ('before', 'after'):
            with self.subTest(phase=phase):
                fixture = self.fixture('multi-guard-' + phase)
                module, repo = fixture['module'], fixture['repo']
                plan = self.plan(fixture)
                test = self
                class ConcurrentBackend(module.FastForwardStateCasCoordinationRepairBackend):
                    def apply(self, **kwargs):
                        if phase == 'before':
                            test.advance(fixture, fixture['refs'][-1], local=False)
                        result = super().apply(**kwargs)
                        if phase == 'after':
                            test.advance(fixture, fixture['refs'][-1], local=False)
                        return result
                message = ('guarded refs drifted' if phase == 'before' else
                           'coordination repair was recorded; post-push verification found guarded refs differing from the reviewed tips')
                with self.assertRaisesRegex(module.SyncwheelError, message) as error:
                    module.apply_coordination_repair_plan(repo, fixture['manifest'], plan, ConcurrentBackend())
                tip, child = self.coordination.remote_state(fixture['origin'])
                if phase == 'before':
                    self.assertEqual(tip, fixture['parent_tip'])
                else:
                    self.assert_recovery_message(error.exception, tip)
                    self.assertEqual(child['parent_state'], fixture['parent_tip'])
                    for ref, observed in fixture['observed'].items():
                        self.assertEqual(child['managed_refs'][ref], observed)

    def test_repair_guarded_ref_moves_between_last_check_and_push(self):
        for path in ('multi', 'scalar', 'missing'):
            with self.subTest(path=path):
                name = 'check-to-push-' + path
                if path == 'missing':
                    fixture, plan = self.landed_repair_case(name, True)
                else:
                    fixture = self.fixture(name, drift_count=1 if path == 'scalar' else 2)
                    plan = self.plan(fixture, fixture['refs'][:1] if path == 'scalar' else None)
                module, repo = fixture['module'], fixture['repo']
                guarded_ref = fixture['refs'][1 if path == 'missing' else 0]
                reviewed_tip = plan['guardedRefs'][guarded_ref]
                push = module.run_authorized_push
                recorded = {}

                def publish(root, command, *args, **kwargs):
                    writer = self.coordination.clone(fixture['origin'], name + '-writer')
                    tree = self.coordination.git(writer, 'rev-parse', reviewed_tip + '^{tree}').stdout.strip()
                    advanced = self.coordination.git(
                        writer, 'commit-tree', tree, '-p', reviewed_tip,
                        '-m', 'test: concurrent guarded ref advance',
                    ).stdout.strip()
                    self.coordination.git(writer, 'push', '--no-verify', 'origin', advanced + ':' + guarded_ref)
                    self.assertEqual(module.remote_ref_tips(repo, 'origin', [guarded_ref, plan['stateRef']]),
                                     {guarded_ref: advanced, plan['stateRef']: fixture['parent_tip']})
                    recorded.update(advanced=advanced, child=command[-1].split(':', 1)[0])
                    result = push(root, command, *args, **kwargs)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    return result

                with mock.patch.object(module, 'run_authorized_push', side_effect=publish):
                    with self.assertRaises(module.SyncwheelError) as caught:
                        module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                recovery = ('run syncwheel handoff, then re-apply the same reviewed plan'
                            if path == 'missing' else 'run syncwheel handoff, then plan again')
                self.assertEqual(str(caught.exception),
                                 'coordination repair was recorded; post-push verification found guarded refs '
                                 'differing from the reviewed tips; child state tip: ' + recorded['child'] + '; ' + recovery)
                self.assertNotIn('after the push', str(caught.exception))
                self.assertNotIn('drifted', str(caught.exception))
                self.assertEqual(module.remote_ref_tips(repo, 'origin', [guarded_ref, plan['stateRef']]),
                                 {guarded_ref: recorded['advanced'], plan['stateRef']: recorded['child']})
                tip, child = self.coordination.remote_state(fixture['origin'])
                self.assertEqual(tip, recorded['child'])
                self.assertEqual(child['managed_refs'][guarded_ref], reviewed_tip)

    def push_rival_state(self, fixture, parent_tip, parent):
        module, repo = fixture['module'], fixture['repo']
        rival = copy.deepcopy(parent)
        rival.update(parent_state=parent_tip, publication_id=str(uuid.uuid4()),
                     publication_scope='fixture-rival', changed_refs={})
        rival.pop('repair_evidence', None)
        tip = module.create_coordination_state_commit(repo, rival, parent_tip)
        state_ref = module.coordination_state_ref(module.coordination_config(fixture['manifest']))
        self.coordination.git(repo, 'push', '--no-verify', 'origin', tip + ':' + state_ref)
        return tip

    def assert_recovery_message(self, error, child_tip, missing=False):
        self.assertIn(child_tip, str(error))
        recovery = ('run syncwheel handoff, then re-apply the same reviewed plan'
                    if missing else 'run syncwheel handoff, then plan again')
        self.assertIn(recovery, str(error))

    def assert_rejection_message(self, error, child_tip):
        self.assertIn('nothing was recorded', str(error))
        self.assertIn('run syncwheel handoff, then plan again', str(error))
        self.assertNotIn('child state tip', str(error))
        self.assertNotIn(child_tip, str(error))

    def test_multi_ref_repair_state_lease_preserves_rival_between_check_and_push(self):
        fixture = self.fixture('last-state-lease')
        module, repo = fixture['module'], fixture['repo']
        plan = self.plan(fixture)
        push = module.run_authorized_push
        recorded = {}
        for confirmed in (False, True):
            with self.subTest(confirmed=confirmed):
                def reject(root, command, *args, **kwargs):
                    recorded['child'] = command[-1].split(':', 1)[0]
                    output = ('!\t' + command[-1] + '\t[remote rejected] (fixture policy)\n'
                              if confirmed else '')
                    return subprocess.CompletedProcess(command, 1, output, 'fixture push failed')
                with mock.patch.object(module, 'run_authorized_push', side_effect=reject):
                    with self.assertRaises(module.SyncwheelError) as error:
                        module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                if confirmed:
                    self.assertIn('state CAS was rejected without mutation', str(error.exception))
                    self.assert_rejection_message(error.exception, recorded['child'])
                else:
                    self.assertIn('outcome is unknown', str(error.exception))
                    self.assert_recovery_message(error.exception, recorded['child'])
                    self.assertNotIn('nothing was recorded', str(error.exception))
                self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], fixture['parent_tip'])

        def race(root, command, *args, **kwargs):
            recorded['child'] = command[-1].split(':', 1)[0]
            recorded['rival'] = self.push_rival_state(fixture, fixture['parent_tip'], fixture['parent'])
            return push(root, command, *args, **kwargs)
        with mock.patch.object(module, 'run_authorized_push', side_effect=race):
            with self.assertRaisesRegex(module.SyncwheelError, 'another writer won') as error:
                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], recorded['rival'])
        self.assertIn('nothing was recorded', str(error.exception))
        self.assertNotIn('unknown', str(error.exception))
        self.assert_rejection_message(error.exception, recorded['child'])

    def landed_repair_case(self, name, missing):
        fixture = self.fixture(name, drift_count=0 if missing else 2)
        if missing:
            self.coordination.git(fixture['repo'], 'push', '--no-verify', 'origin', ':' + fixture['refs'][0])
            plan = self.plan(fixture, fixture['refs'][:1], backend='missing-ref-create-cas')
        else:
            plan = self.plan(fixture)
        return fixture, plan

    def test_repair_landed_push_with_lost_reply_is_repaired(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                fixture, plan = self.landed_repair_case('landed-lost-reply-' + str(missing), missing)
                module, repo = fixture['module'], fixture['repo']
                push = module.run_authorized_push
                recorded = {}
                def lose_reply(root, command, *args, **kwargs):
                    result = push(root, command, *args, **kwargs)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    recorded['child'] = command[-1].split(':', 1)[0]
                    return subprocess.CompletedProcess(command, 1, '', 'fixture connection reset')
                with mock.patch.object(module, 'run_authorized_push', side_effect=lose_reply):
                    result = module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                self.assertEqual(result['status'], 'repaired')
                self.assertEqual(result['state_tip'], recorded['child'])
                self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], recorded['child'])
                if missing:
                    self.assertEqual(module.remote_ref_tips(repo, 'origin', fixture['refs'][:1]),
                                     {fixture['refs'][0]: plan['expectedRecordedTip']})
                    self.assertEqual(module.pending_coordination_publications(
                        repo, repo / '.syncwheel' / 'manifest.json'), [])

    def test_repair_successful_push_to_two_urls_is_repaired(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                fixture, plan = self.landed_repair_case('two-push-urls-' + str(missing), missing)
                module, repo = fixture['module'], fixture['repo']
                second = self.coordination.tmp / ('second-push-url-' + str(missing) + '.git')
                self.coordination.git(self.coordination.tmp, 'clone', '--bare', str(fixture['origin']), str(second))
                for destination in (fixture['origin'], second):
                    self.coordination.git(repo, 'config', '--add', 'remote.origin.pushurl', str(destination))
                result = module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                self.assertEqual(result['status'], 'repaired')
                for destination in (fixture['origin'], second):
                    self.assertEqual(self.coordination.remote_state(destination)[0], result['state_tip'])
                    if missing:
                        self.assertEqual(self.coordination.git(destination, 'rev-parse', fixture['refs'][0]).stdout.strip(),
                                         plan['expectedRecordedTip'])

    def test_repair_exit_zero_does_not_interpret_porcelain(self):
        for missing in (False, True):
            for output in ('', 'fixture unusual output', '!\tfixture:unexpected\t[rejected] (stale info)\n'):
                with self.subTest(missing=missing, output=output):
                    module, backend, kwargs, expected, new = self.repair_push_case(missing)
                    result = subprocess.CompletedProcess([], 0, output, '')
                    module.git.return_value = subprocess.CompletedProcess([], 0, 'fixture-url-a\nfixture-url-b\n', '')
                    with mock.patch.object(module, 'run_authorized_push', return_value=result), \
                            mock.patch.object(module, 'remote_ref_tips') as observe:
                        backend.apply(**kwargs)
                    observe.assert_not_called()
                    module.git.assert_not_called()

    def publish_later_state(self, fixture, parent_tip, state, *, readable=True, sibling=False):
        module = fixture['module']
        writer = self.coordination.clone(fixture['origin'], 'writer-' + uuid.uuid4().hex)
        state_ref = module.coordination_state_ref(module.coordination_config(fixture['manifest']))
        parent = fixture['parent_tip'] if sibling else parent_tip
        if readable:
            later = copy.deepcopy(state)
            later.update(parent_state=parent, publication_id=str(uuid.uuid4()),
                         publication_scope='fixture-successor', changed_refs={})
            later.pop('repair_evidence', None)
            tip = module.create_coordination_state_commit(writer, later, parent)
        else:
            tree = self.coordination.git(writer, 'rev-parse', 'main^{tree}').stdout.strip()
            tip = self.coordination.git(writer, 'commit-tree', tree, '-p', parent, '-m', 'test: unreadable state').stdout.strip()
        self.coordination.git(writer, 'push', '--no-verify',
                              '--force-with-lease=' + state_ref + ':' + parent_tip,
                              'origin', tip + ':' + state_ref)
        return tip

    def run_later_state_case(self, missing, phase, *, readable=True, sibling=False):
        fixture, plan = self.landed_repair_case('later-' + uuid.uuid4().hex, missing)
        module, repo = fixture['module'], fixture['repo']
        push, tips = module.run_authorized_push, module.remote_ref_tips
        recorded = {}
        def publish_later():
            tip, state = self.coordination.remote_state(fixture['origin'])
            recorded['later'] = self.publish_later_state(fixture, tip, state, readable=readable, sibling=sibling)
        def publish(root, command, *args, **kwargs):
            result = push(root, command, *args, **kwargs)
            self.assertEqual(result.returncode, 0, result.stderr)
            recorded['child'] = command[-1].split(':', 1)[0]
            recorded['refs'] = self.coordination.git(repo, 'for-each-ref', '--format=%(refname) %(objectname)').stdout
            fetch_head = repo / '.git' / 'FETCH_HEAD'
            recorded['fetch_head'] = fetch_head.read_bytes() if fetch_head.exists() else None
            if phase in ('first', 'lost-reply'):
                publish_later()
            if phase == 'lost-reply':
                return subprocess.CompletedProcess(command, 1, '', 'fixture lost reply')
            return result
        def observe(*args, **kwargs):
            result = tips(*args, **kwargs)
            if phase == 'second' and 'child' in recorded and 'later' not in recorded:
                publish_later()
            return result
        with mock.patch.object(module, 'run_authorized_push', side_effect=publish), \
                mock.patch.object(module, 'remote_ref_tips', side_effect=observe):
            with self.assertRaises(module.SyncwheelError) as error:
                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        return fixture, plan, recorded, error.exception

    def test_repair_successors_at_each_read_and_after_lost_reply(self):
        for missing in (False, True):
            for phase in ('first', 'second', 'lost-reply'):
                with self.subTest(missing=missing, phase=phase):
                    fixture, plan, recorded, error = self.run_later_state_case(missing, phase)
                    module, repo = fixture['module'], fixture['repo']
                    self.assertIn('was recorded', str(error))
                    self.assertIn(f"current state {recorded['later']} builds on our child", str(error))
                    self.assertIn(recorded['later'], str(error))
                    self.assert_recovery_message(error, recorded['child'], missing=missing)
                    self.assertNotIn('before', str(error))
                    self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], recorded['later'])
                    self.assertEqual(self.coordination.git(repo, 'for-each-ref', '--format=%(refname) %(objectname)').stdout,
                                     recorded['refs'])
                    fetch_head = repo / '.git' / 'FETCH_HEAD'
                    self.assertEqual(fetch_head.read_bytes() if fetch_head.exists() else None, recorded['fetch_head'])
                    self.coordination.run_cli(repo, 'handoff')
                    if missing:
                        result = module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                        self.assertTrue(result['recovered'])
                        self.assertEqual(module.pending_coordination_publications(repo, repo / '.syncwheel' / 'manifest.json'), [])
                    else:
                        for ref in fixture['refs']:
                            replanned, _ = module.coordination_repair_plan(repo, fixture['manifest'], ref, 'fast-forward-state-cas')
                            self.assertEqual(replanned['status'], 'noop')
                    self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], recorded['later'])

    def test_repair_unreadable_or_unrelated_later_state_reports_only_proven_facts(self):
        for missing in (False, True):
            for phase, readable, sibling in (('first', False, False), ('second', False, False),
                                             ('lost-reply', False, False), ('second', True, True)):
                with self.subTest(missing=missing, phase=phase, readable=readable):
                    fixture, plan, recorded, error = self.run_later_state_case(
                        missing, phase, readable=readable, sibling=sibling)
                    if phase == 'lost-reply':
                        self.assertIn('outcome is unknown', str(error))
                        self.assertNotIn('was recorded', str(error))
                    else:
                        self.assertIn('was recorded', str(error))
                        self.assertIn('does not contain our child' if sibling else 'current state could not be verified', str(error))
                    self.assertIn(recorded['later'], str(error))
                    self.assert_recovery_message(error, recorded['child'], missing=missing)
                    state_ref = plan['stateRef']
                    self.assertEqual(fixture['module'].remote_ref_tips(fixture['repo'], 'origin', [state_ref])[state_ref], recorded['later'])

    def test_repair_postflight_guard_and_claim_errors_are_phase_aware(self):
        for missing, kind in ((False, 'guard'), (True, 'guard'), (True, 'claim')):
            with self.subTest(missing=missing, kind=kind):
                fixture, plan = self.landed_repair_case('postflight-' + uuid.uuid4().hex, missing)
                module, repo = fixture['module'], fixture['repo']
                push, tips = module.run_authorized_push, module.remote_ref_tips
                recorded = {}
                def publish(root, command, *args, **kwargs):
                    result = push(root, command, *args, **kwargs)
                    self.assertEqual(result.returncode, 0)
                    recorded['child'] = command[-1].split(':', 1)[0]
                    return result
                def observe(*args, **kwargs):
                    result = tips(*args, **kwargs)
                    if 'child' in recorded and 'changed' not in recorded:
                        if kind == 'guard':
                            ref = fixture['refs'][0]
                            recorded['changed'] = self.advance(fixture, ref, local=False)
                        else:
                            ref = plan['expectedClaimRef']
                            parent = result[plan['stateRef']]
                            state = module.coordination_state_from_commit(repo, parent)
                            recorded['changed'] = module.create_coordination_claim_commit(
                                repo, plan['repairedRef'], state['coordination_id'], str(uuid.uuid4()),
                                state['claims'][plan['repairedRef']], publication_scope='fixture-claim',
                                changed_refs=[plan['repairedRef']])
                            self.coordination.git(repo, 'push', '--no-verify', 'origin', recorded['changed'] + ':' + ref)
                        recorded['ref'] = ref
                    return result
                with mock.patch.object(module, 'run_authorized_push', side_effect=publish), \
                        mock.patch.object(module, 'remote_ref_tips', side_effect=observe):
                    with self.assertRaises(module.SyncwheelError) as error:
                        module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                self.assertIn('was recorded', str(error.exception))
                detail = ('guarded refs differing from the reviewed tips' if kind == 'guard'
                          else 'the claim differing from the expected tip')
                self.assertIn('coordination repair was recorded; post-push verification found ' + detail,
                              str(error.exception))
                self.assertNotIn('before', str(error.exception))
                self.assert_recovery_message(error.exception, recorded['child'], missing=missing)
                self.assertEqual(tips(repo, 'origin', [recorded['ref']])[recorded['ref']], recorded['changed'])
                self.coordination.run_cli(repo, 'handoff')
                if missing:
                    recovered = module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                    self.assertTrue(recovered['recovered'])
                    self.assertEqual(module.pending_coordination_publications(repo, repo / '.syncwheel' / 'manifest.json'), [])
                else:
                    replanned, _ = module.coordination_repair_plan(
                        repo, fixture['manifest'], recorded['ref'], 'fast-forward-state-cas')
                    self.assertEqual(module.apply_coordination_repair_plan(
                        repo, fixture['manifest'], replanned)['status'], 'repaired')
                self.assertEqual(tips(repo, 'origin', [recorded['ref']])[recorded['ref']], recorded['changed'])

    def test_repair_recovery_context_preserves_causes_without_double_wrapping(self):
        module = self.coordination.load_module()
        original = module.SyncwheelError('fixture failure')
        child = '2' * 40
        with self.assertRaises(module.SyncwheelError) as error:
            with module.coordination_repair_with_recovery(child):
                raise original
        wrapped = error.exception
        self.assertIs(wrapped.__cause__, original)
        self.assertEqual(str(wrapped).count('child state tip: ' + child), 1)
        self.assertEqual(str(wrapped).count('run syncwheel handoff, then plan again'), 1)
        with self.assertRaises(module.SyncwheelError) as repeated:
            with module.coordination_repair_with_recovery(child):
                raise wrapped
        self.assertIs(repeated.exception, wrapped)
        self.assertIs(repeated.exception.__cause__, original)
        verification = module.CoordinationRepairVerification(
            self.coordination.tmp, 'origin', 'refs/heads/syncwheel/state/fixture', child, {})
        with self.assertRaises(module.SyncwheelError) as observed:
            with verification.observation():
                raise wrapped
        self.assertIs(observed.exception, wrapped)
        self.assertIs(observed.exception.__cause__, original)

    def test_repair_ownership_uses_one_listing_across_publications(self):
        for missing in (False, True):
            for boundary in ('own-listed', 'own-after', 'unrelated-after'):
                with self.subTest(missing=missing, boundary=boundary):
                    fixture, plan = self.landed_repair_case('ownership-' + uuid.uuid4().hex, missing)
                    module, repo = fixture['module'], fixture['repo']
                    push, git = module.run_authorized_push, module.git
                    recorded = {'listings': 0}
                    def publish_later():
                        tip, state = self.coordination.remote_state(fixture['origin'])
                        if boundary.startswith('own'):
                            recorded['later'] = self.publish_later_state(fixture, tip, state)
                        else:
                            writer = self.coordination.clone(fixture['origin'], 'unrelated-' + uuid.uuid4().hex)
                            state.update(coordination_id='unrelated', parent_state=None,
                                         publication_id=str(uuid.uuid4()), publication_scope='fixture-unrelated',
                                         changed_refs={}, claims={}, managed_refs={'refs/heads/pr/other-domain': tip})
                            state.pop('repair_evidence', None)
                            later = module.create_coordination_state_commit(writer, state)
                            self.coordination.git(writer, 'push', '--no-verify', 'origin',
                                                  later + ':refs/heads/syncwheel/state/unrelated')
                            recorded['later'] = later
                    def transport(root, command, *args, **kwargs):
                        result = push(root, command, *args, **kwargs)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        recorded['child'] = command[-1].split(':', 1)[0]
                        recorded['refs'] = self.coordination.git(repo, 'for-each-ref', '--format=%(refname) %(objectname)').stdout
                        path = repo / '.git' / 'FETCH_HEAD'
                        recorded['head'] = path.read_bytes() if path.exists() else None
                        return result
                    def read(root, *args, **kwargs):
                        if ('child' in recorded and args[:2] == ('ls-remote', '--heads')
                                and args[-1] == f'refs/heads/{module.COORDINATION_STATE_PREFIX}*'):
                            recorded['listings'] += 1
                            if recorded['listings'] == 1 and boundary == 'own-listed':
                                publish_later()
                            result = git(root, *args, **kwargs)
                            if recorded['listings'] == 1 and boundary != 'own-listed':
                                publish_later()
                            return result
                        if args and args[0] == 'fetch' and len(args[-1]) == 40 and all(c in '0123456789abcdef' for c in args[-1]):
                            raise module.SyncwheelError('fixture server refuses unadvertised object IDs')
                        return git(root, *args, **kwargs)
                    with mock.patch.object(module, 'run_authorized_push', side_effect=transport), \
                            mock.patch.object(module, 'git', side_effect=read):
                        if boundary == 'own-listed':
                            with self.assertRaisesRegex(module.SyncwheelError, 'current state .* builds on our child') as error:
                                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                            self.assert_recovery_message(error.exception, recorded['child'], missing=missing)
                            self.assertIn(recorded['later'], str(error.exception))
                        else:
                            self.assertEqual(module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)['status'], 'repaired')
                    self.assertEqual(recorded['listings'], 1)
                    self.assertEqual(self.coordination.git(repo, 'for-each-ref', '--format=%(refname) %(objectname)').stdout, recorded['refs'])
                    path = repo / '.git' / 'FETCH_HEAD'
                    self.assertEqual(path.read_bytes() if path.exists() else None, recorded['head'])
                    if missing and boundary == 'own-listed':
                        self.assertTrue(module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)['recovered'])
                    if missing:
                        self.assertEqual(module.pending_coordination_publications(repo, repo / '.syncwheel' / 'manifest.json'), [])
                    remote_tip = self.coordination.remote_state(fixture['origin'])[0]
                    self.assertEqual(remote_tip, recorded['child'] if boundary == 'unrelated-after' else recorded['later'])

    def test_repair_unavailable_reason_is_safe_and_chained(self):
        module = self.coordination.load_module()
        original = module.SyncwheelError('fatal: cannot reach https://user:secret@example.invalid/repo\x1b[31m\nnetwork offline\x00\nthird line\nfourth line')
        verification = module.CoordinationRepairVerification(
            self.coordination.tmp, 'origin', 'refs/heads/syncwheel/state/fixture', '2' * 40, {})
        verification.recorded = True
        with mock.patch.object(module, 'coordination_repair_fetch_state_object', side_effect=original):
            with self.assertRaises(module.SyncwheelError) as caught:
                verification.check_state('3' * 40)
        error = caught.exception
        self.assertIs(error.__cause__, original)
        self.assertIn('cannot reach', str(error))
        self.assertNotIn('secret', str(error))
        self.assertNotIn('https://', str(error))
        self.assertNotIn('\x1b', str(error))
        self.assertNotIn('\x00', str(error))
        self.assertNotIn('fourth line', str(error))
        with self.assertRaises(module.SyncwheelError) as absent:
            verification.check_state(None)
        self.assertIn('state ref is absent', str(absent.exception))
        self.assertIsInstance(absent.exception.__cause__, module.SyncwheelError)
        listing = '3' * 40 + '\t' + verification.state_ref + '\n'
        with mock.patch.object(module, 'git', return_value=subprocess.CompletedProcess([], 0, listing, '')), \
                mock.patch.object(module, 'coordination_repair_fetch_state_object', side_effect=original):
            with self.assertRaises(module.SyncwheelError) as ownership:
                module.coordination_repair_ownership_states(self.coordination.tmp, {}, verification)
        self.assertIn('ownership could not be verified', str(ownership.exception))
        self.assertNotIn('owned by another coordination domain', str(ownership.exception))
        self.assertNotIn('secret', str(ownership.exception))
        self.assertIs(ownership.exception.__cause__, original)
        with mock.patch.object(verification, 'push_destination_is_separate', return_value=True):
            for ownership_read in (False, True):
                unavailable = verification.unavailable(cause=original, ownership=ownership_read)
                self.assertIn('the push destination accepted the repair', str(unavailable))
                self.assertIn('fetch remote could not be checked', str(unavailable))
                self.assertNotIn('fetch remote does not show', str(unavailable))
            with self.assertRaises(module.SyncwheelError) as absent_fetch:
                verification.check_state(None)
            self.assertIn('fetch remote does not show', str(absent_fetch.exception))
            self.assertIn('state ref is absent', str(absent_fetch.exception))
        action = mock.Mock(side_effect=error)
        args = SimpleNamespace(func=action)
        parser = mock.Mock()
        parser.parse_known_args.return_value = (args, [])
        output = io.StringIO()
        with mock.patch.object(module, 'build_parser', return_value=parser), \
                mock.patch.object(module, 'command_repo_acceptance', action), \
                mock.patch.object(module.sys, 'argv', ['syncwheel']), \
                mock.patch.object(module.sys, 'stderr', output):
            self.assertEqual(module.main(), 2)
        self.assertIn('cannot reach', output.getvalue())
        self.assertNotIn('secret', output.getvalue())
        self.assertNotIn('\x1b', output.getvalue())

    def test_repair_push_destination_acceptance_is_not_fetch_remote_recording(self):
        for missing in (False, True):
            for unreadable in (False, True):
                for extra_fetch_url in (False, True):
                    with self.subTest(missing=missing, unreadable=unreadable, extra_fetch_url=extra_fetch_url):
                        fixture, plan = self.landed_repair_case('split-url-' + uuid.uuid4().hex, missing)
                        module, repo = fixture['module'], fixture['repo']
                        destination = self.coordination.tmp / ('push-only-' + uuid.uuid4().hex + '.git')
                        self.coordination.git(self.coordination.tmp, 'clone', '--bare', str(fixture['origin']), str(destination))
                        self.coordination.git(repo, 'config', 'remote.origin.pushurl', str(destination))
                        if extra_fetch_url:
                            self.coordination.git(repo, 'config', '--add', 'remote.origin.url', str(destination))
                        push, tips = module.run_authorized_push, module.remote_ref_tips
                        recorded = {}
                        def transport(root, command, *args, **kwargs):
                            result = push(root, command, *args, **kwargs)
                            self.assertEqual(result.returncode, 0, result.stderr)
                            recorded['child'] = command[-1].split(':', 1)[0]
                            return result
                        def observe(*args, **kwargs):
                            if unreadable and 'child' in recorded:
                                raise module.SyncwheelError('fixture fetch remote offline')
                            return tips(*args, **kwargs)
                        with mock.patch.object(module, 'run_authorized_push', side_effect=transport), \
                                mock.patch.object(module, 'remote_ref_tips', side_effect=observe):
                            with self.assertRaises(module.SyncwheelError) as error:
                                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
                        self.assertIn('the push destination accepted the repair', str(error.exception))
                        if unreadable:
                            self.assertIn('fetch remote could not be checked', str(error.exception))
                            self.assertNotIn('fetch remote does not show', str(error.exception))
                        else:
                            self.assertIn('fetch remote does not show', str(error.exception))
                        self.assertNotIn('was recorded', str(error.exception))
                        self.assert_recovery_message(error.exception, recorded['child'], missing=missing)
                        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], fixture['parent_tip'])
                        self.assertEqual(self.coordination.remote_state(destination)[0], recorded['child'])

    def test_repair_failed_fetch_via_alias_does_not_claim_absence(self):
        fixture, plan = self.landed_repair_case('same-repository-alias', False)
        module, repo = fixture['module'], fixture['repo']
        alias = self.coordination.tmp / 'push-alias.git'
        alias.symlink_to(fixture['origin'], target_is_directory=True)
        self.coordination.git(repo, 'config', 'remote.origin.pushurl', str(alias))
        push, tips = module.run_authorized_push, module.remote_ref_tips
        recorded = {}

        def transport(root, command, *args, **kwargs):
            result = push(root, command, *args, **kwargs)
            self.assertEqual(result.returncode, 0, result.stderr)
            recorded['child'] = command[-1].split(':', 1)[0]
            return result

        def observe(*args, **kwargs):
            if 'child' in recorded:
                raise module.SyncwheelError('fixture fetch-side read failed')
            return tips(*args, **kwargs)

        with mock.patch.object(module, 'run_authorized_push', side_effect=transport), \
                mock.patch.object(module, 'remote_ref_tips', side_effect=observe):
            with self.assertRaises(module.SyncwheelError) as error:
                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        self.assertIn('the push destination accepted the repair', str(error.exception))
        self.assertIn('fetch remote could not be checked', str(error.exception))
        self.assertNotIn('fetch remote does not show', str(error.exception))
        self.assertIn('fixture fetch-side read failed', str(error.exception))
        self.assert_recovery_message(error.exception, recorded['child'])
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], recorded['child'])
        self.assertEqual(self.coordination.remote_state(alias)[0], recorded['child'])

    def test_repair_reason_prefers_errors_over_ssh_notices(self):
        module = self.coordination.load_module()
        ssh_output = (
            '\nWarning: added host key\nSSH notice one\n\nSSH notice two\n'
            'SSH notice three\nfatal:\tPermission denied for user:token@host.invalid\r\n'
        )
        reason = module.coordination_repair_reason(module.SyncwheelError(ssh_output))
        self.assertIn('fatal: Permission denied', reason)
        self.assertNotIn('notice', reason)
        self.assertNotIn('Warning', reason)
        self.assertNotIn('user:token@host.invalid', reason)
        self.assertEqual(
            module.coordination_repair_reason('first\n\nsecond\nthird\nfourth\n'),
            'second | third | fourth',
        )
        self.assertEqual(
            module.coordination_repair_reason('error: first\nerror: second\nerror: third\nfatal: last'),
            'error: second | error: third | fatal: last',
        )
        self.assertEqual(
            module.coordination_repair_safe_text('alpha\tbeta\rgamma user:token@host.invalid'),
            'alpha beta gamma [remote address]',
        )

    def repair_push_case(self, missing):
        module = self.coordination.load_module()
        state_ref = 'refs/heads/syncwheel/state/fixture'
        kwargs = dict(repo_root=self.coordination.tmp, manifest={}, coordination={}, remote='origin',
                      state_ref=state_ref, expected_state_tip='1' * 40, new_state_tip='2' * 40,
                      guarded_refs={})
        expected = {state_ref: kwargs['expected_state_tip']}
        new = {state_ref: kwargs['new_state_tip']}
        if missing:
            backend = module.MissingRefCreateCasCoordinationRepairBackend()
            kwargs.update(repaired_ref='refs/heads/pr/fixture', repaired_tip='4' * 40,
                          claim_ref='refs/heads/syncwheel/claims/fixture',
                          expected_claim_tip='5' * 40, new_claim_tip='6' * 40)
            kwargs['guarded_refs'][kwargs['repaired_ref']] = None
            expected.update({kwargs['repaired_ref']: None, kwargs['claim_ref']: kwargs['expected_claim_tip']})
            new.update({kwargs['repaired_ref']: kwargs['repaired_tip'], kwargs['claim_ref']: kwargs['new_claim_tip']})
        else:
            backend = module.TreeEquivalentStateCasCoordinationRepairBackend()
        backend._verify_observations = mock.Mock()
        module.git = mock.Mock(return_value=subprocess.CompletedProcess([], 0, 'fixture-url\n', ''))
        return module, backend, kwargs, expected, new

    def test_repair_authorization_failure_omits_child_before_either_push(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                module, backend, kwargs, expected, new = self.repair_push_case(missing)
                with mock.patch.object(module, 'run_authorized_push', side_effect=module.SyncwheelError(
                        'fixture authorization refused')) as push, \
                        mock.patch.object(module, 'remote_ref_tips') as observe:
                    with self.assertRaisesRegex(module.SyncwheelError, 'fixture authorization refused') as error:
                        backend.apply(**kwargs)
                push.assert_called_once()
                observe.assert_not_called()
                self.assert_rejection_message(error.exception, kwargs['new_state_tip'])

    def test_repair_remote_failure_observes_old_or_new_tips(self):
        for missing in (False, True):
            for landed in (False, True):
                for mixed in (False, True):
                    with self.subTest(missing=missing, landed=landed, mixed=mixed):
                        module, backend, kwargs, expected, new = self.repair_push_case(missing)
                        output = ''.join(
                            '!\t' + tip + ':' + ref + '\t' + (
                                '[remote failure] (remote failed to report status)'
                                if not mixed or ref == kwargs['state_ref'] else '[rejected] (atomic push failed)'
                            ) + '\n' for ref, tip in new.items())
                        result = subprocess.CompletedProcess([], 1, output, '')
                        with mock.patch.object(module, 'run_authorized_push', return_value=result), \
                                mock.patch.object(module, 'remote_ref_tips', return_value=new if landed else expected) as observe:
                            if landed:
                                self.assertEqual(backend.apply(**kwargs)['proof'], backend.proof)
                            else:
                                with self.assertRaisesRegex(module.SyncwheelError, 'outcome is unknown') as error:
                                    backend.apply(**kwargs)
                                self.assert_recovery_message(error.exception, kwargs['new_state_tip'], missing=missing)
                                self.assertNotIn('nothing was recorded', str(error.exception))
                        observe.assert_called_once_with(kwargs['repo_root'], kwargs['remote'], list(new))

    def test_repair_rejection_matching_does_not_invent_a_winning_writer(self):
        for missing in (False, True):
            for reason in ('[rejected] (fixture policy)', '[remote rejected] (fixture policy)',
                           '[rechazado] (información obsoleta)', '[unrecognized] (fixture status)'):
                with self.subTest(missing=missing, reason=reason):
                    module, backend, kwargs, expected, new = self.repair_push_case(missing)
                    output = ''.join('!\t' + tip + ':' + ref + '\t' + reason + '\n'
                                     for ref, tip in new.items())
                    observed = {**expected, kwargs['state_ref']: '3' * 40}
                    result = subprocess.CompletedProcess([], 1, output, '')
                    with mock.patch.object(module, 'run_authorized_push', return_value=result), \
                            mock.patch.object(module, 'remote_ref_tips', return_value=observed):
                        with self.assertRaises(module.SyncwheelError) as error:
                            backend.apply(**kwargs)
                    self.assertNotIn('another writer won', str(error.exception))
                    if reason.startswith(('[rejected]', '[remote rejected]')):
                        self.assert_rejection_message(error.exception, kwargs['new_state_tip'])
                    else:
                        self.assertIn('outcome is unknown', str(error.exception))
                        self.assert_recovery_message(error.exception, kwargs['new_state_tip'], missing=missing)
                        self.assertNotIn('nothing was recorded', str(error.exception))

    def test_repair_failed_mixed_or_repeated_results_without_new_tips_are_uncertain(self):
        for missing in (False, True):
            for shape in ('repeated-rejections', 'mixed', 'repeated-success', 'incomplete', 'partial-atomic',
                          'missing-destination-rejection', 'missing-destination-success'):
                with self.subTest(missing=missing, shape=shape):
                    module, backend, kwargs, expected, new = self.repair_push_case(missing)
                    rows = ['!\t' + tip + ':' + ref + '\t[rejected] (stale info)\n'
                            for ref, tip in new.items()]
                    success = ' \t' + kwargs['new_state_tip'] + ':' + kwargs['state_ref'] + '\tfixture range\n'
                    if shape == 'repeated-rejections':
                        output = ''.join(rows) * 2
                    elif shape == 'mixed':
                        output = ''.join(rows) + success
                    elif shape == 'repeated-success':
                        output = ''.join(' \t' + tip + ':' + ref + '\tfixture range\n'
                                         for ref, tip in new.items()) * 2
                    elif shape.startswith('missing-destination'):
                        module.git.return_value = subprocess.CompletedProcess([], 0, 'fixture-url-a\nfixture-url-b\n', '')
                        output = ''.join(rows) if shape.endswith('rejection') else ''.join(
                            ' \t' + tip + ':' + ref + '\tfixture range\n' for ref, tip in new.items())
                    elif shape == 'partial-atomic':
                        output = success + ''.join(rows[1:])
                    else:
                        output = ''.join(rows[1:])
                    result = subprocess.CompletedProcess([], 1, output, '')
                    observed = {**expected, kwargs['state_ref']: '3' * 40}
                    with mock.patch.object(module, 'run_authorized_push', return_value=result), \
                            mock.patch.object(module, 'remote_ref_tips', return_value=observed):
                        with self.assertRaisesRegex(module.SyncwheelError, 'outcome is unknown') as error:
                            backend.apply(**kwargs)
                    self.assertIn('child state tip: ' + kwargs['new_state_tip'], str(error.exception))
                    self.assertNotIn('another writer won', str(error.exception))
                    self.assertNotIn('nothing was recorded', str(error.exception))

    def test_repair_failed_push_requires_every_new_tip_or_stays_uncertain(self):
        for missing in (False, True):
            module, backend, kwargs, expected, new = self.repair_push_case(missing)
            for mismatched in (*new, 'unavailable'):
                with self.subTest(missing=missing, mismatched=mismatched):
                    result = subprocess.CompletedProcess([], 1, '', 'fixture connection reset')
                    observed = {**new, mismatched: expected.get(mismatched)}
                    with mock.patch.object(module, 'run_authorized_push', return_value=result), \
                            mock.patch.object(module, 'remote_ref_tips', return_value=observed) as observe:
                        if mismatched == 'unavailable':
                            observe.side_effect = module.SyncwheelError('fixture observation unavailable')
                        message = ('was recorded; post-push verification found written refs differing from the pushed tips'
                                   if mismatched not in (kwargs['state_ref'], 'unavailable') else 'outcome is unknown')
                        with self.assertRaisesRegex(module.SyncwheelError, message) as error:
                            backend.apply(**kwargs)
                    self.assertIn('child state tip: ' + kwargs['new_state_tip'], str(error.exception))
                    self.assertNotIn('nothing was recorded', str(error.exception))

    def test_missing_ref_repair_state_lease_preserves_rival_between_check_and_push(self):
        fixture = self.fixture('missing-state-lease', drift_count=0)
        module, repo = fixture['module'], fixture['repo']
        ref = fixture['refs'][0]
        self.coordination.git(repo, 'push', '--no-verify', 'origin', ':' + ref)
        plan = self.plan(fixture, [ref], backend='missing-ref-create-cas')
        push = module.run_authorized_push
        recorded = {}
        def race(root, command, *args, **kwargs):
            self.assertIn('--porcelain', command)
            recorded['child'] = command[-1].split(':', 1)[0]
            recorded['rival'] = self.push_rival_state(fixture, fixture['parent_tip'], fixture['parent'])
            result = push(root, command, *args, **kwargs)
            recorded['rows'] = [line.split('\t') for line in result.stdout.splitlines() if '\t' in line]
            return result
        with mock.patch.object(module, 'run_authorized_push', side_effect=race):
            with self.assertRaisesRegex(module.SyncwheelError, 'another writer won') as error:
                module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        self.assertEqual(len(recorded['rows']), 3)
        self.assertTrue(all(row[0] == '!' for row in recorded['rows']))
        self.assert_rejection_message(error.exception, recorded['child'])
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], recorded['rival'])
        self.assertEqual(module.remote_ref_tips(repo, 'origin', [ref]), {ref: None})
        self.assertEqual(module.remote_ref_tips(repo, 'origin', [plan['expectedClaimRef']]),
                         {plan['expectedClaimRef']: plan['expectedClaimTip']})

    def test_missing_ref_landed_observation_error_retries_same_plan(self):
        fixture = self.fixture('missing-lost-observation', drift_count=0)
        module, repo = fixture['module'], fixture['repo']
        ref = fixture['refs'][0]
        self.coordination.git(repo, 'push', '--no-verify', 'origin', ':' + ref)
        plan = self.plan(fixture, [ref], backend='missing-ref-create-cas')
        backend = module.MissingRefCreateCasCoordinationRepairBackend()
        backend.observe = mock.Mock(side_effect=module.SyncwheelError('fixture observation unavailable'))
        with self.assertRaises(module.SyncwheelError) as error:
            module.apply_coordination_repair_plan(repo, fixture['manifest'], plan, backend)
        tip = self.coordination.remote_state(fixture['origin'])[0]
        self.assertIn('child state tip: ' + tip, str(error.exception))
        self.assertIn('re-apply the same reviewed plan', str(error.exception))
        self.assertNotIn('plan again', str(error.exception))
        recovered = module.apply_coordination_repair_plan(repo, fixture['manifest'], plan)
        self.assertTrue(recovered['recovered'])
        self.assertEqual(recovered['state_tip'], tip)

    def test_multi_ref_repair_uncertain_or_landed_errors_name_child_and_recovery(self):
        for phase in ('lost-reply', 'lost-reply-rival', 'later-state', 'postflight'):
            with self.subTest(phase=phase):
                fixture = self.fixture('after-push-' + phase)
                module, repo = fixture['module'], fixture['repo']
                plan = self.plan(fixture)
                push, tips = module.run_authorized_push, module.remote_ref_tips
                recorded = {}
                def inspect(*args, **kwargs):
                    if phase == 'lost-reply' and recorded.get('landed'):
                        raise module.SyncwheelError('fixture remote inspection unavailable')
                    return tips(*args, **kwargs)
                def publish(root, command, *args, **kwargs):
                    recorded['child'] = command[-1].split(':', 1)[0]
                    result = push(root, command, *args, **kwargs)
                    self.assertEqual(result.returncode, 0)
                    recorded['landed'] = True
                    if phase in ('later-state', 'lost-reply-rival'):
                        tip, state = self.coordination.remote_state(fixture['origin'])
                        recorded['rival'] = self.push_rival_state(fixture, tip, state)
                    if phase in ('lost-reply', 'lost-reply-rival'):
                        return subprocess.CompletedProcess(
                            command, 1, '', 'remote: unrelated request rejected\nfixture connection reset'
                        )
                    return result
                backend = module.FastForwardStateCasCoordinationRepairBackend()
                with mock.patch.object(module, 'run_authorized_push', side_effect=publish), \
                        mock.patch.object(module, 'remote_ref_tips', side_effect=inspect):
                    if phase == 'postflight':
                        backend.postflight = mock.Mock(side_effect=module.SyncwheelError('fixture postflight failed'))
                    with self.assertRaises(module.SyncwheelError) as error:
                        module.apply_coordination_repair_plan(repo, fixture['manifest'], plan, backend)
                self.assert_recovery_message(error.exception, recorded['child'])
                if phase == 'lost-reply-rival':
                    self.assertIn('was recorded', str(error.exception))
                    self.assertIn(f"current state {recorded['rival']} builds on our child", str(error.exception))
                    self.assertNotIn('nothing was recorded', str(error.exception))
                actual = self.coordination.remote_state(fixture['origin'])[0]
                self.assertEqual(actual, recorded.get('rival', recorded['child']))

    def test_multi_ref_repair_planning_guards_inactive_unowned_and_foreign_refs(self):
        for guard in ('inactive', 'unowned', 'foreign'):
            with self.subTest(guard=guard):
                fixture = self.fixture('planning-' + guard)
                module, repo, refs = fixture['module'], fixture['repo'], fixture['refs']
                config = module.coordination_config(fixture['manifest'])
                selected = list(refs)
                expected = {'inactive': 'requires an active managed ref',
                            'unowned': 'refuses unowned ref',
                            'foreign': 'already owned by another coordination domain'}[guard]
                if guard == 'unowned':
                    selected[-1] = 'refs/heads/not-owned'
                else:
                    state = copy.deepcopy(fixture['parent'])
                    state.update(publication_id=str(uuid.uuid4()), parent_state=fixture['parent_tip'])
                    destination = module.coordination_state_ref(config)
                    if guard == 'inactive':
                        state['manifest']['stacks'] = [stack for stack in state['manifest']['stacks'] if stack['id'] != 'selected']
                        state['manifest']['integration']['stacks'] = [stack for stack in state['manifest']['integration']['stacks'] if stack != 'selected']
                    else:
                        state.update(coordination_id='foreign', parent_state=None, claims={},
                                     managed_refs={refs[-1]: fixture['parent']['managed_refs'][refs[-1]]})
                        destination = 'refs/heads/syncwheel/state/foreign'
                    tip = module.create_coordination_state_commit(repo, state, state['parent_state'])
                    self.coordination.git(repo, 'push', '--no-verify', 'origin', tip + ':' + destination)
                before = self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout
                with mock.patch.object(module, 'run_authorized_push') as push:
                    with self.assertRaisesRegex(module.SyncwheelError, expected):
                        self.plan(fixture, selected)
                    push.assert_not_called()
                self.assertEqual(self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout, before)

    def test_multi_ref_repair_cli_ref_must_match_reviewed_plan(self):
        fixture = self.fixture('apply-ref-mismatch')
        repo = fixture['repo']
        plan = self.plan(fixture)
        path = self.coordination.tmp / 'reviewed-ref-plan.json'
        path.write_text(json.dumps(plan))
        result = self.coordination.run_cli(repo, 'coordination', 'repair', '--apply',
            '--plan-file', str(path), '--freeze-backend', 'fast-forward-state-cas',
            '--ref', fixture['refs'][0], expected=2)
        self.assertIn('--ref does not match the reviewed repair plan', result.stderr)
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], fixture['parent_tip'])

    def test_multi_ref_repair_allows_claims_backfill_without_inheriting_evidence(self):
        fixture = self.fixture('multi-claims-backfill')
        module, repo = fixture['module'], fixture['repo']
        module.apply_coordination_repair_plan(repo, fixture['manifest'], self.plan(fixture))
        repair_tip, repaired = self.coordination.remote_state(fixture['origin'])
        source_ref = fixture['refs'][-1]
        claim_ref = module.coordination_claim_ref(source_ref)
        self.coordination.git(repo, 'push', '--no-verify', 'origin', ':' + claim_ref)
        self.coordination.run_cli(repo, 'coordination', 'claims', 'backfill', '--apply', '--reason', 'restore fixture claim')
        tip, child = self.coordination.remote_state(fixture['origin'])
        self.assertNotEqual(tip, repair_tip)
        self.assertEqual(child['parent_state'], repair_tip)
        self.assertEqual(child['publication_scope'], 'claims-backfill')
        self.assertNotIn('repair_evidence', child)
        self.assertNotEqual(child['claims'][source_ref], repaired['claims'][source_ref])
        for field in ('managed_refs', 'manifest', 'manifest_digest', 'tombstones'):
            self.assertEqual(child[field], repaired[field])
        self.assertEqual(module.coordination_state_from_commit(repo, repair_tip)['repair_evidence']['schemaVersion'], 2)
        config = module.coordination_config(fixture['manifest'])
        self.assertEqual(module.read_remote_coordination_state(repo, config, fetch=True)['tip'], tip)

    def test_rejected_stack_push_repair_residue_is_metadata_then_pending_intent(self):
        fixture = self.fixture('rejected-push-residue', count=3, drift_count=0)
        module, repo = fixture['module'], fixture['repo']
        self.advance(fixture, fixture['refs'][-1], local=False)
        before = module.ref_tip(repo, 'integration/shared')
        manifest, path = module.load_manifest(repo)
        next(stack for stack in manifest['stacks'] if stack['id'] == 'selected').setdefault('meta', {})['fixture_note'] = 'reviewed local metadata'
        module.save_manifest(path, manifest)
        remote = self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout
        result = self.coordination.run_cli(repo, 'stack', 'push', 'selected', expected=2)
        self.assertIn('no longer matches its managed remote refs', result.stderr)
        after = module.ref_tip(repo, 'integration/shared')
        self.assertNotEqual(after, before)
        self.assertEqual(self.coordination.git(repo, 'show', '-s', '--format=%s', after).stdout.strip(), 'chore: restore Syncwheel control manifest')
        pending = module.pending_coordination_publications(repo, path)
        self.assertTrue(any(item['scope'] == 'stack:selected' for item in pending))
        self.assertEqual(self.coordination.git(repo, 'ls-remote', '--refs', 'origin').stdout, remote)
        self.assertEqual(self.coordination.remote_state(fixture['origin'])[0], fixture['parent_tip'])
