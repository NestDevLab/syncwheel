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
repository state. Coordination cleanup previews use local coordination state;
delivery ancestry is checked against a freshly fetched target in a disposable
Git repository, without updating the source clone's refs or objects.

Delivery requires an exact merged PR head, its delivery base, and the merge
commit reachable from the updated target. A successful local merge receipt and
its prepared plan, or a bounded GitHub adapter observation, supply that evidence.
The last worktree HEAD reflog entry must precede or equal `mergedAt`. Ancestry
alone, a PR merged into an intermediate branch, a fresh lane at the base, and a
worktree opened or moved to an old delivered head after its merge are insufficient.
`--no-fetch` reads only local receipts and refs, never the forge, and reports that
limitation. Diagnostics use local evidence only and suggest `gc --delivered`
when sufficient evidence is available.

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
remote-tracking refs. Otherwise `submodule_recovery_required` retains the worktree.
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
