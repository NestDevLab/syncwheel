---
name: syncwheel
description: Use Syncwheel for managed stacks, lanes, composition, publication and their recovery. Ordinary Git reads, edits and tests in the assigned source surface do not require this workflow. Explicitly authorized maintenance of Syncwheel and its installation resources uses an independent native Git/forge route without the installed CLI or revision provider.
allowed-tools: [Bash]
metadata:
  version: "1.3"
---

# Syncwheel

Syncwheel makes Git maintenance **deterministic and safe when many agents touch the
same repositories**. Branch ownership, PR stacks, and the integration branch are
described in a manifest; Syncwheel reconciles Git to match it. Follow the
documented recovery procedure for managed state.

Use native Git for ordinary reads, edits, commits and tests in the assigned source
surface, subject to shared-primary and managed-ref rules. An explicit maintenance
mandate for Syncwheel or its installation resources uses an independent native
Git/forge checkout,
without the installed CLI, revision provider or transitive hooks. Preserve the
managed lanes and follow [native maintenance delivery](references/native-maintenance.md).
This exception does not change application authority or server rules.

## External integrations

Use the target repository's declared review and installation capabilities.
Examples of role routing or artifact managers apply only where those integrations
are configured; they are not dependencies installed by this skill. No external
role catalog, fixed role-to-harness mapping or launcher is assumed.

## Independent review and merge

Follow the [agent instructions](https://github.com/NestDevLab/syncwheel/blob/main/docs/ai-agents.md#independent-review-and-merge) for authority preflight, independent reviewer assignment and exact-head delivery. The [GitHub merge contract](https://github.com/NestDevLab/syncwheel/blob/main/docs/github-pr-merge.md#review-evidence-and-formal-review-gates) describes the shared policy and its default of no exceptions.

## Optional execution preferences

On versions exposing `execution-policy` (0.50.0 or later), inspect the selected
scope before changing private preferences:

```sh
syncwheel self execution-policy status --json
syncwheel repo execution-policy status --json
syncwheel worktree execution-policy <lane> status --json
```

`set --preset disabled|minimal` previews until `--apply`; `clear preset` removes
the preset and `clear` removes that scope's preferences. Global settings work
outside a repository. Values inherit global → repository → bound lane, per field.
Unset configuration retains legacy behavior. Explicit preferences replace private
legacy integration/CI defaults; forge requirements, published membership, real
dependencies, ownership, integrity and CAS remain mandatory. Neither preset waits
for a predecessor or author to become available.

Minimal requires verified targeted-test evidence and independent review of
sensitive changes. Record existing evidence with
`repo execution-policy record --receipt FILE --apply --json`; this records an
operator's verification and runs no test or review. Receipts bind the exact head.
Installed smoke belongs to release completion, checked separately with
`repo execution-policy release-status --head SHA --json`, so it is not a circular
merge prerequisite. See the [execution-policy contract](https://github.com/NestDevLab/syncwheel/blob/main/docs/execution-policy.md)
for fields, receipt schemas and generation-bound lane overrides. Do not activate
preferences in another repository as part of maintaining the tool.

## Ratified working rules (read this first)

Follow these four operating rules before changing a managed repository.

1. **Never author in the primary checkout.** It stays on `manifest.integration.branch` as
   the shared test projection. Open a governed lane instead:
   ```bash
   syncwheel worktree open <lane> [--into <stack>] [--full]
   ```
   As of 0.42.4, where the guard hooks are installed, this is enforced: a manual commit on
   the primary, or an unauthorized move of the integration ref there, is refused, and every
   product-changing Syncwheel command refuses while the primary has unrelated tracked
   changes. Bounded metadata operations preserve those edits (see below). Arm the
   guard once per clone:
   ```bash
   syncwheel hooks install --apply
   ```
   Opt out only with a reasoned, ledgered, clone-local disable:
   ```bash
   syncwheel hooks remove --disable --reason "<why>" --apply
   ```
   Export `SYNCWHEEL_LANE_OWNER=<agent-name>` for the session. It owns your lanes and is
   the `actor` of your stack lifecycle ledger events, so refusals caused by your
   unpublished stack name you as its owner. An expired lease never removes a lane:
   only `worktree release <lane>` or `gc --apply` does. Removal first pushes the
   lane tip to `refs/syncwheel/archive/lanes/...` on the publication remote and keeps
   the lane if that push fails; uncommitted files are never saved, so commit them first.

2. **Never resolve a replay conflict with raw git.** A plumbing replay never descends
   silently into a conflict; it names the exact retry:
   ```bash
   syncwheel stack rebuild <id> --replay-mode desk
   ```
   Resolve inside that worktree through the manifest, not through a manual merge commit:
   ```bash
   syncwheel stack absorb <stack> [<path>...|--staged]
   syncwheel stack resolve-integration <stack> <resolved-commit>...
   ```
   A manual `git merge` or `git commit` on the integration branch during a conflict is
   outside Syncwheel's bookkeeping. The next `stack rebuild` / `int rebuild` reconstructs
   the branch from the manifest's own commit projection and never consults that resolution,
   so the work is lost. `reconcile` refuses with the same conflict on every later run,
   because its pre-check replays the declared stacks from scratch each time: the manual
   resolution can never make it pass.

3. **Integration composition is a declared, visible operation.** Before testing on
   integration, or before blaming your own code for something that looks broken there,
   check what is actually integrated:
   ```bash
   syncwheel int show
   ```
   Add a stack by declaring it — required-membership manifests include every declared stack
   in `integration.stacks` by default — then rebuild:
   ```bash
   syncwheel stack create <id> [<commit-or-range>...] [--draft]
   syncwheel int rebuild --reason "<why>"
   ```
   Remove one by closing it, then rebuild:
   ```bash
   syncwheel stack close <id> --reason "<why>"
   syncwheel int rebuild --reason "<why>"
   ```

4. **Record a reason for each mutation.** Pass `--reason` where the exact
   subcommand's `--help` lists it, including where required (`int rebuild` in an
   ai-managed repo, `hooks remove --disable`, `worktree release`, and
   `coordination provenance reset`). If the subcommand lacks the flag (for example
   `stack add`), record the reason and command in the work receipt. Inspect
   Syncwheel's recorded events with `syncwheel ledger show`.

### The shared integration branch is staging, not storage

Each session authors in its own lane. Durable work lives on lanes, stack branches, and the remote.
The shared integration branch assembles stacks for testing, like a staging environment.
An explicitly selected integration operation may refresh it while preserving work held
in another session's lane or stack.

The branch is whatever `manifest.integration.branch` names. That is usually `main-integration`, but
some repositories name it `main`, and the role is the same: a local `main` declared there is still
the staging copy. It is not pushed, and delivery still goes through a PR.

Only when an integration operation is explicitly selected, inspect divergence from the
remote branch of the same name and qualify this local realignment. A scoped delivery
does not select alignment or replay of the shared integration. The realignment is local, pushes nothing, rewrites no published history, and keeps a
backup ref, so it is not `destructive_rewrite` and a `human-gated` repository does not reserve it.
It grants nothing else. If the remote has no branch of that name there is nothing to realign.

Try the native command first, it takes its own backup:

```bash
syncwheel int align-remote --dry-run
syncwheel int align-remote
```

If it refuses because of the checkout or a dirty tree, resolve that precondition and
rerun the dry run. If the remote does not match the manifest projection or a stack
cannot replay, check whether integration holds work of its own. This must print nothing:

```bash
BRANCH=<manifest.integration.branch>; PUB=<manifest.defaults.publication_remote>; REMOTE=$PUB/$BRANCH
git fetch "$PUB" "$BRANCH" || exit 1
paths=$(git log -m --format= --name-only "$REMOTE..$BRANCH" | sort -u | grep -v '^\.syncwheel/')
[ -z "$paths" ] || git diff --stat "$REMOTE" "$BRANCH" -- $paths
```

If it prints a diff, stop here: the branch holds work no stack owns. Capture those commits into their
owning stack, creating it first if needed, with `syncwheel stack capture-integration <stack>
<sha-or-range>` and confirm the stack contains every one of them. The check keeps printing the same
files after a capture, so that confirmation is what lets you continue. If they cannot be captured,
leave the branch as it is and ask. `int rebuild` is not a substitute, because it drops every commit
not mapped to a stack. If the primary checkout is dirty, recover it losslessly before starting.

After the precondition changes, rerun `syncwheel int align-remote --dry-run`.
If it still refuses, report the branch and stack evidence with the refusal.


### When something looks wrong

After a refusal on managed state, stop and report the command, its error, and
the next documented remedy. Do not bypass it with a raw `git push` (including
force or `--no-verify`), a manual managed manifest or coordination state edit,
or a direct call to an internal mutation helper. Re-observe with read-only
commands and use the named remedy only when its preconditions are met.

For a managed ref that disagrees with the coordination state, `syncwheel coordination
repair` is the family of named remedies, always plan-first then `--apply --plan-file
<plan>`:

| Situation | Backend |
|---|---|
| The ref is otherwise correct, only the recorded tip is wrong (ref repair) | default — `syncwheel coordination repair --ref <ref> > plan.json` |
| Recorded and observed commits differ only in shape, same tree | `--freeze-backend tree-equivalent-state-cas` |
| The ref advanced through an exact, reviewed fast-forward | `--freeze-backend fast-forward-state-cas` |
| Several owned refs advanced by reviewed fast-forwards | Repeat `--ref` for exactly the drifted set with `--freeze-backend fast-forward-state-cas` |
| A state was published before 0.42.2 and carries the legacy manifest-digest form | `--freeze-backend state-digest-migration` (or let the next publish/push/compose migrate it automatically) |

Multi-ref plans and evidence use schema 2; single-ref schema 1 remains unchanged.
Older readers treat set evidence as opaque, but older executors cannot apply
set plans. Strict evidence validation applies only in scope
`repair-evidence-set:v2`. Under another scope, evidence inherited from an older
writer is inert history: it neither invalidates the state nor authorizes the
publication. Current writers remove or replace inherited set evidence. Backfill
validates its child before publishing; the proof stays in the repair parent.

Each backend proves ancestry/tree/ownership before writing and only ever appends
coordination state — none of them touch the managed branch itself.

## When to use

Inspect the repository guide and manifest before changing a managed stack, lane,
composition or publication. Use Syncwheel for those operations and their recovery,
including declared PR/integration branches, channels and coordinated publication.

Ordinary reads, edits, commits and tests in the assigned source surface do not
require a global integration workflow. This does not permit authoring in the
shared primary, changing a managed ref outside its owner, bypassing Git hooks or
publishing without the applicable manifest contract. Keep one writer per diff.
For explicitly authorized tool maintenance, use the native route above.

At handoff report the Git state, exact candidate, required checks and actual
commit/push/PR result, or the concrete reason delivery remains local.

## The contract

When the manifest declares `repository_mode: "journal"`, use
`syncwheel check --no-fetch` for local validation and `syncwheel journal status`
to inspect publication state. Journal `check` does not validate an integration
projection; `--strict` fails on warnings or a dirty worktree. Use plan-first
`journal snapshot` / `journal publish` / `journal pull`, and `journal schedule`.
Add `--apply` only with mutation authority. Journal mode
forbids stack, integration, reconcile, sync, and delivery publish commands; its
publisher pulls first, stops on divergence, and never rewrites history.
`journal pull --apply` is the only governed catch-up: it fast-forwards a strictly
behind branch, keeps local edits the remote did not touch, and stops on a path
changed differently on both sides. Resolve that conflict yourself, without
handing it to the user: run `journal pull --apply --park-conflicts`, merge each
parked `conflict` entry (`ours/`, `base/`, `theirs/`, `conflict/` under the
reported directory) into the working tree keeping both sides' intent, run
`journal publish --apply`, and delete the parked directory. Ask only when the two
sides contradict each other.

For snapshots already published elsewhere and superseded remotely, preview
`journal realign`. Exact historical blob/mode matches need no acceptance flags.
An `acceptance-required` preview exits 2 and lists every unproven SHA and path,
`{remote, ref}` publication evidence and `saved_paths` to archive without reapplying
when nonempty; a clean preview reports no uncommitted changes.
Both previews check obstructions and index flags. If nothing is published, use
`journal recover`. Local detection excludes addresses sharing this Git common
directory. After backup, a remote advertising the exact new backup ref and
object ID is excluded regardless of address. A server hiding that ref can conceal
an opaque self alias from this observation.
Apply only after reviewing that list: repeat `--accept-superseded <full-40-hex-SHA>`
for exactly those commits, with a non-empty `--reason` and the preview's
`--plan-digest`. In a mixed set, keep local-only work unless judged superseded;
only then publish it elsewhere before accepting it. Digest inputs exclude the
publishing ref list, but every accepted commit must remain published. Stale
content plans and acceptance flags for fully proven snapshots are refused.
The proven path keeps its original fetch sequence and queries just the new
backup ref on remotes providing publication evidence.
Accepted realignment rechecks remote publication and verifies the backup contains
every accepted commit. Realignment archives dirty/untracked files privately and
never pushes.
Use the receipt's recovery commands: `git show` for blobs and root-anchored
deletions, `git ls-tree` for gitlinks, and `git diff` from the saved head to the
backup for working edits. The backup stores gitlinks, not submodule commits;
retain submodule repositories separately. Successful receipts omit `remedy`.
Archived changes are not reapplied.

A deployment channel pins an exact base revision plus an ordered branch
composition of exact stack revisions, commit lists, base provenance, and
dependency closure/order. It is separate from a stack, from the full integration
projection, and from an actual environment deployment. Every mutation previews
a `channelPlan` and requires its exact `--plan-digest` with `--apply`. Publish
only through the exact lease owned by `channel publish`, and never claim that
branch publication proves an environment was deployed.

The script owns: repo-state discovery, manifest validation, deterministic branch
and integration reconstruction. The agent owns: judgment, communication,
project-specific validation after a rebuild, and safe execution.

The primary Git worktree stays on `manifest.integration.branch` as the shared test projection; do
not author or commit there. Open a governed lane before authoring. Rebuilds no longer create a
worktree: replay runs through Git plumbing where available, or a temporary worktree that is removed
before the command returns. A clean, bounded integration operation may switch the primary checkout
temporarily, but must restore and verify the integration branch before completion. Treat any other
primary-checkout mismatch as a validation error and blocked handoff.

Author and commit in a governed lane; use the declared integration projection for shared
validation. Use `--replay-mode desk` only to resolve a
conflict or validate a non-empty materialized stack when integration cannot safely run it; it is never
a side effect of rebuilding.

For authoring, open a governed lane instead of editing the primary checkout:

```bash
syncwheel worktree open <lane> [--into <existing-stack>] [--full]
```

Use the default light lane for ordinary editing and commits. Request `--full`
only for a concrete dependency, build, test or debugging need that cannot be met
by the light lane and repository CI, and record the reason before opening it.
The light lane receives no dependency provisioning. Do not defeat that boundary
with raw install or test commands. A lane is an operational boundary, not a
security sandbox. The
clone-local lane warns at four active entries by default, permitting another
lane. `governed_worktree_capacity` can set another `limit`; only explicit
`enforcement: "error"` enforces a hard cap. After its commits are
owned through the existing `stack create`, `stack add`, or
`stack capture-integration` flow, Syncwheel stores a local recovery ref and
reaps only an eligible clean lane. Another owner's lane with a live or unproven
lease stays active and unchanged even after its commits are captured. The
command names the owner in its kept-lane diagnostic; coordinate an explicit
release with that owner. A missing lane with an expired lease or a known-dead
local owner is eligible even if its retained registry path is outside the
configured root; a dirty, unknown, or current-directory lane stays visible and
requires explicit recovery. Check governed-worktree warnings before a mutating
lifecycle command. No command removes another lane because its lease expired:
mutating commands only finish a capture or release that was already started.

Deliver through the target pull request and required CI. Prefer exact-revision
CI and choose additional tests in proportion to the changed behavior. Use an
existing CI composition for environment coverage when it is available; do not
provision a local environment just to duplicate that check. Keep declared replay
dependencies separate from compatibility tests: `depends_on` means one stack
must replay first, and cycles are invalid. Record combinations tested for
compatibility separately.

Keep acceptance evidence with the task or PR: scenario, approving person, date
and exact revision or revisions covered. The agent assesses the candidate delta
since those revisions against the accepted scenario. Renew acceptance only if
the expected behavior changes or the delta's impact on that behavior is
uncertain. Tests provide evidence for behavior; they do not replace acceptance
of the intended behavior.

In stack-managed repositories, declare every product commit included in shared
integration or published as a managed stack in the manifest, with its real owner
or an approved historical classification. Follow the documented capture or
reconciliation path for unregistered product work. Keep other paths
accountable under their own contracts: use journal commands for journal
repositories, native-maintenance delivery for Syncwheel source maintenance, and
an admin checkout or dedicated maintenance PR for manifest and other
control-plane metadata, excluded from `integration.stacks`. Record the owner,
reason, change and review evidence required by that path. Do not assign these
changes product stacks or historical product classifications. Use only
project-authorized branches, builds, artifacts and folders for local environment
changes or deployment; a source-change authorization does not cover deployment.
Do not use another clone, checkout or output folder to evade review, CI or
deployment policy. Syncwheel manages its declared refs and metadata; its CLI and
local hooks do not enforce policy in arbitrary clones, local build tools or
deployment systems. Use repository protections and the deployment system for
those controls. A confirmed violation blocks only the affected delivery until
its work is recovered and attribution is verified; finding or reporting an
issue is not a violation. When a repeat violation is confirmed and attributed
to an agent, require independent review of that agent's next publication across
all lanes. A successor who takes over a lane does not inherit this requirement
unless independently found responsible. Do not block unrelated work or infer a
violation from an unresolved warning.
Lane justification, scenario sign-off, acceptance renewal and repeat-violation
review are workflow requirements, not CLI-enforced approvals. `worktree open
--full` does not decide whether the task needed a full lane or whether a person
approved its behavior.

To see the lanes, run `syncwheel worktree list --problems` (read-only). When more
than three lanes need attention, other commands print one summary line that
points there instead of one warning per lane.

To retire a named dead or abandoned lane, first preview and then explicitly
apply the release:

```bash
syncwheel worktree release <lane> --reason "<why>"
syncwheel worktree release <lane> --reason "<why>" --apply
```

The preview does not write. Applying stores a recovery ref for an existing lane
branch tip, removes the registry record, and appends a ledger event. It refuses
an existing dirty worktree and names the recovery remedy. `gc --apply` reaps
eligible expired lanes even when active-active coordination is disabled; add
`--lane <lane>` (repeatable) to remove only the named lanes:

```bash
syncwheel gc --lane <lane>
syncwheel gc --apply --lane <lane>
```

For delivered worktrees, preview `syncwheel gc --delivered`, then use
`syncwheel gc --apply --delivered` (optionally `--lane <id>`). This path keeps
local branches and all remote refs, creates local recovery refs for detached
heads, and never pushes. It works with expiry disabled, without coordination,
and for plain stack desks. Journal `gc` is restricted to delivered retirement.
Exact merged PR head/base, merge ancestry on the updated delivery target, and
HEAD reflog timing are required. `--no-fetch` uses only local receipts and refs.
Read every `held` or `unknown` code and remedy; never substitute plain ancestry.
Status hints use cheap local receipt/head matches in `delivery_hint`; they only
suggest a preview and never replace health codes or remedies.
Missing delivered lanes can close their records when created before the merge;
registered desks can retire present or absent folders through exact identity and
registry proofs. Keep any pending desk release with `stack release-desk`.
Journal admission excludes ledger metadata even without configured exclusions.
Initialized submodules and non-empty worktree modules administration always hold. Retry interrupted
retirement with the same selection; intent/terminal receipts preserve recovery.
See [the full safety contract](../../docs/design/housekeeping-after-merge.md#delivered-worktree-retirement-054).

## Locate the CLI

Syncwheel is available as the PATH `syncwheel` command. Install it with:

```bash
uv tool install "git+https://github.com/NestDevLab/syncwheel"   # production
uv tool install --editable <local-clone>                          # development
syncwheel self update                                             # keep current
```

If Agentwheel is available, install this skill into the local Codex runtime for
the target repo:

```bash
agentwheel install github:NestDevLab/syncwheel --adapter codex --local --target-root <repo> --skill syncwheel
syncwheel self status
```

If the PATH binary is not available (legacy host or vendored install), fall back to the checkout pointer:

```bash
SW="python3 ${SYNCWHEEL_REPO:?set SYNCWHEEL_REPO to the syncwheel checkout}/scripts/syncwheel.py"
$SW --version
$SW self status
```

Always run Syncwheel **against the target repo**: pass `-r <repo-path-or-alias>`
or run from inside the target repo's worktree.

### Read the installed command contract

Before the first use of each mutating subcommand in a session, and again after
an upgrade or syntax error, run its exact nested help, for example:

```bash
syncwheel stack close --help
syncwheel int rebuild --help
```

Treat that version's help as the command contract. Do not infer flags, reasons,
defaults, or force requirements from memory. If help omits the required path or
disagrees with repository documentation, stop and verify the installed version
and source documentation before mutating anything.

## Safe lifecycle (always dry-run first)

```bash
syncwheel status --fetch          # discover real Git state
syncwheel validate                # manifest vs Git
syncwheel plan --json             # deterministic action plan
syncwheel reconcile               # dry-run reconcile (no writes)
syncwheel reconcile --apply --worktree-root <path>   # apply, only after the plan is understood
syncwheel reconcile --apply --worktree-root <path> --push   # publish shared branches
syncwheel check                   # re-verify
```

When a version 2 or 3 manifest has `coordination.mode: "active-active"`, add a
read-only handoff before planning mutations or publishing from a different
device/agent:

```bash
syncwheel handoff
```

Use `publish`, `stack push`, or `int push` for that manifest's managed refs.
They publish atomic state with exact leases; do not substitute a raw `git push`.
The source ref's `refs/heads/syncwheel/claim/heads/...` claim is the cross-domain
CAS authority and must advance in every publication that touches that source.
An unchanged claim or a lease on a ref absent from the refspec proves nothing.
Existing manifests default to `coordination.claims: advisory`; inspect and then
apply `syncwheel coordination claims backfill --apply --reason <reason>` before
an explicitly approved switch to `required`. Never overwrite a foreign claim.
Every mutating coordinated publish records a durable intent token before its
atomic push. That token in the published state chain is the only proof the
operation landed; a retry that finds it completes without republishing, even
after other clones advanced the same refs. An intent absent from that chain
never landed and is abandoned as `coordination_publish_abandoned` by the next
publication, `reconcile`, or `resume`, so neither a lost race nor a refused push
blocks the clone. A promotion whose push landed before its manifest save is
completed by the next coordinated command, which rebuilds the promoted branch
from the published state instead of trusting the local branch layout. Draft create
uses its `stack_create_intent` token in the claim and removes its token-derived
temporary worktree registration on retry.
Install the plan-first managed-ref guard in each clone with `syncwheel hooks
install`, review the reported hook/chaining path and digest, then apply with
`syncwheel hooks install --apply`. The guard is composable and catches accidental
raw pushes, but `--no-verify` remains a local bypass and the hook is not a security
boundary. A required guard is reported as pending until this explicit installation;
normal Syncwheel commands do not install it implicitly. Once installed, an
unresolvable stable CLI or an altered/partial hook bundle makes the guard fail closed
and `hooks status` reports `degraded` with the cause. Syncwheel's guard runs before
every chained user hook, both execute, and either failure rejects the operation.
The clone has one primary guard target. Install or retarget it only with the
manifest that owns the primary checkout. A lane or personal manifest that does
not own that checkout is checked against its own refs; selecting it is not a
reason to retarget the shared guard. An intentional primary integration rename
requires `hooks install --reason "..."` with the owning manifest. Retargeting
records the actor, old target, new target and reason before changing `guard.json`.
An explicit `--manifest` overrides an inherited personal profile or environment
selection without changing that profile. Explicit `--manifest` and `--personal`
remain mutually exclusive.
If a publication reports a mergeable race, review `handoff` and use
`publish --accept-merge` only after the user explicitly accepts that disjoint
stack merge.

Short aliases are preferred when they make commands easier to scan:

```bash
syncwheel status -f -j
syncwheel plan -j
syncwheel reconcile -a -W .syncwheel/wt
syncwheel reconcile -a -P -W .syncwheel/wt
syncwheel repo tracking set git-tracked -a
```

For a channel, start with read-only inspection:

```bash
syncwheel channel list
syncwheel channel show <id>
syncwheel channel diff <id>
syncwheel channel contract
syncwheel channel operation list
syncwheel channel plan <id>
```

`channel create` claims a new ref and does not adopt an existing local or
remote branch. It also refuses base, integration, stack source/target, and
coordination-state refs. Choose a fresh branch name after an explicit close.

For `create`, `add`, `remove`, `replace`, `refresh`, `promote`, `resolve`,
`apply`, `publish`, and `close`, extract the preview's `planDigest`, then repeat
the same command with `--plan-digest <digest> --apply`. Supply the same optional
stable `--operation-id` to both calls; if omitted, Syncwheel derives one from
the plan. Operation ids do not contribute to the plan digest.
Materialization/publication previews come from `channel plan <id>`.

Stop on a stale observation, replay conflict, unknown required state, post-plan
remote change, or lease loss. Re-observe and re-plan; do not substitute raw Git
or force publication. Channel expiry is only metadata, so cleanup remains an
explicit `channel close` operation.

If a local-ref or remote outcome is uncertain, inspect `channel operation show`
and preview/apply `channel operation reconcile`. Reconciliation observes and
appends a terminal receipt; it never retries the original mutation. Operations
record started/prepared/receipt evidence and end as `succeeded`, `failed`,
`partial`, `unknown`, or `cancelled`.

Only `channel refresh` advances a channel's base pin. Shared channels refuse
draft-stack publication; ephemeral channels may use drafts. Under active-active
coordination a channel must use the coordination remote.

Use `channel resolve <id> --revision <full-sha>` for a channel-local snapshot
commit directly on the pinned base, or `--clear` to remove it. The resolution is
bound by `forPinDigest`; add/remove/replace/refresh invalidate it, while promote
copies a valid resolution with the exact source pins. Git 2.38+ materializes
through plumbing; older Git uses a self-removing temporary worktree.

`syncwheel spoke ...` is a readable alias for `syncwheel stack ...` when the
wheel metaphor helps, but the manifest field remains `stacks`.

For uncommitted tracked primary changes, identify their owning stack and use
`syncwheel stack absorb <stack> <paths> -N -m "message"`. An empty stack refuses
default amend to preserve its base. `capture-integration` assigns existing
unowned commits and cannot capture uncommitted working-tree changes. Capture
must validate the complete proposed integration before persisting ownership.
If it reports pending control recovery, follow the printed command with the
same selected manifest, then retry capture. Do not substitute another manifest
or repair the shared primary manually to get past a projection refusal.
Capture updates the stack ref, selected manifest and ledger without staging or
committing tracked control metadata. Preserve that manifest change for its
separate delivery step; capture leaves the primary HEAD and index unchanged.

Product-changing mutations refuse while the shared primary checkout is dirty. Bounded
metadata operations may preserve unrelated unstaged changes: authority on an untracked
personal manifest, private PR merge policy set/clear, empty non-coordinated draft close
with its default reason or `closed` and without force or branch deletion, and
non-coordinated archive, and stack sync without pending recovery. Stack sync updates
the selected manifest and ledger; it does not recover promotions or clean up lanes.
Conflicts, unrelated staged
paths and dirty shared control metadata still stop these operations. Pending control
recovery requires the printed explicit remedy; metadata commands never start it on a
dirty primary. Authority saves do not force-stage the manifest, and profile/ledger saves
do not normalize ignore files. Change tracking exclusions explicitly. Read-only commands remain
available and emit a yellow TTY warning with the dirty-file count; treat the changes as foreign to the
invoking user. Use `--dry-run` on rebuild/push commands. If the manifest and Git disagree, fix the
manifest or call out the conflict — do not claim a repo is aligned while integration and PR branches
still differ. The named recovery commands remain executable while it is dirty. The
primary guard is fail-closed and uses a single-use internal nonce; `hooks status`
reports a degraded bundle and `hooks install --apply` repairs it explicitly. Guard
state comes only from atomic `guard.json` under the Git common directory. Re-enable
state precedes hook installation; reasoned disable is ledgered before hook removal.
Every state read validates the branch, boolean enable flag, and required disable
reason; missing, non-UTF-8, or invalid state fails closed, reports degraded, and is
repairable by explicit installation. Nonces bind PID
plus process-start identity, cleanup preserves other live processes, and stale
malformed files are audit-recorded before removal. Mutation/read-only/remedy behavior
is declared once in the entrypoint registry, including internal writers, so `--apply`
previews remain read-only. Execute-mode stack push, integration rebuild, and
integration push retain manifest-write classification for control-state persistence.

## Replay modes

Rebuilds pick their execution mode automatically; you only override it deliberately.

| Mode | What it does | When you would ask for it |
|---|---|---|
| `plumbing` | replays through Git plumbing, no working tree at all | fastest; chosen automatically on Git ≥ 2.38 |
| `ephemeral` | temporary worktree, removed before the command returns | automatic fallback on older Git |
| `in-place` | replays in the checkout you are already standing in | automatic when the target is the current branch |
| `desk` | persistent worktree, left behind on purpose | resolving a conflict, or validating a non-empty materialized stack when integration cannot safely run it |

```bash
syncwheel stack rebuild <id> --replay-mode desk   # keep the worktree, e.g. to resolve a conflict
syncwheel replay-mode                             # show the repo-local default
syncwheel replay-mode set desk                    # persist it for this clone
```

Stack replay desks created by Syncwheel appear in `worktree list --json` under
`desks`. Before archiving their stack, preview `stack release-desk <id> --reason
"..."`, stop the desk's writers, then apply the same request with `--plan-digest
<digest> --confirm-writers-stopped --apply`. Release verifies local recovery
refs for the tip, index and working changes before removing the checkout. For
an older unregistered desk, verify ownership and pass `--legacy-worktree <path>`
in both commands; never use this path to release a governed writer lane. Keep
the selected manifest and the recovery refs. Follow any printed refusal or
partial-recovery instruction without raw Git cleanup.

Selection is four-tier, most specific first: the `--replay-mode` flag, `replay_mode` in the repo-local
`.syncwheel/profile.local.json`, `defaults.replay_mode` in the manifest, then `auto`. An unavailable
mode falls back rather than failing.

**A plumbing conflict never descends silently.** It names the conflicted paths, leaves the filesystem
untouched, and stops with the exact `--replay-mode desk` retry command. Take that escalation: `stack
absorb` and `stack resolve-integration` both need a checkout to resolve in, and plumbing never made
one.

## Lossless checkout repair

Before switching, rebuilding, resetting, relocating, or reaping a dirty or
misplaced checkout, follow [the lossless repair
protocol](references/lossless-repair.md).

> ⚠️ **Rebuilds can silently revert already-applied work.** A `stack rebuild` /
> `int rebuild` reconstructs the branch from the **manifest's commit projection,
> not from the branch's current remote tip**. If the manifest points at a
> pre-cleanup commit (or a range that misses a later fix), the rebuild force-pushes
> the branch back to that older state and the cleanup/fix **disappears** — a real
> regression mode (observed in practice: a cleaned-up file came back after a rebuild
> off a stale projection). **Always:** before rebuilding, update the manifest with
> `syncwheel stack set <id> <rev-or-range>` so the projection includes the latest commit;
> and after every rebuild/sync/publish, diff the rebuilt branch against the expected
> post-fix state to confirm earlier cleanups did not regress.
>
> Replay is now reproducible — the same declared commits on the same base rebuild to the same SHAs, so
> a rebuild that changes nothing is a genuine no-op. That removes the noise, not the hazard: a stale
> projection still force-pushes the branch back to what the manifest says.

## Authoring a new PR stack

```bash
# 1. Ensure a manifest exists (see the tracking decision below)
syncwheel init                                  # shared manifest (.syncwheel/manifest.json)
# 2. Persist the repo tracking policy before branch/push/PR work
syncwheel repo tracking status
syncwheel repo tracking set git-tracked --apply # or local-only
# 3. Declare the stack
syncwheel stack create feature-a --branch pr/feature-a --base origin/main
# 4. Author in a governed lane, never on the shared integration checkout
# syncwheel worktree open feature-a --into feature-a
#    ... make and commit your changes ...
# 5. Record the commits into the manifest, then validate and push
syncwheel stack set feature-a origin/main..HEAD
syncwheel validate && syncwheel plan --json
syncwheel stack push feature-a
```

## When you do not know which PR owns the change yet

Create a draft, then author in a governed lane. A draft owns its commits but is forbidden from
becoming a pull request until you promote it, so the work is tracked from the first commit instead of
sitting unowned until the next rebuild drops it.

```bash
syncwheel stack create --draft caching-experiment       # owned, not proposed
syncwheel worktree open caching-experiment --into caching-experiment
#    ... commit in that lane, then own it through the stack flow ...
syncwheel stack promote caching-experiment --branch pr/caching   # now it is a real PR branch
```

A draft refuses `stack push` to the target remote and names its state as the reason. Under
active-active coordination its *source* ref does publish to the coordination remote, so another clone
can rebuild it from the manifest alone. Closing an unpublished draft is also a
remote operation: intent first, atomic tombstone claim plus state, manifest
save, then terminal event. If the remote is unavailable, stop without saving;
a retry after a crash completes only from its exact tombstone token, even when
unrelated publications advanced the state meanwhile. If a newer claim has
superseded that token, record `close_superseded` and stop without closing the
newer stack generation.
`syncwheel stack demote <id>` goes back, and refuses when the
stack already has an open PR recorded.

If `plan` reports integration commits that belong to no stack, that is exactly this situation: it now
names `capture-integration` into a new draft as the remedy.

New manifests require every declared stack to participate in integration. Migrate an older manifest
only after classifying absorbed or abandoned stacks:

```bash
syncwheel manifest require-integration
syncwheel manifest require-integration --apply
```

## Delivery lifecycle

Feature stacks are delivered through PRs into the intended delivery branch for
that repo or fork. That target may be `main`, an upstream/default branch, or a
release branch, but it must not be `main-integration`.

`main-integration` is a coordination branch for assembling and testing stacks
before delivery. Do not treat it as a PR target or deployment branch.

A channel branch may be an input to CI/CD, but it remains a pinned Git
composition. `channel publish` proves only the exact published revision and its
receipt. Environment rollout and health require separate deployer evidence.

After delivery, choose the close proof from the merge method:

```bash
syncwheel stack close <id> --reason merged    # declared commits are ancestors of the target
syncwheel stack close <id> --reason absorbed  # squash/rebase; Syncwheel proves final delivered content
```

`absorbed` fetches the delivery tip and compares every touched path; it accepts
equivalent squash/rebase output and rejects later reverts or incomplete delivery.
Do not replace this proof with `--force`. Then validate, align or rebuild
integration, and explicitly classify any retained historical integration
commits before handoff.

## Housekeeping: when and how to clean up

Worktrees, PR branches, and `backup/*` branches do not reap themselves — close the
loop or they accumulate. Clean up when any of these holds:

- a stack's PR has merged
- `syncwheel status` shows a worktree or local branch not backing an **active**
  manifest stack (orphans — common after an integration-scheme change)
- `backup/*` branches have piled up
- before handing off a managed repo: leave only the integration checkout, plus any
  `desk` worktree someone is genuinely working in

Rebuilds no longer add to this pile — a worktree now exists only because someone asked for one, so an
unexplained worktree is a real signal rather than routine residue.

Procedure (never destroy unmerged or uncommitted work):

```bash
syncwheel stack close --help
syncwheel stack close <id> --reason merged    # normal merge/fast-forward
# or: syncwheel stack close <id> --reason absorbed  # squash/rebase
syncwheel validate
syncwheel gc
syncwheel gc --apply
```

`stack close` never deletes a remote branch. Automatic cleanup after `sync` or
`publish` only removes old tombstoned local artifacts
that are clean, unlocked, non-current, and recoverable from the remote state.
Automatic cleanup is limited to the stacks selected with `--stack` and never
deletes `backup/*` refs; only an explicit `gc --apply` prunes old backups.

Retain recovery refs and stashes until every dependent lane is delivered and
independently verified; only then prune obsolete backups. Never delete unique
unmerged commits or force-remove a dirty, conflicted, or submodule-blocked
worktree — retain and report it unless that exact destructive scope is approved.

## Decision: Syncwheel tracking policy

This is a repo-local Syncwheel policy, not a social guess. When selecting a
managed stack, lane, composition, publication or recovery operation, inspect the
repo-local policy before changing coordination state:

```bash
syncwheel repo tracking status
```

Ordinary Git reads, edits, commits and tests in the assigned source surface do
not select this workflow; shared-primary and managed-ref rules still apply.
Explicitly authorized native maintenance follows the
[native maintenance procedure](references/native-maintenance.md) without invoking
this discovery command or the installed revision provider.

For managed operations, if `syncwheel_tracking` is missing, stop before branch,
push, PR, stack, worktree, recovery work or final handoff. Do not guess, default
silently or continue with a provisional policy. Ask the maintainer/user
whether this repo should be `git-tracked` or `local-only`, then persist the
answer:

```bash
syncwheel repo tracking set git-tracked --apply
syncwheel repo tracking set local-only --apply
```

Then read how far you may take a change without asking:

```bash
syncwheel repo authority status
```

`ai-managed` means the repository's configured Syncwheel pipeline runs
unattended. The manifest defines the pipeline (stacks, PRs, landing, channels,
or journal publish); `authority` only says whether you may run it without a
human at each stage. `source_change` covers source delivery up to and including
merge or `journal publish`; `runtime_change` covers the rollout that pipeline
leads to (deployment channels, install, restart) and must be listed on its own.
`destructive_rewrite`, external sends, money, and work outside the named scope
stay gated whatever the block says. A missing block in the primary shared
manifest means `human-gated`. A lane or personal manifest without a declaration
inherits that primary policy; its explicit declaration may retain or restrict
the grants but must never widen them. Read the effective policy and its source
with `repo authority status`; do not copy inherited grants into a lane. Never
set or widen this policy yourself.
Refreshing the local shared integration branch is not covered by these gates; see "The shared integration branch is staging, not storage".

### `git-tracked` → commit the manifest

Commit `.syncwheel/manifest.json` (and `.syncwheel/manifests/README.md`). Keep
personal overlays (`*.local.json`, `profile.local.json`) gitignored.

Benefits:
- the stack/integration topology is **versioned and shared** — every agent that
  clones inherits the same deterministic plan
- reproducible across machines without out-of-band setup
- the manifest is the team's **coordination contract**

Use this when the repo wants Syncwheel itself tracked under Git. Syncwheel writes
a managed `.gitignore` block for local-only metadata and repo-local worktrees
under `.syncwheel/wt/`.

New `git-tracked` manifests with a configured publication remote initialize
active-active coordination by default. Existing manifests stay legacy until the
maintainer explicitly opts in with:

```bash
syncwheel coordination init --remote origin --apply
```

### `local-only` → keep Syncwheel untracked

Exclude `.syncwheel/` via `.git/info/exclude` (local, does
not touch the committed `.gitignore`).

Benefits:
- you still get stacks, deterministic reconcile, and the ledger
- you do **not** impose Syncwheel config on a maintainer who may not use it
- your PRs stay clean — only the real change is proposed
- coordination/recovery happens via the canonical remote + `resume`

`local-only` without active-active coordination keeps the manifest out of the
integration tree. Either way, no Syncwheel push carries the manifest to a stack,
pull-request or delivery branch.

With the shared manifest selected, use `syncwheel repo tracking set ... --apply`
to migrate between modes. The CLI
edits only Syncwheel-managed ignore blocks; if manual `.gitignore` entries would
hide `.syncwheel/manifest.json`, stop and ask for a repository decision.

With a personal manifest selected, either tracking value changes only that
manifest and its private ledger. The command requires already ignored, untracked
private metadata and preserves shared ignore files, hooks, the manifest README
and Git indexes. Do not treat a personal policy change as shared migration approval.
The command prepares the manifest and ledger update before publication and restores
its own writes if publication raises a handled error. This rollback does not
provide automatic recovery from process termination or power loss.

## Handoff checklist

Before final response after touching a Git repo:

- run `git status --short --branch` and state whether the worktree is clean,
  intentionally dirty, or blocked
- run the repo's required validation, or name the exact validation not run and why
- for `git-tracked` repos, commit and push the scoped work unless the user or
  repository policy explicitly requires local-only delivery
- treat Syncwheel manifest changes from stack create/set/close or integration bookkeeping as
  scoped work: commit and push them before handoff, or explicitly report the approved reason they remain local
- if the user asked to synchronize a repo with outstanding PRs/upstreams,
  fetch/prune, inspect each PR's own HEAD, then check ancestry and `git cherry`
  patch absorption. If you integrate PR heads directly into the target and push,
  re-query the forge; it may then mark those PRs merged.
- when applying stashed local work after PR synchronization, expect fixture-only conflicts. Resolve by preserving the synchronized upstream behavior and reapplying only the scoped new feature/logging changes; then rerun tests before committing.
- if the user requested local-only edits, list the dirty files and the next
  command/decision needed to finish delivery
- never treat unrelated dirty files as a reason to skip this checklist; isolate
  your own changes and report unrelated residue separately

> **Manifest self-reference rule:** treat manifest edits and Syncwheel-version
> bumps as control-plane metadata, not as normal stack-owned product commits.
> Keep them in an admin checkout or a dedicated maintenance PR that is excluded
> from `integration.stacks`.

## Multi-agent / multi-machine

A shared, committed manifest plus the append-only ledger is what lets many agents
coordinate deterministically. On a fresh machine or a new agent, recover shared
state with `syncwheel resume` instead of improvising branch ownership.

## GitHub PR merge policy

For an explicitly `ai-managed` repository whose authority allows
`source_change`, a maintainer may opt a clone into the private GitHub merge
path:

```bash
syncwheel repo pr-merge-policy status --json
syncwheel repo pr-merge-policy set github --repository OWNER/REPO --base main \
  --method squash --checks all --merge-actor LOGIN \
  --pr-author LOGIN --commit-author LOGIN --head-repository OWNER/REPO
```

`set` and `clear` are dry-run until `--apply`; `profile.local.json` must be
ignored and untracked. At least one provenance filter is required and all
configured filters pass together. The shared manifest never carries this
private policy.

Plan first, then apply with the exact values from the plan:

```bash
syncwheel stack merge-pr STACK --json
syncwheel stack merge-pr STACK --operation-id ID --plan-digest DIGEST --apply
```

The fixed `syncwheel-github` adapter is the only component that calls `gh`.
It observes the exact PR, actor permissions, commit identities, repository
rules, review threads, and checks. The core fails closed on drift, conflicts,
CI states other than `SUCCESS`/`SKIPPED`, changes requested, unresolved
threads, merge queues, unknown rules, or missing required reviews. See
`syncwheel stack merge-pr --help` and the merge preview for effective
exceptions. The adapter pins the head with `--match-head-commit` and refuses
administrative merges. An interrupted
operation is reconciled by observation with the same operation id and digest,
never by automatically retrying the merge.

## More

See `docs/deployment-channels.md` for the channel lifecycle,
`docs/github-pr-merge.md` for the GitHub PR merge policy,
`docs/manifest-tracking.md` for the full tracking policy, `docs/ai-agents.md`
and `docs/agent-procedure.md` for the agent contract, and `docs/core-procedure.md`
for the canonical recovery procedure. An automated post-merge cleanup path is
specified in `docs/design/housekeeping-after-merge.md`.

## Repository delivery reference

Read [Repository delivery policy](references/repository-delivery-policy.md) for
separate Dev/production sign-off, exact-artifact custody, Dev realignment,
complete source delivery, unsupported-recovery stops and agent-resource drift.
It preserves repository approval and managed-state controls; the native-maintenance
exception remains in its existing reference.

Delivered retirement binds unfinished intents to exact heads, branches,
generations and Git administration. Never reuse a completed terminal to retire a
reopened path. Preserve nested repositories, worktree-local rewritten refs and
HEAD-reflog-only commits with durable recovery refs unless the kept branch's
reflog already retains them. Submodule reflogs need external recovery. Permission
denied for any user's process is reported once per run as limited visibility;
disappearing process/descriptor observations are skipped. Positive use and an
unusable `/proc` hold cleanup. Never force delivered removal. Preserve remaining
unregistered folders for explicit recovery; never recursively delete them.

Preview lists recognised cache inventories with counts and bytes. Preserve loose
ignored files and private-looking names even inside real packages; templates are
allowed. Symlinks are not traversed. Intent and receipt bind the inventory digest.
Apply records a random destination inside a private sibling directory on the same
filesystem, then renames atomically and repairs registration under the exact own
lock. Keep it until immediately before plain Git removal; never override a
foreign lock. Missing administration holds without rebuilding. Scan the moved folder first, including mapped
files, and repeat every local proof. Changed/unreadable evidence moves back and
holds; a reappeared original keeps both folders untouched. Interrupted operations
report both paths and resume only via explicit `gc --apply --delivered`, restoring
before a new preview. Plain gc and automatic preflights leave moved aliases alone.
Report scan overhead. A local merge receipt plus reachable fetched target still
qualifies during GitHub failure; without a receipt, retain the worktree. A process
that cannot be inspected or discovers the private new path is not covered.
