# Syncwheel post-delivery housekeeping

Status: implemented. This document records the supported workflow and its
safety boundary. The earlier proposal for `--merged-by-content` was superseded
by the stronger `stack close --reason absorbed` proof.

## Close proof

Use the proof that matches the delivery method:

```bash
syncwheel stack close <id> --reason merged    # declared commits reached the target
syncwheel stack close <id> --reason absorbed  # squash/rebase final content reached the target
```

`merged` requires every declared stack commit to be reachable from the target
branch. `absorbed` fetches the current delivery tip and verifies the fully
composed stack result across every touched path. It accepts equivalent squash or
rebase output and rejects incomplete delivery or a later revert. Neither normal
path needs `--force`.

`--force` remains an explicit escape hatch for closing without ancestry or
absorption proof. It is not the squash-merge workflow.

## Local cleanup

Closing shared stack state and reaping local resources are separate operations.
After a proved close:

```bash
syncwheel validate
syncwheel gc
syncwheel gc --apply
```

`gc` plans first, preserves dirty or conflicted worktrees, and removes only
resources the plan proves safe to reap. Another machine cleans its own local
worktrees; shared manifest and ledger state remain the coordination contract.

## Agent rule

Before the first use of a mutating subcommand in a session, and after an upgrade
or syntax error, run its exact nested help, such as:

```bash
syncwheel stack close --help
syncwheel gc --help
```

The installed help is authoritative for that version's flags and defaults. If
it disagrees with repository documentation, verify the installed version and
source documentation before changing repository state.

## Acceptance coverage

- ancestry delivery closes with `--reason merged`;
- equivalent squash and composed squash delivery close with `--reason absorbed`
  and no force flag;
- incomplete delivery and reverted content are rejected;
- dirty or conflicted worktrees remain preserved during cleanup;
- repeated cleanup converges to a no-op.

## Delivered worktree retirement (0.54)

Preview `syncwheel gc --delivered` and apply with `syncwheel gc --apply --delivered`.
Without `--delivered`, explicit `gc --apply` also processes the existing expired-lane,
tombstone and backup categories. `--lane <id>` selects exactly the named governed
lanes; it never cleans other lanes or artifacts. JSON and text always expose
`delivered_worktrees.candidates`, `held`, and `unknown`. A preview writes no
repository state. Coordination cleanup previews fetch state into a disposable repository, or use
local state refs with `--no-fetch`;
delivery ancestry is checked against a freshly fetched target in a disposable
Git repository, without updating the source clone's refs or objects.

Delivery requires an exact merged PR head, its delivery base, and the merge
commit reachable from the updated target. A successful local merge receipt and
its prepared plan, or a bounded GitHub adapter observation, supply that evidence.
The last worktree HEAD reflog entry must precede or equal `mergedAt`. Ancestry
alone, a PR merged into an intermediate branch, a fresh lane at the base, and a
worktree opened or moved to an old delivered head after its merge are insufficient.
`--no-fetch` reads only local receipts and refs, never the forge, and reports that
limitation. Diagnostics compare local receipt heads with recorded worktree heads or lane
branch tips and suggest a `gc --delivered` preview. They do not run the full
delivery, content, submodule or process proof. Worktrees without matching delivery
evidence are `unknown` and receive no local safety probes; `held` means a
delivery match was found but retirement was refused. Missing desks without
delivery evidence are also held, because their registry records need recovery.

Eligible paths are registered worktrees within the current Syncwheel root, plus
governed lanes whose exact recorded path and branch match Git registration under
the primary checkout (including an old root). Other paths are reported and held.
Primary/current checkouts, foreign locks, local changes, untracked or valuable
ignored files, Git operations, visible processes, live foreign owners, stack locks
and active coordination leases prevent removal. Unknown/remote owners remain
protected until their recorded lease timestamp passes, even with `expiry: off`.
Ignored caches allowed for regeneration are `__pycache__`, `*.pyc`, `.pytest_cache`,
`.mypy_cache`, `.ruff_cache`, and `node_modules`.

Initialized submodules are checked recursively: no local changes, valuable ignored
files, stashes or operations, and every local ref and HEAD reachable from
remote-tracking refs, including annotated tag objects. Otherwise
`submodule_recovery_required` retains the worktree.
The full proof is repeated under the retirement lock immediately before Git's
forced worktree removal. Detached HEAD first receives a local recovery ref.

Retirement removes only the directory and its Git registration. Local branches
and remote refs stay; no push is performed. Delivered lanes take precedence over
expired-lane cleanup. Local intent and terminal ledger events make interruption
recovery idempotent and bind it to the lane generation, head, branch, PR and merge
commit. Terminal events record reason `delivered` and `branch_kept: true`.
Retry the same `gc` selection after interruption; held entries name their remedy.

Journal repositories allow `gc`, restricted to this delivered section regardless
of flags. It does not write the manifest, change journal content, delete branches
or backups, or run coordination/tombstone cleanup. Other journal command
restrictions remain in force. Merge-time automatic settlement is separate work;
this release does not automatically close a stack after merging its PR.

## Missing folders and registered desks

A governed lane whose folder and Git registration are already absent can retire
its record while keeping its branch. Its local branch tip must be the exact
merged PR head, with the same base and merge ancestry proof. Its `created_at`
must precede the merge instead of relying on the removed HEAD reflog. The path's
parent must exist; a moved, locked or prunable registration for its path or branch
holds the lane. Foreign owner and coordination protections still apply with
expiry disabled. A reappeared folder stops apply before any retirement write.
The receipt records `folder_already_absent: true`.

Registered replay desks retire their records together with their folders.
Present desks require exact path, branch, Git administration and recorded inode
identities. Missing desks require both path and administration absent, a present
parent, no registration for the branch or path, no overlapping lane, and no
pending desk release. They have no creation timestamp, so record-only retirement
does not impose the lane timestamp rule. A pending `stack release-desk` must be
resumed through that command. Local branches and earlier recovery receipts/refs
remain unchanged. The shared desk lifecycle registry lock, CAS and local ledger
make every checkpoint resumable, including after folder removal.

A run reads merge facts and updated delivery targets once, before taking the
registry lock. Immediately before each removal it repeats only local proofs.
Deinitialized submodule data remaining under the worktree administration's
`modules/` is held unless it maps to a checked and proven submodule. Worktree-local
`refs/worktree/*` and `refs/bisect/*` must be preserved before retirement.

Plain `gc --apply` retains startup adoption/preflight/manifest-recovery checks,
registry recovery from the ledger and stale-lock pruning, excluding delivered
lanes from legacy reap. Delivered-only and journal apply own only their local
retirement lifecycle. All previews remain write-free. Journal admission always
excludes Syncwheel ledger metadata, even without a configured journal exclusion.
