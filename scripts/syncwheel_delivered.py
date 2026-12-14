"""Receipt-bound, branch-preserving retirement of delivered worktrees."""

import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile

from syncwheel_contracts import parse_coordination_timestamp
from syncwheel_errors import SyncwheelError
from syncwheel_retire_copy import require_no_visible_lane_users

SHA = re.compile(r'[0-9a-f]{40}|[0-9a-f]{64}')
CACHES = {'__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', 'node_modules'}
OPERATIONS = ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer', 'BISECT_LOG')
INTENT = 'delivered_worktree_retirement_intent'
TERMINAL = 'delivered_worktree_retired'


def git(path, *args, check=True):
    result = subprocess.run(
        ['git', '--no-replace-objects', '-c', 'core.fsmonitor=false', '-c', 'core.untrackedCache=false', *args],
        cwd=path, text=True, capture_output=True, timeout=60,
        env={**os.environ, 'GIT_OPTIONAL_LOCKS': '0'},
    )
    if check and result.returncode:
        raise SyncwheelError(result.stderr.strip() or 'delivered worktree Git observation failed')
    return result


def hold(code, remedy):
    return {'code': code, 'remedy': remedy}


def cache_path(name):
    parts = Path(name).parts
    return bool(set(parts) & CACHES) or name.endswith('.pyc')


def content_hold(path):
    admin = Path(git(path, 'rev-parse', '--absolute-git-dir').stdout.strip())
    if any((admin / name).exists() for name in OPERATIONS):
        return hold('operation_in_progress', 'finish or recover the Git operation before retirement')
    common = Path(git(path, 'rev-parse', '--path-format=absolute', '--git-common-dir').stdout.strip())
    locks = [*admin.glob('*.lock'), *common.glob('*.lock'), *(common / 'refs').rglob('*.lock')]
    if locks:
        return hold('git_lock', 'wait for the Git writer to release its locks')
    status = git(path, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=none')
    if status.stdout:
        return hold('dirty', 'commit or preserve tracked and untracked changes before retirement')
    ignored = git(path, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z').stdout
    if any(not cache_path(name) for name in ignored.split('\0') if name):
        return hold('ignored_content', 'preserve ignored files other than regenerable caches before retirement')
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


def submodule_hold(path):
    links = git(path, 'ls-files', '--stage', '-z').stdout.split('\0')
    for link in links:
        if not link.startswith('160000 '):
            continue
        name = link.split('\t', 1)[1]
        child = Path(path) / name
        if not (child / '.git').exists():
            if child.exists() and any(child.iterdir()):
                return hold('submodule_recovery_required', 'preserve files in the uninitialized submodule')
            continue
        try:
            if content_hold(child) or git(child, 'rev-parse', '--verify', 'refs/stash', check=False).returncode == 0:
                raise SyncwheelError('submodule has local state')
            refs = git(child, 'for-each-ref', '--format=%(refname)', 'refs/').stdout.splitlines()
            local = [ref for ref in refs if not ref.startswith('refs/remotes/')]
            remote = [ref for ref in refs if ref.startswith('refs/remotes/')]
            for ref in ['HEAD', *local]:
                if not remote or git(child, 'rev-list', ref, '--not', *remote).stdout.strip():
                    raise SyncwheelError('submodule has unpublished refs')
            if submodule_hold(child):
                raise SyncwheelError('nested submodule has local state')
        except (SyncwheelError, OSError, subprocess.SubprocessError):
            return hold('submodule_recovery_required', 'publish or preserve all submodule refs, stashes and local state first')
    return None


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

    def records(self):
        return self.api.get_worktrees(self.root)

    def evidence_context(self, fetch):
        events = self.api.load_ledger_events(self.root, self.manifest_path)
        evidence = receipt_evidence(events)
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
        return (stack.get('target_remote') or defaults.get('publication_remote') or defaults.get('remote', 'origin'),
                stack.get('target_branch') or defaults['base_branch'])

    def local_probe(self, record, lane, token=None):
        path = Path(record['path']).resolve()
        records = self.records()
        if path == Path(records[0]['path']).resolve():
            return hold('primary_checkout', 'keep the primary checkout')
        if Path.cwd().resolve().is_relative_to(path):
            return hold('current_directory', 'leave the worktree directory before retirement')
        current = next((r for r in records if Path(r['path']).resolve() == path), None)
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
        try:
            require_no_visible_lane_users(path)
        except SyncwheelError as exc:
            return hold('visible_process', str(exc))
        try:
            failure = submodule_hold(path)
            if failure:
                return failure
            return content_hold(path)
        except (SyncwheelError, OSError, subprocess.SubprocessError) as exc:
            return hold('unavailable', f'restore readable Git and worktree state before retirement: {exc}')

    def plan(self, fetch=True, *, paths=None):
        registry, _ = self.service.load_governed_worktree_registry()
        events, evidence, repository = self.evidence_context(fetch)
        records = self.records()
        lanes = {str(Path(l['path']).resolve()): l for l in registry['lanes']}
        by_branch = {l['branch']: l for l in registry['lanes']}
        pending = self.pending(events)
        pending = {p: v for p, v in pending.items() if not v.get('completed') or any(l['id'] == v.get('lane') for l in registry['lanes'])}
        selected = [(r, lanes.get(str(Path(r['path']).resolve())) or by_branch.get(r.get('branch')))
                    for r in records if paths is None or str(Path(r['path']).resolve()) in paths]
        targets = {self.target(l, r.get('branch')) for r, l in selected}
        repositories = {target: self.repository_for_remote(target[0], repository) for target in targets}
        section = {'candidates': [], 'held': [], 'unknown': [],
                   'protected_branches': [], 'protected_lanes': [],
                   'forge_evidence': ('read' if any(repositories.values()) else 'not read (repository identity unavailable)')
                   if fetch else 'not read (--no-fetch; local receipts and refs only)'}
        if fetch:
            grouped = {}
            for record, lane in selected:
                repo = repositories[self.target(lane, record.get('branch'))]
                if repo and SHA.fullmatch(record.get('HEAD', '')):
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
        with observed_targets(self.root, targets, fetch) as observations:
            for record, lane in selected:
                item = {'path': record['path'], 'head': record.get('HEAD'), 'branch': record.get('branch'),
                        'lane': lane.get('id') if lane else None, 'generation': identity(lane)}
                intent = pending.get(str(Path(record['path']).resolve()))
                token = intent.get('lock') if intent else None
                remote, base = self.target(lane, record.get('branch'))
                if any(e.get('head') == item['head'] and e.get('base') == base for e in evidence) or intent:
                    section['protected_branches'].append(item['branch'])
                    section['protected_lanes'].append(item['lane'])
                failure = self.local_probe(record, lane, token)
                if failure:
                    section['held'].append({**item, **failure})
                    continue
                remote, base = self.target(lane, record.get('branch'))
                repository = repositories[(remote, base)]
                matches = [e for e in evidence if e.get('head') == item['head'] and e.get('base') == base
                           and (not repository or str(e.get('repository') or '').casefold() == repository.casefold())]
                proof = None
                for candidate in matches:
                    merged = parse_coordination_timestamp(candidate.get('mergedAt'))
                    commit = candidate.get('mergeCommit')
                    if not merged or not isinstance(commit, str) or not SHA.fullmatch(commit) or type(candidate.get('number')) is not int:
                        continue
                    observed = observations.get((remote, base))
                    if not observed or git(observed[0], 'merge-base', '--is-ancestor', commit, observed[1], check=False).returncode:
                        continue
                    try:
                        admin = Path(git(record['path'], 'rev-parse', '--absolute-git-dir').stdout.strip())
                        last = (admin / 'logs/HEAD').read_text().splitlines()[-1]
                        if last.split(' ', 2)[1] != item['head']:
                            raise ValueError('reflog does not describe the current HEAD')
                        timestamp = int(last.split('\t')[0].rsplit(' ', 2)[-2])
                    except (OSError, IndexError, ValueError):
                        failure = hold('reflog_unavailable', 'restore the worktree HEAD reflog before retirement')
                        break
                    if timestamp > merged.timestamp():
                        failure = hold('head_after_merge', 'keep the worktree opened or moved after the merge')
                        break
                    proof = {**candidate, 'target_remote': remote, 'target_branch': base}
                    break
                if failure:
                    section['held'].append({**item, **failure})
                elif proof:
                    section['candidates'].append({**item, 'delivery': proof})
                else:
                    section['unknown'].append({**item, **hold('delivery_unknown', 'verify an exact merged PR head, delivery target and merge ancestry')})
        section['protected_branches'].extend((e.get('payload') or {}).get('branch') for e in events if e.get('type') == TERMINAL)
        section['pending'] = list(pending.values())
        return section

    @staticmethod
    def pending(events):
        pending = {}
        for event in events:
            payload = event.get('payload') or {}
            if event.get('type') == INTENT:
                pending[payload['path']] = payload
            elif event.get('type') == TERMINAL:
                pending[payload['path']] = {**payload, 'completed': True}
        return pending

    def checkpoint(self, stage):
        self.api.governed_worktree_cleanup_checkpoint('delivered_' + stage)

    def append_retirement_event(self, kind, payload, key):
        return self.api.append_ledger_event(self.root, kind, payload, self.manifest_path, idempotency_key=key)

    def retire_delivered_worktrees(self, section, lanes=None, fetch=True):
        results, failures = [], []
        paths = {str(Path(c['path']).resolve()) for c in section['candidates'] if not lanes or c['lane'] in lanes}
        paths.update(p['path'] for p in section.get('pending', []) if not lanes or p.get('lane') in lanes)
        with self.service.governed_worktree_registry_lock():
            registry, _ = self.service.load_governed_worktree_registry()
            persist = self.service.governed_worktree_registry_cas_persister(registry)
            for path in sorted(paths):
                events = self.api.load_ledger_events(self.root, self.manifest_path)
                intent = self.pending(events).get(path)
                lane = next((l for l in registry['lanes'] if l['id'] == (intent or {}).get('lane')
                             or str(Path(l['path']).resolve()) == path), None)
                if intent and intent['generation'] != identity(lane):
                    failures.append({'path': path, **hold('lane_generation_changed', 'restore the recorded lane generation before resuming')})
                    continue
                records = self.records()
                record = next((r for r in records if str(Path(r['path']).resolve()) == path), None)
                if record:
                    current = next((c for c in self.plan(fetch, paths={path})['candidates'] if str(Path(c['path']).resolve()) == path), None)
                    original = next((c for c in section['candidates'] if str(Path(c['path']).resolve()) == path), None)
                    if not current or (original and (current['head'], current['generation']) != (original['head'], original['generation'])):
                        failures.append({'path': path, **hold('proof_changed', 'inspect the new retirement preview before retrying')})
                        continue
                    if intent and (intent['head'], intent['branch']) != (current['head'], current['branch']):
                        failures.append({'path': path, **hold('proof_changed', 'restore the recorded head and branch before resuming')})
                        continue
                    admin = self.service.governed_worktree_admin_dir_for_path(path)
                    if admin is None or (intent and str(admin) != intent['admin']):
                        failures.append({'path': path, **hold('registration_mismatch', 'restore the recorded worktree administration before resuming')})
                        continue
                    if not intent:
                        key = hashlib.sha256(json.dumps(current, sort_keys=True).encode()).hexdigest()
                        intent = {**current, 'path': path, 'operation': key, 'lock': 'syncwheel-delivered:' + key,
                                  'reason': 'delivered', 'branch_kept': True,
                                  'admin': str(admin)}
                        if not current['branch']:
                            intent['recovery_ref'] = 'refs/syncwheel/recovery/delivered/' + key
                        self.append_retirement_event(INTENT, intent, key + ':intent')
                        self.checkpoint('after_intent')
                    lock = git(self.root, 'worktree', 'lock', '--reason', intent['lock'], path, check=False)
                    refreshed = next((r for r in self.records() if str(Path(r['path']).resolve()) == path), {})
                    if refreshed.get('locked') != intent['lock']:
                        failures.append({'path': path, **hold('worktree_locked', lock.stderr.strip())})
                        continue
                    self.checkpoint('after_lock')
                    if intent.get('recovery_ref'):
                        self.service.ensure_governed_worktree_recovery_ref(intent['recovery_ref'], intent['head'])
                    self.checkpoint('after_recovery_anchor')
                    self.checkpoint('before_remove')
                    failure = self.local_probe(record, lane, intent['lock'])
                    if not failure:
                        final = next((c for c in self.plan(fetch, paths={path})['candidates'] if str(Path(c['path']).resolve()) == path), None)
                        if not final or final['head'] != intent['head'] or final['generation'] != intent['generation']:
                            failure = hold('proof_changed', 'delivery proof changed immediately before removal')
                    if failure:
                        git(self.root, 'worktree', 'unlock', path, check=False)
                        failures.append({'path': path, **failure})
                        continue
                    git(self.root, 'worktree', 'remove', '--force', '--force', '--', path)
                    self.checkpoint('after_remove')
                elif not intent or Path(path).exists() or Path(intent['admin']).exists():
                    failures.append({'path': path, **hold('registration_mismatch', 'inspect the interrupted retirement registration')})
                    continue
                if intent.get('branch') and git(self.root, 'rev-parse', '--verify', 'refs/heads/' + intent['branch'], check=False).stdout.strip() != intent['head']:
                    failures.append({'path': path, **hold('branch_changed', 'inspect the retained branch before completing retirement')})
                    continue
                terminal = {**intent, 'pr_number': intent['delivery']['number'],
                            'merge_commit': intent['delivery']['mergeCommit']}
                if lane:
                    self.append_retirement_event('governed_worktree_reaped', terminal, intent['operation'] + ':lane-terminal')
                    self.checkpoint('after_lane_terminal')
                self.append_retirement_event(TERMINAL, terminal, intent['operation'] + ':terminal')
                self.checkpoint('after_terminal')
                if lane:
                    registry['lanes'].remove(lane)
                    persist()
                self.checkpoint('after_registry')
                results.append(terminal)
        return {'retired': results, 'failures': failures}
