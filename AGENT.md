# Syncwheel For AI Agents

Use Syncwheel for managed stacks, lanes, composition and publication. Ordinary
Git reads, edits, commits and tests in the assigned source surface do not require
a global integration workflow; preserve shared-primary and managed-ref rules. For explicitly authorized
maintenance of Syncwheel or its installation resources, follow
[native maintenance delivery](docs/native-maintenance.md) from an independent
checkout without invoking the installed CLI or its revision provider.

## First Checks

Run these before managed stack, lane, composition, publication or recovery work:

```bash
syncwheel repo tracking status
syncwheel check --no-fetch
```

If `syncwheel_tracking` is missing, stop and ask whether the repo should be `git-tracked` or
`local-only`. Persist the answer with `syncwheel repo tracking set ... --apply` before continuing.

In delivery mode, run `syncwheel status --fetch` and `syncwheel reconcile` to
refresh and inspect the planned actions before a mutation.

For a version 2 or 3 manifest with `coordination.mode: "active-active"`, run this
read-only handoff check before planning a mutation or taking over from another
device:

```bash
syncwheel handoff
```

## Mutation Rules

For `repository_mode: "journal"`, do not use stack or integration commands.
Use `check --no-fetch` for local journal validation and `journal status` for the
remote tip. Then plan with `journal snapshot` or `journal publish`;
add `--apply` only for an authorized commit or fast-forward push. To catch up
with other writers, use `journal pull` (plan) and `journal pull --apply`, never
a raw `git merge` or `git pull`. Snapshot and publish fetch first and automatically
replay unpublished diverged snapshots using isolated recovery. Conflicts stop
with exit code 2 and preserve local state; publish never force-pushes. For snapshots
published elsewhere and superseded remotely, preview `journal realign`, then use
`journal realign --apply` only when authorized. It proves historical content
equivalence and archives uncommitted files before aligning. An unproven preview
returns `acceptance-required` and exit 2, listing full SHAs, subjects, publishing
refs as `{remote, ref}`, per-path blob/mode pairs and `saved_paths` to be archived,
not reapplied. Both previews perform the same obstruction/index checks. If no
snapshot is published, use `journal recover`. Local path detection excludes
known self remotes; after backup, any remote advertising the exact new backup
ref and object ID is also excluded. Servers hiding that ref can conceal opaque
self aliases from this observation.
To accept superseded snapshots already published elsewhere, use `--apply`, repeat `--accept-superseded <full-40-hex-SHA>`
for exactly the unproven set, and supply a non-empty `--reason` and the preview's
`--plan-digest`. In a mixed set, keep local-only work unless you judge it
superseded; only then publish it elsewhere before acceptance. Changed heads,
tips or unproven path/blob/mode entries require a new preview. Publishing ref
lists are excluded from the digest, but every accepted commit must remain
published at each recheck. The automatic path keeps its original fetch sequence
and probes only the new backup ref on publication providers after backup.
Acceptance flags are refused for fully proven snapshots. Accepted realignment
rechecks publication; backup reachability is verified before the branch moves.
The private receipt records the decision and
exact recovery commands: `git show` for blobs and root-anchored deletions,
`git ls-tree` for gitlinks, and `git diff <backup-ref>^1 <backup-ref>` for saved
working edits. Backups cannot hold submodule commits; retain those repositories
separately. Successful receipts omit `remedy`. Patches are not reapplied and
nothing is pushed. Resolve journal conflicts yourself: run `journal pull --apply --park-conflicts`, merge
each parked `conflict` entry into the working tree keeping both sides' intent,
then `journal publish --apply`. Ask a human only when the sides contradict. Scheduler
install/remove is also plan-first and Linux-only.

Keep attribution within the repository's delivery mode. Product commits in a
stack-managed integration projection belong to a declared stack or approved
historical product classification. Journal changes use the journal lifecycle;
Syncwheel source maintenance uses the separate native-maintenance procedure;
manifest and other control-plane metadata changes use an admin checkout or a
dedicated maintenance PR, excluded from `integration.stacks`. Preserve owner,
reason, change and review evidence through the applicable path rather than
turning these administrative changes into product stacks.

For behavior sign-off, assess the delta since the approved revision against the
accepted scenario; renew sign-off only if expected behavior changes or impact
is uncertain. A confirmed repeat violation requires independent review of the
attributed agent's next publication across lanes; a lane successor does not
inherit that requirement unless independently found responsible. Hold only the
affected delivery pending verified recovery and attribution.

When Agentwheel delegates Git revisioning to `syncwheel revision-provider`, it
must persist its start receipt, call `check` on a clean integration checkout,
perform the file mutation, then call `preflight` with exact before/after hashes
before `finalize`. In active-active mode both gates require fresh, published,
fully aligned handoff state; offline or stale coordination fails closed before a
provider journal is prepared. The provider never publishes the resulting draft.

- `reconcile` is read-only by default.
- `sync`, `publish`, `reconcile --apply`, stack rebuilds, integration rebuilds, branch deletion, and
  pushes are mutations.
- `channel contract`, `channel list`, `channel show`, `channel diff`, `channel
  plan`, `channel operation list/show`, and `channel receipt show` are
  read-only. `channel operation reconcile` is also read-only until `--apply`
  appends a receipt. Every channel mutation previews a `channelPlan`; run it
  only with the exact `--plan-digest ... --apply`. A stable optional
  `--operation-id` is excluded from the digest and binds
  started/prepared/receipt evidence.
- Treat `channel publish` as an exact-lease operation; a published channel
  branch is not evidence of an environment deployment.
- `channel create` claims only a new, unowned ref. It refuses existing local or
  remote refs and protected base, integration, stack, target, and coordination
  branches; v0.33 has no implicit adoption path.
- After an uncertain local-ref or remote outcome, inspect the operation and run
  digest-bound `channel operation reconcile`. Reconciliation only observes and
  appends a terminal receipt; it never retries the mutation.
- A channel pins its base as well as its stack revisions. Only `channel refresh`
  advances the base pin. Preserve exact `depends_on` closure/order. A
  channel-local resolution is bound to the raw pins; composition edits
  invalidate it and promotion copies it with the source pins. Shared channels
  refuse draft-stack publication; ephemeral channels may use drafts, and
  active-active channels must use the coordination remote.
- Never mutate branches from a dirty checkout.
- Use `--reason` when the exact subcommand's help lists it. Otherwise, record
  the reason and command in the work receipt.
- Rebuilds do not create a worktree. Author and commit in a governed lane; use integration for
  shared validation. Use `--replay-mode desk` only to resolve a conflict or validate a
  non-empty materialized stack when integration cannot safely run it; put it under the declared
  Syncwheel worktree root.
- A plumbing conflict stops and prints the `--replay-mode desk` retry command. Take it: `stack absorb`
  and `stack resolve-integration` need a checkout that plumbing never created.
- After a refusal on managed state, stop and report the command, error, and documented
  remedy. Do not bypass it with a raw `git push`, a manual managed manifest or
  coordination state edit, or an internal mutation helper.
- If publication reports a mergeable race, inspect `handoff` and use
  `publish --accept-merge` only after explicitly accepting the disjoint-stack
  merge. Do not retry a failed lease silently.
- Use `worktree lock <stack>` before retaining a tombstoned worktree for local
  investigation. `gc --apply` never deletes remote branches.
- After rebuilds, diff the result against the expected post-fix state so stale manifest projections
  do not silently revert work.

For several fast-forwarded managed refs, preview `coordination repair` with
`--freeze-backend fast-forward-state-cas` and one `--ref` per drifted ref. Name
exactly the drifted set; omitted, aligned extra or duplicate refs are refused.
Review every proof in the version 2 `refProofs` map, then apply that exact plan.
One state-only CAS repairs the entire set; missing refs and digest migration/heal
remain single-ref. Single-ref schema 1 plans remain compatible. Joint plan/apply
requires 0.53.25. Reading repaired state and publishing stacks afterwards are
tested down to 0.47.10; claims backfill and scalar repair on it with 0.53.22.
These older readers do not validate version 2 evidence; versions before 0.47.10
are unverified. Older executors cannot apply multi-ref plans. Validate version 2 evidence strictly only in scope
`repair-evidence-set:v2`; under any other scope inherited evidence is inert
history, never an authorization proof. Children written by older backfill
writers remain readable. Current writers remove or replace inherited set
evidence; backfill validates its child before publication. The proof remains
in the repair parent.

## Install The Skill

When Agentwheel is available:

```bash
agentwheel doctor --adapter codex --local --skill syncwheel --source github:NestDevLab/syncwheel
agentwheel install github:NestDevLab/syncwheel --adapter codex --local --skill syncwheel
```

## Handoff Shape

End with:

- manifest tracking status
- worktree cleanliness
- validation/check results
- commit/push state for git-tracked repos
- active-active handoff state, pending merge decision, and cleanup candidates
- any branch or remote action still needing a human decision

## Key References

- Install handoff: `install.md`
- AI agents: `docs/ai-agents.md`
- Lightweight delivery, acceptance evidence and delivery boundaries:
  `docs/ai-agents.md#lightweight-delivery-and-acceptance`,
  `docs/ai-agents.md#delivery-boundaries-and-violations`
- Agent procedure: `docs/agent-procedure.md`
- Manifest tracking: `docs/manifest-tracking.md`
- Active-active protocol: `docs/design/active-active-coordination.md`
- Agentwheel revision provider: `docs/revision-provider.md`
- Deployment channels: `docs/deployment-channels.md`
- Core procedure: `docs/core-procedure.md`
