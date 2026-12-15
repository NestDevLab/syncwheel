"""Receipt-bound, branch-preserving retirement of delivered worktrees."""

import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import shlex
import stat
import subprocess
import tempfile
import uuid

from syncwheel_contracts import parse_coordination_timestamp
from syncwheel_errors import SyncwheelError, WorktreeObservationUnknown as ObservationUnknown
from syncwheel_restored import RELEASED, kept_lane, kept_subject, release_remedy, restored_subjects, same_subject, pending_checkout, retained_operation
from syncwheel_retire_copy import (
    require_no_visible_lane_users,
    rename_new as rename_retirement_new,
)

SHA = re.compile(r'[0-9a-f]{40}|[0-9a-f]{64}')
OPERATIONS = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer', 'BISECT_LOG', 'NOTES_MERGE_WORKTREE')
INTENT = 'delivered_worktree_retirement_intent'
TERMINAL = 'delivered_worktree_retired'
RESTORING = 'delivered_worktree_restoring'
RESTORED = 'delivered_worktree_restored'


def git(path, *args, check=True):
    result = subprocess.run(
        ['git', '--no-replace-objects', '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false', *args],
        cwd=path, text=True, errors='surrogateescape', capture_output=True, timeout=60,
        env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0', 'LC_ALL': 'C'},
    )
    if check and result.returncode:
        raise SyncwheelError(result.stderr.strip() or 'delivered worktree Git observation failed')
    return result


def hold(code, remedy):
    return {'code': code, 'remedy': remedy}


def submodule_hold(path):
    for link in git(path, 'ls-files', '--stage', '-z').stdout.split('\0'):
        if link.startswith('160000 '):
            child = Path(path) / link.split('\t', 1)[1]
            if (child / '.git').exists():
                return hold('submodule_initialized', 'deinitialize the submodule before setting this worktree aside')
    return None


def moved_retirement_present(intent):
    return bool(intent.get('destination') and intent.get('state') not in {'restored', 'closed_absent'})


def owner_hold(lane, actor):
    owner = lane.get('owner')
    if owner == actor:
        return None
    match = re.fullmatch(r'[^@]+@([^:]+):([1-9][0-9]*)', owner or '')
    if match and match[1] == socket.gethostname():
        try:
            os.kill(int(match[2]), 0)
        except ProcessLookupError:
            return None
        except (OSError, OverflowError):
            pass
        return hold('live_owner', 'wait for the local owner to stop or explicitly hand over the lane')
    expires = parse_coordination_timestamp(lane.get('lease_expires_at'))
    if expires is None or expires > datetime.datetime.now(datetime.timezone.utc):
        return hold('unverified_owner', 'wait until the recorded owner lease expires or verify the owner locally')
    return None


def identity(lane):
    return hashlib.sha256(json.dumps(lane, sort_keys=True).encode()).hexdigest() if lane else None


def receipt_evidence(events):
    result = []
    plans = {}
    for event in events:
        payload = event.get('payload') or {}
        if event.get('type') == INTENT and isinstance(payload.get('delivery'), dict):
            fact = payload['delivery']
            if fact.get('head') == payload.get('head'):
                result.append(dict(fact))
            continue
        if event.get('type') in {'github_pr_merge_started', 'github_pr_merge_prepared'}:
            plan = payload.get('plan') or payload
            plans[plan.get('operationId')] = plan
        if event.get('type') != 'github_pr_merge_receipt' or payload.get('status') not in {
            'succeeded', 'succeeded-equivalent',
        }:
            continue
        plan = plans.get(payload.get('operationId'), {})
        pr = payload.get('pullRequest') or {}
        result.append({'head': payload.get('headSha'), 'number': pr.get('number'),
                       'base': plan.get('baseBranch'), 'repository': plan.get('repository'),
                       'headBranch': plan.get('branch') or (plan.get('adapterRequest') or {}).get('headBranch'),
                       'mergeCommit': payload.get('mergeCommit'), 'mergedAt': payload.get('mergedAt')})
    return result


@contextlib.contextmanager
def observed_targets(root, targets, fetch):
    if not fetch:
        yield {(remote, branch): (root, f'refs/remotes/{remote}/{branch}') for remote, branch in targets}
        return
    with tempfile.TemporaryDirectory(prefix='syncwheel-delivery-target-') as directory:
        git(directory, 'init', '--bare', '--quiet')
        common = Path(git(root, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
        alternate = Path(directory) / 'objects/info/alternates'
        alternate.write_text(str(common / 'objects') + '\n')
        observed = {}
        for index, (remote, branch) in enumerate(sorted(targets)):
            try:
                url = git(root, 'remote', 'get-url', remote).stdout.strip()
                if not Path(url).is_absolute() and not re.match(r'\w+://|[^/]+:', url):
                    url = str((Path(root) / url).resolve())
                ref = f'refs/targets/{index}'
                git(directory, 'fetch', '--no-tags', '--no-write-fetch-head', '--', url,
                    f'refs/heads/{branch}:{ref}')
                observed[(remote, branch)] = (Path(directory), ref)
            except (SyncwheelError, OSError, subprocess.SubprocessError):
                observed[(remote, branch)] = None
        yield observed


class DeliveredWorktrees:
    def __init__(self, api, root, manifest, manifest_path):
        self.api = api
        self.root = Path(root)
        self.manifest = manifest
        self.manifest_path = manifest_path
        self.service = api._governed_worktrees(root)
        self.legacy_pending = set()

    def records(self):
        try:
            records = self.api.get_worktrees(self.root)
        except SyncwheelError as exc:
            raise ObservationUnknown('Git worktree enumeration failed') from exc
        if not records or not records[0].get('path'):
            raise ObservationUnknown('Git worktree enumeration is unavailable')
        return records

    def process_proof(self, path):
        try:
            require_no_visible_lane_users(Path(path))
        except SyncwheelError as exc:
            return hold('visible_process', str(exc))
        return None

    def evidence_context(self, fetch):
        events = self.api.load_ledger_events(self.root, self.manifest_path)
        evidence = receipt_evidence(events)
        pending = {}
        for event in events:
            payload = event.get('payload') or {}
            key = payload.get('idempotency_key') or event.get('idempotency_key')
            if event.get('type') == 'governed_worktree_cleanup_intent' and key:
                pending.pop(payload.get('supersedes'), None)
                pending[key] = payload.get('lane')
            elif event.get('type') in {'governed_worktree_reaped', 'governed_worktree_released'}:
                pending.pop(key, None)
        self.legacy_pending = set(pending.values())
        repository = (self.api.github_pr_merge_local_profile(self.root).get('github_pr_merge') or {}).get('repository')
        return events, evidence, repository

    def repository_for_remote(self, remote, fallback):
        url = git(self.root, 'remote', 'get-url', remote, check=False).stdout.strip()
        match = re.fullmatch(r'(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?', url)
        return match[1] if match else fallback

    def target(self, lane, branch=None):
        if self.manifest.get('repository_mode') == 'journal':
            return self.manifest['journal']['remote'], self.manifest['journal']['branch']
        stacks = self.manifest.get('stacks') or []
        if isinstance(stacks, dict):
            stacks = [dict(value, id=key) for key, value in stacks.items()]
        stack = next((s for s in stacks if (lane and s.get('id') == lane.get('target'))
                      or (not lane and branch and s.get('branch') == branch)), {})
        defaults = self.manifest.get('defaults') or {'base_branch': self.manifest['journal']['branch'],
                                                     'publication_remote': self.manifest['journal']['remote']}
        return (stack.get('target_remote') or defaults.get('canonical_remote') or defaults.get('remote', 'origin'),
                stack.get('target_branch') or defaults['base_branch'])

    def local_probe(self, record, lane, token=None):
        path = Path(record['path']).resolve()
        records = self.records()
        if path == Path(records[0]['path']).resolve():
            return hold('primary_checkout', 'keep the primary checkout')
        if Path.cwd().resolve().is_relative_to(path):
            return hold('current_directory', 'leave the worktree directory before retirement')
        current = next((r for r in records if Path(r['path']).resolve() == path), None)
        if current is None and os.path.lexists(path):
            return hold('retirement_folder_remaining', 'Git registration is gone but the folder remains; preserve its files, repair permissions, and explicitly reconcile the remaining folder before retrying gc')
        if current is None or current.get('HEAD') != record.get('HEAD') or current.get('branch') != record.get('branch'):
            return hold('registration_mismatch', 'inspect the changed worktree registration and retry the preview')
        if current.get('locked') and current['locked'] != token:
            return hold('worktree_locked', 'wait for the worktree lock owner to release it')
        primary = Path(records[0]['path']).resolve()
        managed = self.service.governed_worktree_root(self.manifest, worktrees=records)
        registered_lane = lane and Path(lane['path']).resolve() == path and lane['branch'] == record.get('branch')
        if not path.is_relative_to(managed) and not (registered_lane and path.is_relative_to(primary)):
            return hold('outside_root', 'retain this worktree outside the managed root; inspect it manually')
        if lane:
            if lane['state'] != 'active':
                return hold('pending_lane_cleanup', 'finish the existing governed lane operation first')
            if not registered_lane:
                return hold('registration_mismatch', 'restore the exact recorded lane path and branch')
            failure = owner_hold(lane, self.api.governed_worktree_owner())
            if failure:
                return failure
        _, coordination = self.api.coordination_profile(self.root)
        if self.api.local_lease_is_active(coordination):
            return hold('coordination_lease', 'wait for the active coordination lease to finish')
        stack = lane.get('target') if lane else next((s.get('id') for s in self.manifest.get('stacks', [])
                                                    if s.get('branch') == record.get('branch')), None)
        if not stack and lane is None:
            registry, _ = self.service.load_governed_worktree_registry()
            stack = next((d['stack'] for d in registry.get('desks', [])
                          if Path(d['path']).resolve() == path), None)
        if stack and stack in (coordination.get('locks') or {}):
            return hold('stack_locked', 'release the stack worktree lock before retirement')
        usage = self.process_proof(path)
        if usage:
            return usage
        try:
            pointer = (path / '.git').lstat()
            if not stat.S_ISREG(pointer.st_mode) or pointer.st_nlink != 1:
                return hold('git_pointer_unknown', 'preserve the non-regular or hardlinked .git pointer before retirement')
            failure = submodule_hold(path)
            if failure:
                return failure
            admin = Path(git(path, 'rev-parse', '--absolute-git-dir').stdout.strip())
            if any((admin / name).exists() for name in OPERATIONS):
                return hold('operation_in_progress', 'finish or recover the Git operation first')
            if git(path, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=none').stdout:
                return hold('dirty', 'preserve tracked or untracked changes before setting aside')
            return None
        except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError) as exc:
            return hold('unavailable', f'restore readable Git and worktree state before retirement: {exc}')

    def subject_records(self, registry, records):
        subjects = {str(Path(r['path']).resolve()): dict(r) for r in records}
        branches = dict(line.split(' ', 1) for line in git(
            self.root, 'for-each-ref', '--format=%(refname:strip=2) %(objectname)', 'refs/heads/'
        ).stdout.splitlines())
        for entry in [*registry['lanes'], *registry.get('desks', [])]:
            path = str(Path(entry['path']).resolve())
            subjects.setdefault(path, {'path': path, 'branch': entry['branch'],
                                       'HEAD': branches.get(entry['branch'])})
        return list(subjects.values())

    def desk_probe(self, item, desk, registry):
        lifecycle = self.api._desk_lifecycle(self.root)
        path = Path(item['path'])
        admin = Path(desk['admin'])
        try:
            lifecycle.require_no_lane(registry, {'id': desk['stack'], 'branch': desk['branch']}, path, admin)
            if lifecycle.pending_release(Path(desk['manifest']), {'id': desk['stack'], 'branch': desk['branch']}):
                return hold('desk_release_pending', 'resume the existing stack release-desk operation')
            if (desk['manifest'] != str(self.manifest_path.resolve()) or desk['branch'] != item['branch']
                    or desk['path'] != item['path']):
                return hold('desk_registration_mismatch', 'restore the exact registered desk binding')
            if not item['folder_absent']:
                actual = self.service.governed_worktree_admin_dir_for_path(path)
                if (str(actual) != desk['admin']
                        or not lifecycle.check_identity(path, desk['checkoutIdentity'], directory=True)
                        or not lifecycle.check_identity(admin, desk['identity'], directory=True)):
                    return hold('desk_registration_mismatch', 'restore the registered desk identities')
        except SyncwheelError as exc:
            return hold('desk_registration_mismatch', str(exc))
        return None

    def absent_probe(self, item, lane, desk, registry):
        path = Path(item['path'])
        if os.path.lexists(path):
            return hold('folder_reappeared', 'preview again after preserving the reappeared folder')
        if not path.parent.is_dir():
            return hold('parent_unavailable', 'restore or mount the recorded parent directory first')
        records = self.records()
        if any(Path(r['path']).resolve() == path or (
                item.get('branch') and r.get('branch') == item['branch']) for r in records):
            return hold('registration_present', 'restore the missing folder, then run git worktree repair <restored-path>; inspect git worktree prune --dry-run for stale registrations')
        if item.get('admin') and os.path.lexists(item['admin']):
            return hold('registration_present', 'preserve the remaining Git administration first')
        if desk and os.path.lexists(desk['admin']):
            return hold('registration_present', 'preserve the remaining desk administration first')
        if lane:
            failure = owner_hold(lane, self.api.governed_worktree_owner())
            if failure:
                return failure
            created = parse_coordination_timestamp(lane.get('created_at'))
            merged = parse_coordination_timestamp(item['delivery'].get('mergedAt'))
            if not created or created >= merged:
                return hold('created_after_merge', 'keep the lane created after the PR merge')
        _, coordination = self.api.coordination_profile(self.root)
        if self.api.local_lease_is_active(coordination):
            return hold('coordination_lease', 'wait for the active coordination lease to finish')
        stack = lane.get('target') if lane else desk.get('stack') if desk else None
        if stack and stack in (coordination.get('locks') or {}):
            return hold('stack_locked', 'release the stack worktree lock first')
        return self.process_proof(path)

    def prove_local(self, item, lane, desk, registry, token=None):
        try:
            return self._prove_local(item, lane, desk, registry, token)
        except ObservationUnknown:
            return hold('worktree_list_unknown', 'restore Git worktree enumeration before retirement')

    def _prove_local(self, item, lane, desk, registry, token=None):
        if lane and (lane['state'] != 'active' or lane['id'] in self.legacy_pending):
            return hold('legacy_cleanup_pending', 'finish the original governed worktree cleanup before delivered retirement')
        if lane and lane['branch'] != item['delivery'].get('headBranch'):
            expires = parse_coordination_timestamp(lane.get('lease_expires_at'))
            if not expires or expires > datetime.datetime.now(datetime.timezone.utc):
                return hold('delivery_branch_mismatch', 'keep the live lane on a different PR head branch until its lease expires')
        if item.get('branch') != item['delivery'].get('headBranch'):
            start = lane.get('base') if lane else None
            if not start or not SHA.fullmatch(start):
                rows = git(self.root, 'reflog', 'show', '--format=%H%x00%gs', 'refs/heads/' + (item.get('branch') or ''), check=False).stdout.splitlines()
                start = rows[-1].split('\0', 1)[0] if rows and 'Created from' in rows[-1] else None
            if not start or start == item['head']:
                return hold('no_own_commits', 'keep the worktree without proven commits beyond its starting point')
        if item['generation'] != identity(lane) or item.get('desk_generation') != identity(desk):
            return hold('lane_generation_changed', 'preview the changed lane or desk generation again')
        if desk:
            failure = self.desk_probe(item, desk, registry)
            if failure:
                return failure
        if item['folder_absent']:
            failure = self.absent_probe(item, lane, desk, registry)
        else:
            record = {'path': item['path'], 'HEAD': item['head']}
            if item.get('branch'):
                record['branch'] = item['branch']
            failure = self.local_probe(record, lane, token)
        if failure:
            return failure
        if item.get('branch') and git(self.root, 'rev-parse', '--verify', 'refs/heads/' + item['branch'],
                                     check=False).stdout.strip() != item['head']:
            return hold('branch_changed', 'preserve the moved branch and preview again')
        return None

    def plan(self, fetch=True, *, paths=None, selected_lanes=()):
        registry, _ = self.service.load_governed_worktree_registry()
        try:
            records = self.records()
        except ObservationUnknown:
            return {'candidates': [], 'held': [], 'unknown': [{'path': str(self.root), **hold('worktree_list_unknown', 'restore Git worktree enumeration before retirement')}],
                    'protected_branches': [], 'protected_lanes': [], 'set_aside': [], 'kept': [],
                    'forge_evidence': 'not read (worktree inventory unavailable)'}
        try:
            events, evidence, repository = self.evidence_context(fetch)
        except ObservationUnknown:
            return {'candidates': [], 'held': [], 'unknown': [{'path': str(self.root), **hold('worktree_list_unknown', 'restore Git worktree enumeration before retirement')}],
                    'protected_branches': [], 'protected_lanes': [], 'set_aside': [], 'kept': [],
                    'forge_evidence': 'not read (worktree inventory unavailable)'}
        lanes = {str(Path(l['path']).resolve()): l for l in registry['lanes']}
        desks = {str(Path(d['path']).resolve()): d for d in registry.get('desks', [])}
        lane_branches = {l['branch']: l for l in registry['lanes']}
        desk_branches = {d['branch']: d for d in registry.get('desks', [])}
        pending = self.pending(events)
        moved_paths = {record['path'] for record in records if any(record.get('locked') == op.get('lock') for op in pending.values())}
        selected = []; kept = []
        restored = restored_subjects(events)
        for record in self.subject_records(registry, records):
            path = record['path']; lane = lanes.get(path); desk = desks.get(path)
            if paths is not None and path not in paths:
                continue
            matched = next((op for op in pending.values() if (
                same_subject(op.get('saved_lane'), lane) or same_subject(op.get('saved_desk'), desk, desk=True)
                or pending_checkout(op, path))), None)
            retained = next((op for op in restored if kept_subject(op, record, lane, desk)), None)
            if matched or path in moved_paths:
                if retained:
                    kept.append({'path': path, 'branch': record.get('branch'), 'lane': lane.get('id') if lane else None,
                                 **hold('restored_kept', release_remedy(retained))})
                continue
            if retained and not ((lane and lane['id'] in selected_lanes) or retained['operation'] in selected_lanes):
                kept.append({'path': path, 'branch': record.get('branch'), 'lane': lane.get('id') if lane else None,
                             **hold('restored_kept', release_remedy(retained))})
            else:
                selected.append({**record, **({'restored_selection': retained['operation']} if retained else {})})
        targets = {self.target(lanes.get(r['path']) or lane_branches.get(r.get('branch')), r.get('branch')) for r in selected}
        repositories = {target: self.repository_for_remote(target[0], repository) for target in targets}
        section = {'candidates': [], 'held': [], 'unknown': [], 'protected_branches': [], 'protected_lanes': [],
                   'forge_evidence': ('read' if any(repositories.values()) else 'not read (repository identity unavailable)')
                   if fetch else 'not read (--no-fetch; local receipts and refs only)'}
        section['kept'] = kept
        section['protected_branches'].extend(item['branch'] for item in kept if item.get('branch'))
        section['protected_lanes'].extend(item['lane'] for item in kept if item.get('lane'))
        section['set_aside'] = [self.retired_view(intent) for intent in pending.values()]
        for intent in pending.values():
            section['protected_branches'].append(intent.get('branch'))
            section['protected_lanes'].append(intent.get('lane'))
        if fetch:
            grouped = {}
            primary = str(Path(records[0]['path']).resolve())
            for record in selected:
                if str(Path(record['path']).resolve()) == primary:
                    continue
                repo = repositories[self.target(lanes.get(record['path']) or lane_branches.get(record.get('branch')), record.get('branch'))]
                if repo and SHA.fullmatch(record.get('HEAD') or ''):
                    grouped.setdefault(repo, set()).add(record['HEAD'])
            for repo, heads in sorted(grouped.items()):
                shas = sorted(heads)
                for offset in range(0, len(shas), 8):
                    try:
                        response = self.api.github_adapter_request(self.root, {
                            'operation': 'delivered_heads', 'repository': repo, 'heads': shas[offset:offset + 8],
                        })
                        if not isinstance(response, dict) or str(response.get('repository') or '').casefold() != repo.casefold():
                            raise SyncwheelError('forge repository identity mismatch')
                        deliveries = response.get('deliveries')
                        if not isinstance(deliveries, list) or any(not isinstance(e, dict) for e in deliveries):
                            raise SyncwheelError('invalid forge delivery evidence')
                        evidence.extend(deliveries)
                    except SyncwheelError:
                        section['forge_evidence'] = 'unknown (forge observation failed)'
        proven = []
        with observed_targets(self.root, targets, fetch) as observations:
            for record in selected:
                path = str(Path(record['path']).resolve())
                try:
                    lane = lanes.get(path) or lane_branches.get(record.get('branch'))
                    desk = desks.get(path) or desk_branches.get(record.get('branch'))
                    item = {'path': path, 'head': record.get('HEAD'), 'branch': record.get('branch'),
                            'lane': lane.get('id') if lane else None, 'generation': identity(lane),
                            'desk': desk, 'desk_generation': identity(desk),
                            'folder_absent': not os.path.lexists(path),
                            'folder_already_absent': not os.path.lexists(path),
                            'restored_selection': record.get('restored_selection')}
                    remote, base = self.target(lane, item['branch'])
                    repo = repositories[(remote, base)]
                    matches = [e for e in evidence if e.get('head') == item['head'] and e.get('base') == base
                               and (not repo or str(e.get('repository') or '').casefold() == repo.casefold())]
                    if matches:
                        section['protected_branches'].append(item['branch'])
                        section['protected_lanes'].append(item['lane'])
                    proof = None
                    for candidate in matches:
                        if not SHA.fullmatch(item.get('head') or ''):
                            continue
                        commit = candidate.get('mergeCommit')
                        observed = observations.get((remote, base))
                        if (not parse_coordination_timestamp(candidate.get('mergedAt'))
                                or not isinstance(commit, str) or not SHA.fullmatch(commit)
                                or type(candidate.get('number')) is not int or not observed):
                            continue
                        if git(observed[0], 'merge-base', '--is-ancestor', commit, observed[1], check=False).returncode == 0:
                            proof = {**candidate, 'target_remote': remote, 'target_branch': base}
                            break
                    if not proof:
                        category = 'held' if desk and item['folder_absent'] else 'unknown'
                        section[category].append({**item, **hold('delivery_unknown', 'verify an exact merged PR head, delivery target and merge ancestry')})
                        continue
                    item['delivery'] = proof
                    proven.append((item, lane, desk))
                except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
                    code = 'worktree_list_unknown' if isinstance(exc, ObservationUnknown) else 'planning_unavailable'
                    section['held'].append({'path': path, **hold(code, f'restore readable worktree evidence and preview again: {exc}')})
                    section['protected_branches'].append(record.get('branch'))
                    affected = lanes.get(path) or lane_branches.get(record.get('branch'))
                    section['protected_lanes'].append(affected.get('id') if affected else None)
        for item, lane, desk in proven:
            try:
                failure = self.prove_local(item, lane, desk, registry)
            except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
                failure = hold('planning_unavailable', f'restore readable worktree evidence and preview again: {exc}')
            section['held' if failure else 'candidates'].append({**item, **(failure or {})})
        return section

    @staticmethod
    def operations(events):
        operations = {}
        stages = {INTENT: 'preparing', TERMINAL: 'set_aside', RESTORING: 'restoring', RESTORED: 'restored'}
        for event in events:
            payload = event.get('payload') or {}
            operation = payload.get('operation')
            if event.get('type') == RELEASED and operation in operations:
                operations[operation]['keep_released'] = True
            if event.get('type') in stages and operation:
                operations[operation] = {**operations.get(operation, {}), **payload,
                                         'state': 'closed_absent' if payload.get('state') == 'closed_absent' else stages[event['type']]}
        return operations

    @staticmethod
    def pending(events):
        return {key: value for key, value in DeliveredWorktrees.operations(events).items()
                if value['state'] not in {'restored', 'closed_absent'}}

    def now(self):
        return datetime.datetime.now(datetime.timezone.utc)

    def checkpoint(self, stage):
        self.api.governed_worktree_cleanup_checkpoint('delivered_' + stage)

    def append_retirement_event(self, kind, payload, key):
        self.api.append_ledger_event(self.root, kind, payload, self.manifest_path, idempotency_key=key)

    def restore_command(self, operation):
        if operation['state'] == 'closed_absent':
            return 'record-only closure; no folder was moved'
        return 'syncwheel worktree restore-retired ' + operation['operation']

    def retired_view(self, operation):
        view = {key: value for key, value in operation.items() if key not in {'saved_lane', 'saved_desk', 'bytes'}}
        return {**view, 'restore_command': self.restore_command(operation),
                'original_reappeared': os.path.lexists(operation['path']) and operation['state'] != 'preparing'}

    def sized_retired_view(self, operation):
        view = self.retired_view(operation)
        source = Path(operation.get('destination') or operation['path'])
        if operation['state'] in {'preparing', 'restoring', 'restored'} and not os.path.lexists(source):
            source = Path(operation['path'])
        size = 0
        pending = [] if operation['state'] == 'closed_absent' else [source]
        try:
            while pending:
                path = pending.pop()
                info = path.lstat()
                if stat.S_ISDIR(info.st_mode):
                    pending.extend(path.iterdir())
                else:
                    size += info.st_size
        except OSError:
            size = None
        return {**view, 'bytes': size}

    def operation_failure(self, operation, detail, code='retirement_held'):
        return {'path': operation['path'], 'operation': operation['operation'], **hold(code,
                f"{detail}; original: {operation['path']}; set aside: {operation.get('destination')}; {self.restore_command(operation)}")}

    def operation_lock(self, operation):
        admin = Path(operation['admin'])
        info = admin.lstat()
        if [info.st_dev, info.st_ino] != operation['admin_identity']:
            raise SyncwheelError('administration identity changed; preserve it')
        if (admin / 'locked').read_text().strip() != operation['lock']:
            raise SyncwheelError('operation lock is missing or foreign; preserve the folder')

    def rename_retirement_folder(self, source, destination):
        descriptors = []
        try:
            for parent in (Path(source).parent, Path(destination).parent):
                descriptors.append(os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW))
            rename_retirement_new(descriptors[0], Path(source).name, descriptors[1], Path(destination).name)
            for descriptor in descriptors:
                os.fsync(descriptor)
        finally:
            for descriptor in descriptors:
                os.close(descriptor)

    def require_checkout(self, operation, path):
        info = Path(path).lstat()
        if not stat.S_ISDIR(info.st_mode) or [info.st_dev, info.st_ino] != operation['checkout_identity']:
            raise SyncwheelError('checkout identity changed; neither folder was touched')
        self.operation_lock(operation)
        pointer = Path(path) / '.git'
        if not pointer.is_file() or pointer.is_symlink():
            raise SyncwheelError('restore the missing original .git pointer before repair')
        if str(self.service.governed_worktree_admin_dir_for_path(path)) != operation['admin']:
            raise SyncwheelError('repair this operation registration from the primary checkout')

    def remove_registration(self, operation, registry, persist):
        for collection, saved in (('lanes', operation.get('saved_lane')), ('desks', operation.get('saved_desk'))):
            if saved:
                matches = [row for row in registry.get(collection, []) if row.get('id', row.get('path')) == saved.get('id', saved.get('path'))]
                if matches and matches != [saved]:
                    raise SyncwheelError('registry generation changed; preserve the registration')
                for row in matches:
                    registry[collection].remove(row)
        persist()

    def release_restored(self, lane=None, selection=None):
        events = self.api.load_ledger_events(self.root, self.manifest_path)
        for operation in restored_subjects(events):
            if same_subject(operation.get('saved_lane'), lane) or operation['operation'] == selection:
                self.append_retirement_event(RELEASED, {'operation': operation['operation']}, operation['operation'] + ':keep-released')

    def set_aside(self, item, registry, persist):
        operation = dict(item, state=item.get('state', 'preparing'))
        if not item.get('operation'):
            lane = next((row for row in registry['lanes'] if row['id'] == item.get('lane')), None)
            desk = next((row for row in registry.get('desks', []) if row['path'] == item['path']), None)
            failure = self.prove_local(item, lane, desk, registry)
            if failure:
                return {**item, **failure}
            if item['folder_absent']:
                usage = self.process_proof(item['path'])
                if usage:
                    return {**item, **usage}
                terminal = {**item, 'operation': uuid.uuid4().hex, 'state': 'closed_absent', 'branch_kept': True,
                            'saved_lane': lane, 'saved_desk': desk}
                self.append_retirement_event(TERMINAL, terminal, terminal['operation'] + ':closed')
                self.release_restored(lane, item.get('restored_selection'))
                self.remove_registration(terminal, registry, persist)
                return terminal
            key = uuid.uuid4().hex
            records = self.records()
            root = self.service.governed_worktree_root(self.manifest, worktrees=records)
            destination = root / ('.retired-' + key) / 'checkout'
            primary = Path(records[0]['path'])
            if destination.is_relative_to(primary) and git(primary, 'check-ignore', '--quiet', '--no-index', '--',
                    str(destination.relative_to(primary)), check=False).returncode:
                raise SyncwheelError('declared retirement root is not already ignored; configure its managed local exclude first')
            admin = self.service.governed_worktree_admin_dir_for_path(item['path'])
            info, checkout = Path(admin).lstat(), Path(item['path']).lstat()
            operation = {**item, 'state': 'preparing', 'operation': key, 'destination': str(destination), 'admin': str(admin),
                         'admin_identity': [info.st_dev, info.st_ino], 'checkout_identity': [checkout.st_dev, checkout.st_ino],
                         'saved_lane': lane, 'saved_desk': desk, 'branch_kept': True,
                         'lock': 'syncwheel-retired:' + key + '; restore: syncwheel worktree restore-retired ' + key}
            self.append_retirement_event(INTENT, operation, key + ':intent')
            self.checkpoint('after_intent')
        for collection, saved in (('lanes', operation.get('saved_lane')), ('desks', operation.get('saved_desk'))):
            if saved and saved not in registry.get(collection, []):
                raise SyncwheelError('saved registry generation changed before setting aside')
        original, destination = Path(operation['path']), Path(operation['destination'])
        if original.exists() and destination.exists():
            raise SyncwheelError('original path reappeared; neither folder was touched')
        if original.exists():
            info = original.lstat()
            if [info.st_dev, info.st_ino] != operation['checkout_identity']:
                raise SyncwheelError('original folder was replaced; preserve both locations')
            admin = Path(operation['admin'])
            if not (admin / 'locked').exists():
                git(self.root, 'worktree', 'lock', '--reason', operation['lock'], str(original))
            self.operation_lock(operation)
            destination.parent.mkdir(mode=0o700, exist_ok=True)
            parent = destination.parent.lstat()
            if parent.st_mode & 0o077 or parent.st_dev != info.st_dev or parent.st_uid != os.geteuid():
                raise SyncwheelError('retirement needs a private directory on the original filesystem')
            usage = self.process_proof(original)
            if usage:
                raise SyncwheelError(usage['remedy'])
            self.checkpoint('before_move')
            self.operation_lock(operation)
            self.rename_retirement_folder(original, destination)
            self.checkpoint('after_rename')
        self.operation_lock(operation)
        git(self.root, 'worktree', 'repair', str(destination))
        self.require_checkout(operation, destination)
        self.checkpoint('after_repair')
        usage = self.process_proof(destination)
        if usage:
            return self.operation_failure(operation, usage['remedy'])
        branch = git(destination, 'symbolic-ref', '-q', 'HEAD', check=False).stdout.strip().removeprefix('refs/heads/') or None
        lane = dict(operation['saved_lane'], path=str(destination), branch=branch) if operation.get('saved_lane') else None
        failure = self.local_probe({'path': str(destination), 'HEAD': operation['head'], **({'branch': branch} if branch else {})}, lane, operation['lock'])
        if failure or (branch and branch != operation.get('branch')):
            self.restore_operation(operation, registry, persist)
            return self.operation_failure(operation, (failure or {}).get('remedy', 'branch changed'))
        git(destination, 'update-ref', '-m', 'syncwheel-retired:' + operation['operation'], '--no-deref', 'HEAD', operation['head'], operation['head'])
        self.checkpoint('after_detach')
        if git(destination, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=none').stdout:
            self.restore_operation(operation, registry, persist)
            return self.operation_failure(operation, 'working state changed during the move')
        delta = {'operation': operation['operation'], 'set_aside_at': self.now().isoformat()}
        self.append_retirement_event(TERMINAL, delta, operation['operation'] + ':set-aside')
        terminal = {**operation, **delta, 'state': 'set_aside'}
        self.checkpoint('after_set_aside')
        self.release_restored(operation.get('saved_lane'), operation.get('restored_selection'))
        self.remove_registration(terminal, registry, persist)
        self.checkpoint('after_registry')
        return terminal

    def restore_operation(self, operation, registry, persist):
        original, destination = Path(operation['path']), Path(operation['destination'])
        present = os.path.lexists(destination)
        source = destination if present else original
        if original.exists() and (present or operation['state'] not in {'preparing', 'restoring'}):
            raise SyncwheelError('original path exists; neither folder was touched')
        for collection, saved in (('lanes', operation.get('saved_lane')), ('desks', operation.get('saved_desk'))):
            if saved and any(not same_subject(saved, row, desk=collection == 'desks') and row.get('id', row.get('path')) == saved.get('id', saved.get('path'))
                             for row in registry.get(collection, [])):
                raise SyncwheelError('registry id was reused; preserve the saved registration')
        info = source.lstat()
        if [info.st_dev, info.st_ino] != operation['checkout_identity']:
            raise SyncwheelError('saved checkout identity changed')
        admin = Path(operation['admin'])
        if not admin.exists():
            raise SyncwheelError('administration is missing; recover its complete directory from backup at '
                + str(admin) + ', then ' + shlex.join(['git', 'worktree', 'repair', str(source)])
                + '; then syncwheel worktree restore-retired ' + operation['operation'] + ' --apply')
        if not (admin / 'locked').exists():
            info = admin.lstat()
            if [info.st_dev, info.st_ino] != operation['admin_identity']:
                raise SyncwheelError('recover the original administration at ' + str(admin)
                                     + '; then syncwheel worktree restore-retired ' + operation['operation'] + ' --apply')
            if str(self.service.governed_worktree_admin_dir_for_path(source)) != str(admin):
                raise SyncwheelError('recover the original .git pointer; then git worktree repair ' + shlex.quote(str(source)))
            git(self.root, 'worktree', 'repair', str(source))
            git(self.root, 'worktree', 'lock', '--reason', operation['lock'], str(source))
        self.operation_lock(operation)
        usage = self.process_proof(source)
        if usage:
            raise SyncwheelError(usage['remedy'])
        restored_lane = operation.get('restored_lane')
        if operation.get('saved_lane') and not restored_lane:
            seconds = self.api.restoration_lease_seconds() if hasattr(self.api, 'restoration_lease_seconds') else self.api.GOVERNED_WORKTREE_DEFAULT_LEASE_SECONDS
            restored_lane = {**operation['saved_lane'], 'lease_expires_at': (self.now() + datetime.timedelta(seconds=seconds)).isoformat()}
        delta = {'operation': operation['operation'], **({'restored_lane': restored_lane} if restored_lane else {})}
        self.append_retirement_event(RESTORING, delta, operation['operation'] + ':restore-intent')
        operation.update(delta)
        self.checkpoint('before_restore_move')
        if source != original:
            self.rename_retirement_folder(source, original)
        git(self.root, 'worktree', 'repair', str(original))
        self.require_checkout(operation, original)
        self.checkpoint('after_restore_move')
        head = git(original, 'rev-parse', 'HEAD').stdout.strip()
        branch = operation.get('branch')
        available = branch and not any(row.get('branch') == branch and Path(row['path']) != original for row in self.records())
        reattached = bool(available and head == operation['head'] and git(self.root, 'rev-parse', '--verify',
                          'refs/heads/' + branch, check=False).stdout.strip() == head)
        if reattached:
            git(original, 'symbolic-ref', '-m', 'syncwheel-retired:' + operation['operation'], 'HEAD', 'refs/heads/' + branch)
        # Undo only our own audit entries. Never rewind external history or stash.
        log = admin / 'logs/HEAD'
        if log.exists():
            lines = log.read_bytes().splitlines(keepends=True)
            prefix = b'\tsyncwheel-retired:' + operation['operation'].encode()
            kept = b''.join(line for line in lines if prefix not in line)
            if kept != b''.join(lines):
                with tempfile.NamedTemporaryFile(dir=log.parent, delete=False) as stream:
                    stream.write(kept); stream.flush(); os.fsync(stream.fileno()); temporary = stream.name
                os.replace(temporary, log)
        for collection, saved in (('lanes', restored_lane), ('desks', operation.get('saved_desk'))):
            if saved:
                registry[collection] = [row for row in registry.get(collection, [])
                                        if not same_subject(operation.get('saved_lane') if collection == 'lanes' else saved,
                                                            row, desk=collection == 'desks')]
                registry[collection].append(saved)
        persist()
        self.checkpoint('before_restore_unlock')
        git(self.root, 'worktree', 'unlock', str(original))
        self.checkpoint('after_restore_unlock')
        result = {**operation, 'reattached': reattached, 'state': 'restored'}
        self.append_retirement_event(RESTORED, {'operation': operation['operation'], 'reattached': reattached}, operation['operation'] + ':restored')
        self.checkpoint('after_restored')
        try:
            destination.parent.rmdir()
        except OSError:
            pass
        return result

    def restore_retired(self, identifier, *, apply=False):
        operations = self.operations(self.api.load_ledger_events(self.root, self.manifest_path))
        matches = [operation for operation in operations.values() if operation['operation'] == identifier]
        if len(matches) != 1:
            raise SyncwheelError('unknown retired worktree id; use gc --delivered to list ids')
        operation = matches[0]
        if operation['state'] == 'closed_absent':
            raise SyncwheelError('this folder was already absent; its record is closed')
        if operation['state'] == 'restored':
            view = self.retired_view(operation) if apply else self.sized_retired_view(operation)
            return {**view, 'applied': apply, 'already_restored': True}
        aliases_present = os.path.lexists(operation['destination'])
        if os.path.lexists(operation['path']) and (aliases_present or operation['state'] not in {'preparing', 'restoring'}):
            raise SyncwheelError('original path exists; neither folder was touched')
        if not apply:
            return {**self.sized_retired_view(operation), 'applied': False}
        with self.service.governed_worktree_registry_lock():
            registry, _ = self.service.load_governed_worktree_registry()
            result = self.restore_operation(operation, registry, self.service.governed_worktree_registry_cas_persister(registry))
            return {**self.retired_view(result), 'applied': True}

    def retire_delivered_worktrees(self, section, lanes=None):
        results, failures = [], []
        events = self.api.load_ledger_events(self.root, self.manifest_path)
        retentions = restored_subjects(events)
        existing = self.pending(events).values()
        selected = lambda operation: not lanes or operation.get('lane') in lanes or operation.get('restored_selection') in lanes
        with self.service.governed_worktree_registry_lock():
            registry, _ = self.service.load_governed_worktree_registry()
            persist = self.service.governed_worktree_registry_cas_persister(registry)
            for operation in existing:
                if not selected(operation):
                    continue
                try:
                    if operation['state'] == 'preparing':
                        if retained_operation(retentions, operation) and not lanes:
                            continue
                        result = self.set_aside(operation, registry, persist)
                        (failures if result.get('code') else results).append(result)
                    elif operation['state'] == 'restoring':
                        self.restore_operation(operation, registry, persist)
                    elif operation['state'] == 'set_aside':
                        self.release_restored(operation.get('saved_lane'), operation.get('restored_selection'))
                        self.remove_registration(operation, registry, persist)
                except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
                    failures.append(self.operation_failure(operation, str(exc)))
            for item in section['candidates']:
                if not selected(item):
                    continue
                try:
                    result = self.set_aside(item, registry, persist)
                    (failures if result.get('code') else results).append(result)
                except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
                    active = next((op for op in self.pending(self.api.load_ledger_events(self.root, self.manifest_path)).values() if op['path'] == item['path']), None)
                    failures.append(self.operation_failure(active, str(exc)) if active else
                                    {'path': item['path'], **hold('retirement_held', str(exc))})
        return {'retired': [self.retired_view(operation) for operation in results], 'failures': failures}
