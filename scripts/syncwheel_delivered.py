"""Receipt-bound, branch-preserving retirement of delivered worktrees."""

import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import stat
import time
import subprocess
import tempfile
import uuid

from syncwheel_contracts import parse_coordination_timestamp
from syncwheel_errors import SyncwheelError, WorktreeObservationUnknown as ObservationUnknown
from syncwheel_retire_copy import (
    inspect_lane_users as require_no_visible_lane_users,
    inspect_lane_users_many as inspect_retirement_users,
    rename_new as rename_retirement_new,
)

SHA = re.compile(r'[0-9a-f]{40}|[0-9a-f]{64}')
OPERATIONS = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer', 'BISECT_LOG')
INTENT = 'delivered_worktree_retirement_intent'
TERMINAL = 'delivered_worktree_retired'
REMOVAL_PREPARED = 'delivered_worktree_removal_prepared'
REFLOG_ANCHORED = 'delivered_worktree_reflog_anchored'
MOVE_PREPARED = 'delivered_worktree_move_prepared'
MOVE_RETURNED = 'delivered_worktree_move_returned'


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


def ignored_hold(path):
    from syncwheel_delivered_inventory import ignored_inventory
    _, failure = ignored_inventory(path, git)
    return failure


def content_hold(path):
    admin = Path(git(path, 'rev-parse', '--absolute-git-dir').stdout.strip())
    if any((admin / name).exists() for name in OPERATIONS):
        return hold('operation_in_progress', 'finish or recover the Git operation before retirement')
    common = Path(git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
    locks = [*admin.glob('*.lock'), *common.glob('*.lock'), *(common / 'refs').rglob('*.lock')]
    if locks:
        return hold('git_lock', 'wait for the Git writer to release its locks')
    for refs in (admin / 'refs', admin / 'logs/refs'):
        if os.path.lexists(refs):
            if refs.is_symlink() or not refs.is_dir():
                return hold('worktree_refs', 'preserve non-directory worktree refs or reflogs')
            def unreadable(error):
                raise error
            for directory, folders, files in os.walk(refs, followlinks=False, onerror=unreadable):
                if files or any((Path(directory) / name).is_symlink() for name in folders):
                    return hold('worktree_refs', 'preserve all worktree-specific refs and reflogs, including malformed entries')
    if git(path, 'for-each-ref', '--format=%(refname)', 'refs/worktree/', 'refs/bisect/', 'refs/rewritten/').stdout.strip():
        return hold('worktree_refs', 'preserve worktree-specific refs before retirement')
    if (admin / 'config.worktree').exists() and (admin / 'config.worktree').stat().st_size:
        return hold('worktree_configuration', 'preserve the worktree-specific configuration before retirement')
    for pseudo in ('ORIG_HEAD', 'FETCH_HEAD', 'AUTO_MERGE', 'MERGE_AUTOSTASH', 'REBASE_HEAD'):
        if (admin / pseudo).exists() and (admin / pseudo).stat().st_size:
            lines = (admin / pseudo).read_text(errors='surrogateescape').splitlines()
            tips = [line.split()[0] if line.split() else '' for line in lines]
            if not tips or any(not SHA.fullmatch(tip) for tip in tips):
                return hold('worktree_pseudoref', 'preserve unreadable ' + pseudo + ' before retirement')
            extra = git(path, 'rev-list', '--objects', *tips, '--not', '--all', 'HEAD',
                        *sorted(reflog_tips(admin / 'logs/HEAD')), check=False)
            if not extra.returncode and extra.stdout.strip() and pseudo == 'AUTO_MERGE':
                # Explicit tree roots are not subtracted by rev-list's negative
                # commit traversal. Test object reachability instead.
                value = git(path, 'rev-parse', '--verify', pseudo).stdout.strip()
                reachable = git(path, 'rev-list', '--objects', '--no-object-names', '--all', 'HEAD',
                                *sorted(reflog_tips(admin / 'logs/HEAD'))).stdout.splitlines()
                if value in reachable:
                    continue
            if extra.returncode or extra.stdout.strip():
                return hold('worktree_pseudoref', 'preserve unique or unreadable ' + pseudo + ' before retirement')
    status = git(path, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=none')
    if status.stdout:
        return hold('dirty', 'commit or preserve tracked and untracked changes before retirement')
    ignored = ignored_hold(path)
    if ignored:
        return ignored
    # Compare through a fresh index: skip-worktree and assume-unchanged cannot hide bytes.
    with tempfile.TemporaryDirectory(prefix='syncwheel-retirement-index-') as directory:
        env = {**os.environ, 'GIT_OPTIONAL_LOCKS': '0', 'GIT_INDEX_FILE': str(Path(directory) / 'index')}
        for args in (['read-tree', '--no-sparse-checkout', 'HEAD'],
                     ['-c', 'core.fsmonitor=false', '-c', 'core.filemode=true',
                      'diff', '--quiet', '--no-ext-diff', '--no-textconv', '--ignore-submodules=none', 'HEAD', '--']):
            result = subprocess.run(['git', '--no-replace-objects', *args], cwd=path, env=env, capture_output=True, timeout=60)
            if result.returncode:
                return hold('dirty', 'restore or preserve changed working bytes before retirement')
    return None


def reflog_tips(path):
    try:
        lines = path.read_text(errors='surrogateescape').splitlines()
    except FileNotFoundError:
        return set()
    tips = set()
    for line in lines:
        fields = line.split(' ', 2)
        if len(fields) < 3 or any(not SHA.fullmatch(v) for v in fields[:2]):
            raise SyncwheelError('unreadable reflog; preserve it before retirement')
        tips.update(v for v in fields[:2] if set(v) != {'0'})
    return tips


def reflog_recovery(path):
    admin = Path(git(path, 'rev-parse', '--absolute-git-dir').stdout.strip())
    tips = reflog_tips(admin / 'logs/HEAD')
    if not tips:
        return []
    branch = git(path, 'symbolic-ref', '-q', 'HEAD', check=False).stdout.strip()
    kept = set()
    if branch.startswith('refs/heads/'):
        common = Path(git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
        kept = reflog_tips(common / 'logs' / branch)
    extra = git(path, 'rev-list', '--children', *sorted(tips), '--not', '--all', 'HEAD', *sorted(kept))
    return [fields[0] for line in extra.stdout.splitlines() if len(fields := line.split()) == 1]


def nested_repository_hold(path, approved):
    def unreadable(error):
        raise error
    try:
        for directory, folders, files in os.walk(path, followlinks=False, onerror=unreadable):
            if 'HEAD' in files and 'objects' in folders and 'refs' in folders:
                bare = git(directory, 'rev-parse', '--is-bare-repository', check=False)
                if bare.returncode or bare.stdout.strip() == 'true':
                    return hold('nested_repository', 'preserve the nested bare Git repository before retirement')
            if '.git' in folders or '.git' in files:
                if Path(directory).resolve() not in approved:
                    return hold('nested_repository', 'preserve the unregistered nested Git repository before retirement')
                if '.git' in folders:
                    folders.remove('.git')
    except OSError:
        return hold('nested_repository_unknown', 'restore visibility of every directory before retirement')
    return None


def submodule_hold(path):
    admin = Path(git(path, 'rev-parse', '--absolute-git-dir').stdout.strip())
    modules = admin / 'modules'
    if modules.exists() and any(modules.iterdir()):
        return hold('submodule_recovery_required', 'preserve submodule administration, including every ref and reflog, outside this worktree before retirement')
    for link in git(path, 'ls-files', '--stage', '-z').stdout.split('\0'):
        if not link.startswith('160000 '):
            continue
        child = Path(path) / link.split('\t', 1)[1]
        if (child / '.git').exists() or (child.exists() and any(child.iterdir())):
            return hold('submodule_recovery_required', 'preserve and deinitialize every initialized submodule and its administration before retirement')
    return nested_repository_hold(path, {Path(path).resolve()})


def moved_retirement_present(intent):
    destination = intent.get('destination')
    return bool(destination and not intent.get('move_returned') and (
        os.path.lexists(destination) or (not os.path.lexists(intent['path'])
        and intent.get('admin') and os.path.lexists(intent['admin']))))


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
        self.unreadable_others = set()
        self.unreadable_processes = set()
        self.legacy_pending = set()
        self.planning_processes = None
        self.defer_process_proof = False
        self.scan_seconds = 0.0
        self.moved_scan_seconds = 0.0

    def records(self):
        try:
            records = self.api.get_worktrees(self.root)
        except SyncwheelError as exc:
            raise ObservationUnknown('Git worktree enumeration failed') from exc
        if not records or not records[0].get('path'):
            raise ObservationUnknown('Git worktree enumeration is unavailable')
        return records

    @contextlib.contextmanager
    def planning_process_checks(self, paths):
        self.planning_processes = inspect_retirement_users(paths) if paths else {}
        try:
            yield
        finally:
            self.planning_processes = None

    @contextlib.contextmanager
    def deferred_process_checks(self):
        self.defer_process_proof = True
        try:
            yield
        finally:
            self.defer_process_proof = False

    def process_proof(self, path, *, fresh=False):
        if self.defer_process_proof and not fresh:
            return None
        started = time.monotonic()
        try:
            result = (require_no_visible_lane_users(path) if fresh or self.planning_processes is None
                      else self.planning_processes[os.path.realpath(os.fspath(path))])
        except SyncwheelError as exc:
            return hold('visible_process', str(exc))
        self.scan_seconds += time.monotonic() - started
        self.unreadable_others.update(result.get('unreadable_others', set()))
        self.unreadable_processes.update(result.get('unreadable', result.get('unreadable_others', set())))
        return hold(result['code'], result['remedy']) if result.get('code') else None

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
            return content_hold(path)
        except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError) as exc:
            return hold('unavailable', f'restore readable Git and worktree state before retirement: {exc}')

    def subject_records(self, registry, records, pending):
        subjects = {str(Path(r['path']).resolve()): dict(r) for r in records}
        branches = dict(line.split(' ', 1) for line in git(
            self.root, 'for-each-ref', '--format=%(refname:strip=2) %(objectname)', 'refs/heads/'
        ).stdout.splitlines())
        for entry in [*registry['lanes'], *registry.get('desks', [])]:
            path = str(Path(entry['path']).resolve())
            subjects.setdefault(path, {'path': path, 'branch': entry['branch'],
                                       'HEAD': branches.get(entry['branch'])})
        for path, intent in pending.items():
            subjects.setdefault(path, {'path': path, 'branch': intent.get('branch'),
                                       'HEAD': branches.get(intent.get('branch')) or intent['head']})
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
            return hold('registration_present', 'inspect the moved, locked or prunable Git registration')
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
            if (not item.get('same_operation') or item.get('folder_already_absent', True)) and (not created or created >= merged):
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
        if item['generation'] != identity(lane) or item.get('desk_generation') != identity(desk):
            return hold('lane_generation_changed', 'preview the changed lane or desk generation again')
        if desk:
            failure = self.desk_probe(item, desk, registry)
            if failure:
                return failure
        if item['folder_absent'] or (item.get('retirement_pending') and not os.path.lexists(item['path'])):
            failure = self.absent_probe(item, lane, desk, registry)
        else:
            record = {'path': item['path'], 'HEAD': item['head']}
            if item.get('branch'):
                record['branch'] = item['branch']
            failure = self.local_probe(record, lane, token)
            if not failure:
                try:
                    admin = Path(git(item['path'], 'rev-parse', '--absolute-git-dir').stdout.strip())
                    item['reflog_commits'] = reflog_recovery(item['path'])
                    last = (admin / 'logs/HEAD').read_text(errors='surrogateescape').splitlines()[-1]
                    if last.split(' ', 2)[1] != item['head']:
                        raise ValueError('reflog does not describe the current HEAD')
                    timestamp = int(last.split('\t')[0].rsplit(' ', 2)[-2])
                    merged = parse_coordination_timestamp(item['delivery']['mergedAt'])
                    if timestamp > merged.timestamp():
                        failure = hold('head_after_merge', 'keep the worktree opened or moved after the merge')
                except (OSError, IndexError, ValueError):
                    failure = hold('reflog_unavailable', 'restore the worktree HEAD reflog before retirement')
        if failure:
            return failure
        if item.get('recovery_ref') and not os.path.lexists(item['path']):
            self.service.verify_governed_worktree_recovery_ref(item['recovery_ref'], item['head'])
        if not failure and not item['folder_absent'] and os.path.lexists(item['path']):
            from syncwheel_delivered_inventory import ignored_inventory
            item['ignored_inventory'], failure = ignored_inventory(item['path'], git)
            if failure:
                return failure
        if item.get('branch') and git(self.root, 'rev-parse', '--verify', 'refs/heads/' + item['branch'],
                                     check=False).stdout.strip() != item['head']:
            return hold('branch_changed', 'preserve the moved branch and preview again')
        return None

    def plan(self, fetch=True, *, paths=None):
        registry, _ = self.service.load_governed_worktree_registry()
        try:
            records = self.records()
        except ObservationUnknown:
            return {'candidates': [], 'held': [], 'unknown': [{'path': str(self.root), **hold('worktree_list_unknown', 'restore Git worktree enumeration before retirement')}],
                    'protected_branches': [], 'protected_lanes': [], 'pending': [], 'completed': [],
                    'forge_evidence': 'not read (worktree inventory unavailable)'}
        try:
            events, evidence, repository = self.evidence_context(fetch)
        except ObservationUnknown:
            return {'candidates': [], 'held': [], 'unknown': [{'path': str(self.root), **hold('worktree_list_unknown', 'restore Git worktree enumeration before retirement')}],
                    'protected_branches': [], 'protected_lanes': [], 'pending': [], 'completed': [],
                    'forge_evidence': 'not read (worktree inventory unavailable)'}
        lanes = {str(Path(l['path']).resolve()): l for l in registry['lanes']}
        desks = {str(Path(d['path']).resolve()): d for d in registry.get('desks', [])}
        lane_branches = {l['branch']: l for l in registry['lanes']}
        desk_branches = {d['branch']: d for d in registry.get('desks', [])}
        pending = self.pending(events)
        moved_pending = [intent for intent in pending.values() if moved_retirement_present(intent)]
        moved_paths = {i[key] for i in moved_pending for key in ('path', 'destination')}
        completed = self.completed_records(events, registry)
        completed_paths = {i['path'] for i in completed}
        selected = [r for r in self.subject_records(registry, records, pending)
                    if r['path'] not in completed_paths | moved_paths and (paths is None or r['path'] in paths)]
        targets = {self.target(lanes.get(r['path']) or lane_branches.get(r.get('branch')), r.get('branch')) for r in selected}
        repositories = {target: self.repository_for_remote(target[0], repository) for target in targets}
        section = {'candidates': [], 'held': [], 'unknown': [], 'protected_branches': [], 'protected_lanes': [],
                   'forge_evidence': ('read' if any(repositories.values()) else 'not read (repository identity unavailable)')
                   if fetch else 'not read (--no-fetch; local receipts and refs only)'}
        section['moved_pending'] = moved_pending
        for intent in moved_pending:
            section['held'].append({**intent, **self.moved_remedy(intent, 'retirement was interrupted while moved')})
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
                    intent = pending.get(path)
                    item = {'path': path, 'head': record.get('HEAD'), 'branch': record.get('branch'),
                            'lane': lane.get('id') if lane else None, 'generation': identity(lane),
                            'desk': desk, 'desk_generation': identity(desk),
                            'folder_absent': not os.path.lexists(path), 'retirement_pending': False,
                            'folder_already_absent': intent.get('folder_already_absent') if intent else not os.path.lexists(path)}
                    same_operation = self.matches_intent(item, intent)
                    item['same_operation'] = same_operation
                    item['retirement_pending'] = same_operation
                    item['folder_already_absent'] = intent.get('folder_already_absent') if same_operation else item['folder_absent']
                    remote, base = self.target(lane, item['branch'])
                    repo = repositories[(remote, base)]
                    matches = [e for e in evidence if e.get('head') == item['head'] and e.get('base') == base
                               and (not repo or str(e.get('repository') or '').casefold() == repo.casefold())]
                    if matches or same_operation:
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
                    if same_operation:
                        item['admin'] = intent.get('admin')
                    proven.append((item, lane, desk, intent))
                except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
                    code = 'worktree_list_unknown' if isinstance(exc, ObservationUnknown) else 'planning_unavailable'
                    section['held'].append({'path': path, **hold(code, f'restore readable worktree evidence and preview again: {exc}')})
                    section['protected_branches'].append(record.get('branch'))
                    affected = lanes.get(path) or lane_branches.get(record.get('branch'))
                    section['protected_lanes'].append(affected.get('id') if affected else None)
        paths_to_scan = [item['path'] for item, _, _, _ in proven
                         if item['path'] != str(Path(records[0]['path']).resolve())]
        paths_to_scan.extend(item['path'] for item in completed)
        verified_completed = []
        with self.planning_process_checks(paths_to_scan):
            for item, lane, desk, intent in proven:
                try:
                    failure = self.prove_local(item, lane, desk, registry, self.owned_lock(intent, item['path']))
                except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
                    failure = hold('planning_unavailable', f'restore readable worktree evidence and preview again: {exc}')
                section['held' if failure else 'candidates'].append({**item, **(failure or {})})
            for item in completed:
                lane, desk = lanes.get(item['path']), desks.get(item['path'])
                try:
                    failure = self.prove_local(item, lane, desk, registry)
                except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
                    failure = hold('planning_unavailable', f'restore readable completed record evidence and preview again: {exc}')
                if failure:
                    section['held'].append({**item, **failure})
                else:
                    verified_completed.append(item)
        section['protected_lanes'].extend(i.get('lane') for i in completed)
        section['protected_branches'].extend(i.get('branch') for i in completed)
        completed = verified_completed
        section['held_pending'] = [intent for path, intent in pending.items()
                                   if any(item['path'] == path and item.get('same_operation')
                                          for item in section['held'] + section['unknown'])]
        section['process_visibility'] = {'unreadable_other_users': len(self.unreadable_others),
                                                   'unreadable_processes': len(self.unreadable_processes), 'scan_seconds': self.scan_seconds, 'moved_scan_seconds': self.moved_scan_seconds}
        section['completed'] = completed
        section['pending'] = [intent for path, intent in pending.items()
                              if any(i['path'] == path and i.get('same_operation') for i in section['candidates'])]
        return section

    @staticmethod
    def pending(events):
        pending = {}
        for event in events:
            payload = event.get('payload') or {}
            path = payload.get('path')
            if event.get('type') == INTENT:
                pending[path] = payload
            elif event.get('type') == REFLOG_ANCHORED and path in pending:
                if pending[path].get('operation') == payload.get('operation'):
                    refs = dict(pending[path].get('reflog_recovery_refs') or {})
                    refs[payload['head']] = payload['ref']
                    pending[path] = {**pending[path], 'reflog_recovery_refs': refs}
            elif event.get('type') == MOVE_PREPARED and path in pending:
                if pending[path].get('operation') == payload.get('operation'):
                    pending[path] = {**pending[path], **payload['move']}
            elif event.get('type') == MOVE_RETURNED and path in pending:
                if pending[path].get('operation') == payload.get('operation'):
                    pending[path] = {**pending[path], 'move_returned': True}
            elif event.get('type') == REMOVAL_PREPARED and path in pending:
                if pending[path].get('operation') == payload.get('operation'):
                    pending[path] = {**pending[path], 'removal': payload['removal']}
            elif event.get('type') == TERMINAL and path in pending:
                if pending[path].get('operation') == payload.get('operation'):
                    pending.pop(path)
        return pending

    def matches_intent(self, item, intent):
        if intent and os.path.lexists(item['path']) and 'admin_identity' not in intent:
            return False
        if intent and (intent.get('move_returned') or ('ignored_inventory' in item and item['ignored_inventory'] != intent.get('ignored_inventory', []))):
            return False
        if not intent or any(item.get(k) != intent.get(k) for k in
                             ('head', 'branch', 'generation', 'desk_generation')):
            return False
        admin = self.service.governed_worktree_admin_dir_for_path(item['path'])
        return str(admin) == intent.get('admin') if os.path.lexists(item['path']) else not (
            intent.get('admin') and os.path.lexists(intent['admin']))

    def owned_lock(self, intent, path):
        if not intent or not os.path.lexists(path):
            return None
        if str(self.service.governed_worktree_admin_dir_for_path(path)) != intent.get('admin'):
            return None
        record = next((r for r in self.records() if str(Path(r['path']).resolve()) == path), {})
        token = record.get('locked')
        return token if token and token in {intent.get('lock'), intent.get('previous_lock')} else None

    def completed_records(self, events, registry):
        completed = {}
        for event in events:
            payload = event.get('payload') or {}
            if event.get('type') == TERMINAL:
                completed[payload['path']] = payload
        result = []
        for path, terminal in completed.items():
            lane = next((l for l in registry['lanes'] if l['id'] == terminal.get('lane')), None)
            desk = next((d for d in registry.get('desks', []) if d['path'] == path), None)
            if not (lane or desk) or os.path.lexists(path):
                continue
            item = {**terminal, 'folder_absent': True, 'same_operation': True}
            if terminal.get('generation') == identity(lane) and terminal.get('desk_generation') == identity(desk):
                result.append(item)
        return result

    def checkpoint(self, stage):
        self.api.governed_worktree_cleanup_checkpoint('delivered_' + stage)

    def append_retirement_event(self, kind, payload, key):
        return self.api.append_ledger_event(self.root, kind, payload, self.manifest_path, idempotency_key=key)

    def cheap_final_probe(self, item, lane, desk, registry, token=None):
        records = self.records()
        current = next((r for r in records if str(Path(r['path']).resolve()) == item['path']), None)
        if (not current or current.get('HEAD') != item['head']
                or current.get('branch') != item.get('branch') or current.get('locked') != token):
            return hold('registration_mismatch', 'restore the unchanged worktree registration and operation lock and preview again')
        usage = self.process_proof(item['path'], fresh=True)
        if usage:
            return usage
        # Every mutable local proof follows the slow scan. Process checks are
        # already deferred here; the last ignored/status calls stay next to remove.
        failure = self.prove_local(item, lane, desk, registry, token)
        if failure:
            return failure
        if item.get('reflog_commits'):
            return hold('head_reflog_recovery_required', 'HEAD reflog changed during the final scan; preview again to anchor its new commits')
        ignored = ignored_hold(item['path'])
        if ignored:
            return ignored
        status = git(item['path'], 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=none')
        if status.stdout:
            return hold('dirty', 'preserve changes written immediately before removal')
        return None

    def release_owned_retirement_lock(self, item, intent):
        token = self.owned_lock(intent, item['path'])
        if token and token.startswith('syncwheel-delivered:'):
            git(self.root, 'worktree', 'unlock', item['path'])
            return True
        return False

    def anchor_retirement_reflog(self, item, intent):
        try:
            refs = intent.setdefault('reflog_recovery_refs', {})
            prefix = 'refs/syncwheel/recovery/delivered-reflog/' + intent['operation'] + '/'
            observed = git(self.root, 'for-each-ref', '--format=%(refname) %(objectname)', prefix).stdout
            recovered = dict(refs)
            for line in observed.splitlines():
                ref, actual = line.split(' ', 1)
                commit = ref[len(prefix):]
                if not SHA.fullmatch(commit) or actual != commit:
                    raise SyncwheelError('reflog recovery ref changed; restore the recorded commit before retrying')
                recovered[commit] = ref
            for commit in item.get('reflog_commits', intent.get('reflog_commits', [])):
                ref = prefix + commit
                self.service.ensure_governed_worktree_recovery_ref(ref, commit)
                recovered[commit] = ref
            for commit, ref in recovered.items():
                self.service.verify_governed_worktree_recovery_ref(ref, commit)
                if refs.get(commit) != ref:
                    self.append_retirement_event(REFLOG_ANCHORED, {
                        'path': item['path'], 'operation': intent['operation'], 'head': commit, 'ref': ref,
                    }, intent['operation'] + ':reflog:' + commit)
                refs[commit] = ref
        except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
            return hold('head_reflog_recovery_required', f'preserve reflog-only commits before retirement: {exc}')
        return None

    def remove_empty_retirement_container(self, intent):
        if intent.get('destination'):
            try:
                Path(intent['destination']).parent.rmdir()
            except OSError:
                pass

    def retirement_lock_proof(self, intent):
        admin = Path(intent['admin'])
        try:
            info = admin.lstat()
            if not stat.S_ISDIR(info.st_mode) or [info.st_dev, info.st_ino] != intent['admin_identity']:
                return self.moved_remedy(intent, 'the administration identity changed; inspect it before recovery')
            if (admin / 'locked').read_text().strip() != intent['lock']:
                return self.moved_remedy(intent, 'the exact operation lock is absent or foreign; inspect its owner before recovery')
        except OSError:
            return self.moved_remedy(intent, 'Git administration or its lock is missing; preserve the folder and recover its original administration explicitly')
        return None

    def rename_retirement_folder(self, source, destination):
        if os.path.lexists(destination):
            raise SyncwheelError('retirement destination exists; neither folder was touched')
        # The no-replace rename also protects the predictable original name
        # during rollback if it reappears after the existence check.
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

    def moved_remedy(self, intent, detail):
        return hold('retirement_moved', f"{detail}; original: {intent['path']}; moved: {intent['destination']}; preserve both locations and resume with gc --apply --delivered")

    def restore_moved_retirement(self, intent):
        original, destination = Path(intent['path']), Path(intent['destination'])
        if os.path.lexists(original):
            return self.moved_remedy(intent, 'the original path exists again; neither folder was touched')
        if not os.path.lexists(destination):
            return self.moved_remedy(intent, 'the moved folder is unavailable; inspect the retained administration')
        observed = destination.lstat()
        if [observed.st_dev, observed.st_ino] != intent['checkout_identity']:
            return self.moved_remedy(intent, 'the moved folder identity changed; neither folder was touched')
        admin = Path(intent['admin'])
        if (intent.get('removal', {}).get('owned_lock_released') and admin.is_dir()
                and not (admin / 'locked').exists()):
            info = admin.lstat()
            if [info.st_dev, info.st_ino] != intent['admin_identity']:
                return self.moved_remedy(intent, 'the administration identity changed')
            locked = git(self.root, 'worktree', 'lock', '--reason', intent['lock'], str(destination), check=False)
            if locked.returncode:
                return self.moved_remedy(intent, 'could not reacquire the released operation lock: ' + locked.stderr.strip())
        failure = self.retirement_lock_proof(intent)
        if failure:
            return failure
        # Rename back before repair: a relative .git pointer might be unreadable
        # at the temporary depth. The native lock protects the administration.
        try:
            self.rename_retirement_folder(destination, original)
            git(self.root, 'worktree', 'repair', str(original))
        except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
            return self.moved_remedy(intent, 'restoration could not be confirmed: ' + str(exc))
        failure = self.retirement_lock_proof(intent)
        if failure:
            return failure
        self.append_retirement_event(MOVE_RETURNED, {'path': intent['path'], 'operation': intent['operation']}, intent['operation'] + ':returned')
        intent['move_returned'] = True
        self.release_owned_retirement_lock(intent, intent)
        self.remove_empty_retirement_container(intent)
        return None

    def moved_local_probe(self, item, intent, lane, desk, registry):
        destination = intent['destination']
        if os.path.lexists(item['path']):
            return self.moved_remedy(intent, 'the original path reappeared')
        observed = Path(destination).lstat()
        if [observed.st_dev, observed.st_ino] != intent['checkout_identity']:
            return self.moved_remedy(intent, 'the moved folder identity changed')
        moved_lane = {**lane, 'path': destination} if lane else None
        moved_desk = {**desk, 'path': destination} if desk else None
        moved = {**item, 'path': destination, 'generation': identity(moved_lane),
                 'desk_generation': identity(moved_desk)}
        failure = self.prove_local(moved, moved_lane, moved_desk, registry, intent['lock'])
        if failure:
            return failure
        if moved.get('ignored_inventory') != intent['ignored_inventory']:
            return hold('ignored_inventory_changed', 'preserve changed generated files before retrying')
        admin = Path(intent['admin'])
        if hashlib.sha256((admin / 'logs/HEAD').read_bytes()).hexdigest() != intent['head_reflog_digest']:
            return hold('head_reflog_changed', 'preserve the changed HEAD reflog before retrying')
        if git(self.root, 'rev-parse', '--verify', 'refs/stash', check=False).stdout != intent['stash_tip']:
            return hold('stash_changed', 'preserve the changed stash before retrying')
        return None

    def remove_folder(self, item, intent, lane, desk, registry):
        failure = self.anchor_retirement_reflog(item, intent)
        if failure:
            return failure
        self.checkpoint('before_final_probe')
        failure = self.cheap_final_probe(item, lane, desk, registry, intent['lock'])
        if failure:
            return failure
        if item['ignored_inventory'] != intent.get('ignored_inventory', []):
            return hold('ignored_inventory_changed', 'preserve changed generated files at ' + item['path'])
        original = Path(item['path'])
        admin = Path(intent['admin'])
        if not intent.get('destination') or intent.get('move_returned'):
            container = original.parent / ('.syncwheel-retirement-' + uuid.uuid4().hex)
            observed = original.lstat()
            move = {'destination': str(container / uuid.uuid4().hex),
                    'checkout_identity': [observed.st_dev, observed.st_ino],
                    'head_reflog_digest': intent.get('head_reflog_digest', hashlib.sha256((admin / 'logs/HEAD').read_bytes()).hexdigest()),
                    'ignored_inventory': item['ignored_inventory'],
                    'stash_tip': intent.get('stash_tip', git(self.root, 'rev-parse', '--verify', 'refs/stash', check=False).stdout),
                    'move_returned': False}
            self.append_retirement_event(MOVE_PREPARED, {'path': item['path'], 'operation': intent['operation'], 'move': move}, intent['operation'] + ':move:' + container.name)
            intent.update(move)
        destination = Path(intent['destination'])
        container = destination.parent
        container.mkdir(mode=0o700, exist_ok=True)
        permissions = container.lstat()
        if (not stat.S_ISDIR(permissions.st_mode) or permissions.st_mode & 0o077
                or permissions.st_uid != os.geteuid() or permissions.st_dev != original.lstat().st_dev):
            return hold('retirement_move_unavailable', 'use a private directory on the original filesystem; the worktree was retained')
        failure = self.retirement_lock_proof(intent)
        if failure:
            return failure
        self.checkpoint('before_move')
        # Recheck after the fault-injection/concurrency boundary as well.
        failure = self.retirement_lock_proof(intent)
        if failure:
            return failure
        try:
            self.rename_retirement_folder(original, destination)
        except (SyncwheelError, OSError) as exc:
            if os.path.lexists(destination):
                restored = self.restore_moved_retirement(intent)
                return restored or hold('retirement_move_unavailable', 'rename durability could not be confirmed; retained at ' + str(original))
            return hold('retirement_move_unavailable', 'atomic rename refused; retain the worktree at ' + str(original) + ': ' + str(exc))
        self.checkpoint('after_rename')
        try:
            git(self.root, 'worktree', 'repair', str(destination))
            failure = self.retirement_lock_proof(intent)
            current = next((r for r in self.records() if Path(r['path']).resolve() == destination.resolve()), {})
            if not failure and (current.get('HEAD') != item['head'] or current.get('branch') != item.get('branch')
                                or current.get('locked') != intent['lock']
                                or str(self.service.governed_worktree_admin_dir_for_path(destination)) != intent['admin']):
                failure = hold('registration_mismatch', 'the moved HEAD, branch, registration or administration changed')
            if failure:
                restored = self.restore_moved_retirement(intent)
                return restored or {**failure, 'remedy': failure['remedy'] + '; retained at ' + str(original)}
        except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
            restored = self.restore_moved_retirement(intent)
            return restored or hold('retirement_move_unavailable', str(exc) + '; retained at ' + str(original))
        self.checkpoint('after_move')
        try:
            scan_before = self.scan_seconds
            failure = self.process_proof(destination, fresh=True)
            self.moved_scan_seconds += self.scan_seconds - scan_before
            self.checkpoint('during_moved_checks')
            if not failure:
                failure = self.moved_local_probe(item, intent, lane, desk, registry)
            if failure:
                restored = self.restore_moved_retirement(intent)
                return restored or {**failure, 'remedy': failure['remedy'] + '; retained at ' + str(original)}
            removal = {'force': False, 'owned_lock_released': True, 'destination': str(destination)}
            intent['removal'] = removal
            self.append_retirement_event(REMOVAL_PREPARED, {'path': item['path'], 'operation': intent['operation'], 'removal': removal}, intent['operation'] + ':plain-removal:' + destination.name)
            self.checkpoint('before_moved_remove')
            if os.path.lexists(original):
                return self.moved_remedy(intent, 'the original path reappeared; neither folder was touched')
            failure = self.retirement_lock_proof(intent)
            if failure:
                return failure
            git(self.root, 'worktree', 'unlock', str(destination))
            self.checkpoint('after_moved_unlock')
            result = git(self.root, 'worktree', 'remove', '--', str(destination), check=False)
            if result.returncode or os.path.lexists(destination):
                return self.moved_remedy(intent, 'Git refused removal; preserve the folder and inspect the lock/registration before recovery: ' + result.stderr.strip())
            return None
        except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
            restored = self.restore_moved_retirement(intent)
            return restored or hold('retirement_failed', str(exc) + '; retained at ' + str(original))

    def retire_delivered_worktrees(self, section, lanes=None, fetch=True, *, recover_moved=True):
        results, failures, unlocked = [], [], []
        held_pending = [i for i in section.get('held_pending', []) if not lanes or i.get('lane') in lanes]
        candidates = {c['path']: c for c in section['candidates'] if not lanes or c['lane'] in lanes}
        for pending in section.get('pending', []):
            if (not lanes or pending.get('lane') in lanes) and pending['path'] not in candidates:
                if not os.path.lexists(pending['path']):
                    candidates[pending['path']] = {**pending, 'folder_absent': True, 'retirement_pending': True}
        for item in candidates.values():
            if item['folder_absent'] and os.path.lexists(item['path']):
                return {'retired': [], 'failures': [{'path': item['path'], **hold('folder_reappeared', 'preview the reappeared folder before any write')}]}
        moved_pending = [i for i in section.get('moved_pending', []) if not lanes or i.get('lane') in lanes]
        completed = [i for i in section.get('completed', []) if not lanes or i.get('lane') in lanes]
        if not candidates and not completed and not held_pending and not moved_pending:
            return {'retired': [], 'failures': []}
        with self.deferred_process_checks(), self.service.governed_worktree_registry_lock():
            registry, _ = self.service.load_governed_worktree_registry()
            persist = self.service.governed_worktree_registry_cas_persister(registry)
            for intent in moved_pending:
                if recover_moved:
                    try:
                        failure = self.restore_moved_retirement(intent)
                        failures.append({'path': intent['path'], **(failure or hold('retirement_restored', 'retained at ' + intent['path'] + '; preview again before retirement'))})
                    except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
                        failures.append({'path': intent['path'], **self.moved_remedy(intent, str(exc))})
            for intent in held_pending:
                try:
                    if self.release_owned_retirement_lock(intent, intent):
                        unlocked.append({'path': intent['path'], 'operation': intent['operation']})
                except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
                    failures.append({'path': intent['path'], **hold('lock_release_failed', str(exc))})
            for terminal in completed:
                try:
                    lane = next((l for l in registry['lanes'] if l['id'] == terminal.get('lane')), None)
                    desk = next((d for d in registry.get('desks', []) if d['path'] == terminal['path']), None)
                    failure = self.prove_local(terminal, lane, desk, registry)
                    if not failure:
                        failure = self.process_proof(terminal['path'], fresh=True)
                    if failure:
                        failures.append({'path': terminal['path'], **failure})
                        continue
                    if lane:
                        registry['lanes'].remove(lane)
                    if desk:
                        registry['desks'].remove(desk)
                    persist()
                    results.append(terminal)
                except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError, ValueError) as exc:
                    failures.append({'path': terminal['path'], **hold('retirement_failed', f'completed record could not be finalized: {exc}')})
            for path, item in sorted(candidates.items()):
                intent = previous = None
                try:
                    events, _, _ = self.evidence_context(False)
                    previous = self.pending(events).get(path)
                    intent = previous if self.matches_intent(item, previous) else None
                    lane = next((l for l in registry['lanes'] if l['id'] == item.get('lane')), None)
                    desk = next((d for d in registry.get('desks', []) if d['path'] == path), None)
                    failure = self.prove_local(item, lane, desk, registry, self.owned_lock(previous, path))
                    if failure:
                        failures.append({'path': path, **failure})
                        continue
                    absent = not os.path.lexists(path)
                    if not intent:
                        admin = None if absent else self.service.governed_worktree_admin_dir_for_path(path)
                        if not absent and admin is None:
                            failures.append({'path': path, **hold('registration_mismatch', 'restore the registered worktree administration')})
                            continue
                        key = uuid.uuid4().hex
                        intent = {**item, 'operation': key, 'lock': 'syncwheel-delivered:' + key,
                                  'reason': 'delivered', 'branch_kept': True,
                                  'folder_already_absent': absent,
                                  'admin': str(admin) if admin else desk['admin'] if desk else None,
                                  'previous_lock': self.owned_lock(previous, path),
                                  'supersedes': previous.get('operation') if previous else None}
                        if not absent:
                            admin_info = Path(admin).lstat()
                            intent['admin_identity'] = [admin_info.st_dev, admin_info.st_ino]
                            intent['head_reflog_digest'] = hashlib.sha256((Path(admin) / 'logs/HEAD').read_bytes()).hexdigest()
                            intent['stash_tip'] = git(self.root, 'rev-parse', '--verify', 'refs/stash', check=False).stdout
                            checkout = Path(path).lstat()
                            container = Path(path).parent / ('.syncwheel-retirement-' + uuid.uuid4().hex)
                            intent.update(destination=str(container / uuid.uuid4().hex),
                                          checkout_identity=[checkout.st_dev, checkout.st_ino], move_returned=False)
                        if not item['branch']:
                            intent['recovery_ref'] = 'refs/syncwheel/recovery/delivered/' + key
                        self.append_retirement_event(INTENT, intent, key + ':intent')
                        self.checkpoint('after_intent')
                    if not absent:
                        admin = self.service.governed_worktree_admin_dir_for_path(path)
                        if str(admin) != intent['admin']:
                            failures.append({'path': path, **hold('registration_mismatch', 'restore the recorded worktree administration')})
                            continue
                        prior_lock = self.owned_lock(intent, path)
                        if prior_lock and prior_lock != intent['lock']:
                            git(self.root, 'worktree', 'unlock', path)
                        locked = git(self.root, 'worktree', 'lock', '--reason', intent['lock'], path, check=False)
                        refreshed = next((r for r in self.records() if str(Path(r['path']).resolve()) == path), {})
                        if refreshed.get('locked') != intent['lock']:
                            failures.append({'path': path, **hold('worktree_locked', locked.stderr.strip())})
                            continue
                        self.checkpoint('after_lock')
                        if intent.get('recovery_ref'):
                            self.service.ensure_governed_worktree_recovery_ref(intent['recovery_ref'], intent['head'])
                        self.checkpoint('after_recovery_anchor')
                    self.checkpoint('before_remove')
                    failure = self.prove_local(item, lane, desk, registry, intent.get('lock'))
                    if failure:
                        failures.append({'path': path, **failure})
                        continue
                    if absent:
                        failure = self.anchor_retirement_reflog(item, intent)
                        if not failure:
                            failure = self.process_proof(path, fresh=True)
                        if failure:
                            failures.append({'path': path, **failure})
                            continue
                    else:
                        failure = self.remove_folder(item, intent, lane, desk, registry)
                        if failure:
                            failures.append({'path': path, **failure})
                            continue
                    self.checkpoint('after_remove')
                    terminal = {**intent, 'pr_number': intent['delivery']['number'],
                                'merge_commit': intent['delivery']['mergeCommit']}
                    if lane:
                        self.append_retirement_event('governed_worktree_reaped', terminal, intent['operation'] + ':lane-terminal')
                        self.checkpoint('after_lane_terminal')
                    self.append_retirement_event(TERMINAL, terminal, intent['operation'] + ':terminal')
                    self.remove_empty_retirement_container(intent)
                    self.checkpoint('after_terminal')
                    if lane:
                        registry['lanes'].remove(lane)
                    if desk:
                        registry['desks'].remove(desk)
                    if lane or desk:
                        persist()
                    self.checkpoint('after_registry')
                    results.append(terminal)
                except (SyncwheelError, OSError, subprocess.SubprocessError, UnicodeError) as exc:
                    code = 'retirement_failed'
                    remedy = str(exc)
                    try:
                        registered = any(str(Path(r['path']).resolve()) == path for r in self.records())
                        if os.path.lexists(path) and not registered:
                            code = 'retirement_folder_remaining'
                            remedy = ('Git registration is gone but the folder remains; preserve its files, repair '
                                      'permissions, then explicitly reconcile the remaining folder before retrying gc')
                        elif 'recovery_ref_moved' in str(exc):
                            code = 'recovery_ref_moved'
                    except ObservationUnknown:
                        code = 'worktree_list_unknown'
                        remedy = 'restore Git worktree enumeration before retrying'
                    failures.append({'path': path, 'code': code, 'remedy': remedy})
                finally:
                    cleanup = intent or previous
                    if cleanup:
                        try:
                            self.release_owned_retirement_lock(item, cleanup)
                            if os.path.lexists(path):
                                self.remove_empty_retirement_container(cleanup)
                        except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
                            failures.append({'path': path, **hold('lock_release_failed', str(exc))})
        return {'retired': results, 'failures': failures, 'unlocked_pending': unlocked,
                'process_visibility': {'unreadable_other_users': len(self.unreadable_others),
                                                   'unreadable_processes': len(self.unreadable_processes), 'scan_seconds': self.scan_seconds, 'moved_scan_seconds': self.moved_scan_seconds}}
