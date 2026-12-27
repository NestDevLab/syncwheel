"""Optional candidate gates and explicit, SHA-bound validation receipts.

Receipts record evidence supplied by an operator; they do not execute commands,
claim CI success or grant authority. Forge requirements remain in the merge owner.
Installation smoke is release evidence, never a circular merge prerequisite.
"""

import copy
import json
import re
from pathlib import Path

from syncwheel_errors import SyncwheelError
from syncwheel_manifest import INTEGRATION_MEMBERSHIP_REQUIRED
from syncwheel_policy import FIELD_VALUES, resolve_preferences
from syncwheel_worktree_policy import lane_document

EVIDENCE_KEY = 'execution_evidence'
KINDS = ('tests', 'review', 'installation_smoke')


def resolve_context(global_document, profile, *, lane=None, lane_generation,
                    checkout_path=None, load_lanes=None, normalize_path=None, current_context=True):
    if lane is None and current_context and load_lanes is not None:
        matches = [item for item in load_lanes()
                   if item.get('state') != 'reaped'
                   and normalize_path(item['path']) == checkout_path]
        if len(matches) > 1:
            raise SyncwheelError('current checkout has ambiguous governed lane registration')
        lane = matches[0] if matches else None
    selected, binding = {}, None
    if lane is not None:
        selected, binding = lane_document(profile, {
            'id': lane['id'], 'generation_token': lane_generation(lane),
        })
    result = resolve_preferences(global_document, profile, selected)
    if binding:
        result['lane_binding'] = binding
    return result


def normalize_receipt(value):
    if not isinstance(value, dict):
        raise SyncwheelError('execution evidence receipt must be an object')
    head = value.get('head_sha')
    kind = value.get('kind')
    if type(value.get('schema_version')) is not int or value['schema_version'] != 1 or kind not in KINDS:
        raise SyncwheelError('unsupported execution evidence receipt schema or kind')
    if not isinstance(head, str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', head):
        raise SyncwheelError('execution evidence requires the exact candidate head_sha')
    for field in ('source', 'reference', 'verified_by'):
        if not isinstance(value.get(field), str) or not value[field].strip():
            raise SyncwheelError('execution evidence requires ' + field)
    if value.get('outcome') != 'success':
        raise SyncwheelError('only successful verified evidence can satisfy a gate')
    if kind == 'tests' and value.get('scope') not in ('targeted', 'extended'):
        raise SyncwheelError('test evidence requires targeted or extended scope')
    if kind == 'review':
        if value.get('scope') not in ('sensitive', 'all'):
            raise SyncwheelError('review evidence requires sensitive or all scope')
        for field in ('reviewer', 'author'):
            if not isinstance(value.get(field), str) or not value[field].strip():
                raise SyncwheelError('review evidence requires ' + field)
        if value['reviewer'].casefold() == value['author'].casefold():
            raise SyncwheelError('review evidence must come from an independent reviewer')
    if kind == 'installation_smoke':
        digest = value.get('package_sha256')
        if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
            raise SyncwheelError('installation smoke requires the actual installed package_sha256')
        if value.get('installed') is not True:
            raise SyncwheelError('installation smoke must exercise the installed package')
    return copy.deepcopy(value)


def record_receipts(profile, receipts):
    proposed = copy.deepcopy(profile)
    evidence = proposed.setdefault(EVIDENCE_KEY, {})
    if not isinstance(evidence, dict):
        raise SyncwheelError('execution_evidence must be an object')
    for raw in receipts:
        receipt = normalize_receipt(raw)
        bucket = evidence.setdefault(receipt['head_sha'], {})
        if not isinstance(bucket, dict):
            raise SyncwheelError('candidate execution evidence must be an object')
        existing = bucket.get(receipt['kind'])
        if existing is not None and existing != receipt:
            raise SyncwheelError('execution evidence collision for this head and kind; retain the original receipt')
        bucket[receipt['kind']] = receipt
    return proposed


def evidence_for(profile, head):
    evidence = profile.get(EVIDENCE_KEY, {})
    if not isinstance(evidence, dict) or not isinstance(evidence.get(head, {}), dict):
        raise SyncwheelError('invalid execution evidence store')
    selected = {}
    for kind, raw in evidence.get(head, {}).items():
        receipt = normalize_receipt(raw)
        if kind != receipt['kind'] or receipt['head_sha'] != head:
            raise SyncwheelError('execution evidence identity mismatch')
        selected[kind] = receipt
    return selected


def ci_check_matches_receipt(receipt, check):
    if check.get('name') == receipt['reference']:
        return True

    # Older receipts may have a descriptive reference and a structured job
    # identity. Match that identity to the live forge observation instead.
    run_id = receipt.get('ci_run_id')
    job_id = receipt.get('verified_job')
    declared_checks = receipt.get('required_checks')
    if (type(run_id) is not int or run_id < 1 or type(job_id) is not int or job_id < 1
            or check.get('runId') != run_id or check.get('checkRunId') != job_id
            or not isinstance(declared_checks, list)):
        return False
    matching = [item for item in declared_checks
                if isinstance(item, dict) and item.get('job') == job_id]
    return (len(matching) == 1 and matching[0].get('name') == check.get('name')
            and isinstance(check.get('name'), str) and bool(check['name'].strip())
            and matching[0].get('conclusion') == 'success')


def candidate_gates(report, profile, head, *, sensitive=True, checks=(), successful_check=None):
    """Return optional blockers and consumed evidence, without changing any floor."""
    policy = report['effective']
    receipts = evidence_for(profile, head)
    blockers, consumed = [], {}
    tests = policy['tests']
    if tests != 'legacy' and tests != 'off':
        receipt = receipts.get('tests')
        valid = receipt is not None and (tests != 'extended' or receipt['scope'] == 'extended')
        # A CI receipt names an existing check, whose exact-head live observation
        # must still succeed; local verified receipts carry their original source.
        if valid and receipt['source'] == 'ci':
            valid = successful_check is not None and any(
                check.get('headSha') == head and ci_check_matches_receipt(receipt, check)
                and successful_check(check, head)
                for check in checks if isinstance(check, dict))
        if valid:
            consumed['tests'] = receipt
        else:
            blockers.append({'code': ('extended_test_evidence_missing' if tests == 'extended'
                                      else 'targeted_test_evidence_missing'),
                             'detail': 'record successful test evidence for the exact candidate SHA'})
    review = policy['independent_review']
    if review == 'required' or (review == 'sensitive' and sensitive):
        receipt = receipts.get('review')
        if receipt is not None and (review != 'required' or receipt['scope'] == 'all'):
            consumed['review'] = receipt
        else:
            blockers.append({'code': 'independent_review_evidence_missing',
                             'detail': 'record independent review evidence for the exact candidate SHA'})
    return blockers, consumed


def release_status(report, profile, head):
    if head is not None and (not isinstance(head, str) or not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', head)):
        raise SyncwheelError('release status requires the exact candidate SHA')
    receipts = evidence_for(profile, head)
    required = report['effective']['installation_smoke'] == 'required'
    smoke = receipts.get('installation_smoke')
    return {'head_sha': head, 'required': required, 'evidence': smoke,
            'status': 'pending' if required and smoke is None else 'complete'}


def run_evidence_command(args, *, profile, write_profile, report):
    if args.policy_action == 'record':
        receipts = []
        for name in args.receipt:
            try:
                receipts.append(json.loads(Path(name).read_text()))
            except (OSError, ValueError) as exc:
                raise SyncwheelError('cannot read execution evidence receipt: ' + str(exc)) from exc
        proposed = record_receipts(profile, receipts)
        result = {'applied': False, 'proposed': proposed,
                  'notice': 'operator-verified evidence recorded; no command was executed'}
        if args.apply:
            write_profile(proposed)
            result['applied'] = True
    else:
        result = release_status(report, profile, args.head)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get('status') != 'pending' else 1


def apply_required_floor(report, floor, *, authority):
    result = copy.deepcopy(report)
    result['floor'] = dict(floor)
    for field, minimum in floor.items():
        current = result['effective'][field]
        if current == 'legacy' or FIELD_VALUES[field].index(current) < FIELD_VALUES[field].index(minimum):
            result['effective'][field] = minimum
            result['sources'][field] = 'floor'
            result['provenance'][field] = {
                'scope': 'floor', 'kind': 'mandatory', 'authority': authority,
                'requested_provenance': result['provenance'][field],
            }
    return result


def sensitive_paths(paths):
    # Instructions and unknown files are sensitive. Ordinary documentation-only
    # changes may omit the optional sensitive review.
    instruction_names = {'AGENT.md', 'AGENTS.md', 'SKILL.md'}
    instruction_directories = {
        'instructions', 'rules', 'roles', 'subagents', 'fragments', 'skills',
        '.agents', '.codex', '.claude', '.openclaw', '.hermes', '.github',
    }
    return any(Path(path).name in instruction_names
               or any(part in instruction_directories for part in Path(path).parts[:-1])
               or not path.endswith(('.md', '.rst', '.txt')) for path in paths)


def merge_preferences(report, profile):
    """Expose private legacy defaults as fallbacks, never mandatory authority."""
    declared = profile.get('github_pr_merge')
    if declared is None:
        return report
    if not isinstance(declared, dict):
        raise SyncwheelError('github_pr_merge must be an object')
    result = copy.deepcopy(report)
    previous = {}
    for field, key, default in (('checks', 'checks', 'all'),
                                ('integration_validation', 'integration', 'required')):
        value = declared.get(key, default)
        if value not in FIELD_VALUES[field]:
            raise SyncwheelError('invalid legacy merge preference: ' + key)
        inherited = result['effective'][field] == 'legacy'
        previous[field] = {'value': value, 'source': 'github_pr_merge.' + key,
                           'overridden': not inherited}
        if inherited:
            result['effective'][field] = value
            result['sources'][field] = 'legacy_merge_policy'
            result['provenance'][field] = {
                'scope': 'repo', 'kind': 'legacy-merge-policy', 'field': key,
            }
    result['legacy_merge_preferences'] = previous
    return result


def operational_selected(report):
    from syncwheel_policy import PR_GUARD_DEFAULTS, WORKTREE_FIELDS
    return any(detail.get('kind') in {'preset', 'override'}
               for field, detail in report['provenance'].items() if field not in WORKTREE_FIELDS and field not in PR_GUARD_DEFAULTS)


def optional_merge_policy(policy, *, operational):
    result = copy.deepcopy(policy)
    if operational:
        # These private historical filters are not repository/forge authority.
        # Live principal permissions, repo identity and required rules remain
        # with the merge owner and cannot be supplied by a local receipt.
        result['allowed_bypasses'] = []
        result.pop('pr_authors', None)
        result.pop('commit_authors', None)
        result.pop('merge_actors', None)
    return result


def candidate_checks(checks, head):
    """Separate proven other-revision checks; malformed provenance stays blocking.

    The forge observes one PR/composition candidate. This is not a workflow-name
    allowlist and never discards an unknown revision as if it were unrelated.
    """
    relevant, unrelated = [], []
    for check in checks:
        revision = check.get('headSha') if isinstance(check, dict) else None
        proven_other = (isinstance(revision, str)
                        and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', revision)
                        and revision != head)
        (unrelated if proven_other else relevant).append(check)
    return relevant, unrelated


def check_matches_candidate(check, head):
    return isinstance(check, dict) and check.get('headSha') == head


def primary_projection_findings(primary, integration_validation='required', *, authorized_target=False):
    """A PR's optional staging layout is observable, never synthetic Git state."""
    if primary['compliant']:
        return [], []
    detail = (
        f"primary worktree branch mismatch at {primary['path']}: "
        f"expected one of {primary['expected_branches']!r}, found {primary['branch']!r}"
    )
    advisory = integration_validation == 'advisory'
    return ([] if advisory and authorized_target else [detail], [detail] if advisory else [])


def integration_findings(manifest, stack, integration_validation, *, branch_available, missing):
    """Decide integration gates from observed refs; membership is a separate floor."""
    integration = manifest.get('integration') or {}
    member = stack.get('id') in integration.get('stacks', [])
    if manifest['defaults'].get('integration_membership') == INTEGRATION_MEMBERSHIP_REQUIRED and not member:
        return [{'code': 'integration_membership',
                 'detail': 'stack is not present in required integration'}], []
    if not member:
        return [], []
    if not branch_available and integration_validation != 'advisory':
        return [{'code': 'integration_missing', 'detail': 'integration branch is missing'}], []
    if missing or not branch_available:
        if integration_validation == 'advisory':
            detail = (
                f"{len(missing)} stack commit(s) are absent from {integration.get('branch')}; "
                'the merge policy declares integration validation advisory'
            ) if branch_available else (
                'integration branch is missing; the merge policy declares integration '
                'validation advisory and delivery is evaluated against the actual PR checks'
            )
            return [], [{'code': 'integration_not_validated', 'detail': detail,
                         'commits': list(missing)}]
        return [{'code': 'integration_not_validated',
                 'detail': f'stack commit is absent from integration: {commit}; rebuild the integration, '
                           'or declare integration validation advisory in the clone-local merge policy'}
                for commit in missing], []
    return [], []


def absent_projection_authorization(primary, selected, canonical, authority, canonical_authority, *,
                                    base_branch, target_remote, target_sha, fetched_sha, forge_base_sha,
                                    local_projection, tracking_projection, remote_projection):
    """Require immutable, forge-bound target policy; candidates cannot self-authorize."""
    reasons = []
    defaults = canonical['defaults']
    if primary['branch'] != base_branch or base_branch != defaults['base_branch']:
        reasons.append('primary is not the canonical delivery target')
    if target_remote != defaults['publication_remote']:
        reasons.append('delivery remote differs from canonical policy')
    if selected['integration']['branch'] != canonical['integration']['branch']:
        reasons.append('selected integration differs from canonical policy')
    if target_sha != fetched_sha or target_sha != forge_base_sha:
        reasons.append('delivery target is not bound to the current forge base')
    if any((local_projection, tracking_projection, remote_projection)):
        reasons.append('canonical integration ref exists')
    if canonical_authority['mode'] != 'ai-managed' or 'source_change' not in canonical_authority['allow']:
        reasons.append('published target does not authorize source changes')
    if (set(authority['allow']) - set(canonical_authority['allow'])
            or not set(canonical_authority['deny']).issubset(authority['deny'])):
        reasons.append('working authority exceeds published target policy')
    return {'authorized': not reasons, 'reasons': reasons, 'authority': canonical_authority,
            'target': base_branch, 'integration': canonical['integration']['branch']}
