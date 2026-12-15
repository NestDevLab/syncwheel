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

This feature frees no disk space. Only `gc --apply --delivered` sets exactly
proved delivered folders aside intact, by atomic rename under an owned Git
worktree lock followed by `git worktree repair`. Preview with `gc --delivered`;
`--no-fetch` uses local receipts and refs. Branches, ignored files and complete
Git administration stay intact. There are no copies, snapshots or deletion
states. Deletion is future work.

The delivery proof requires the exact merged PR head, target and merge ancestry.
Local receipts can supply evidence when the forge is unavailable. A different
branch needs proven own commits beyond its starting point. Refuse primary or
current directories, missing registration, foreign locks or owners, active
coordination leases or stack locks, dirty Git status, Git operations in progress,
initialized submodules and non-regular `.git` pointers. Process checks reuse the
existing visible-cwd guard from `retire-copy`; rename preserves open files,
mappings and bind mounts. There is no additional namespace/process scanner.

Record the intent before locking and moving. Match pending plain checkouts by
recorded path and device/inode, as well as lane/desk generation or own lock.
Resume interrupted set-aside with `gc --apply --delivered`. The own lock stays
throughout rename/repair, so Git prune cannot discard its administration.
After recording the set-aside receipt, close only the matching registry record
with CAS. A delivered lane/desk whose folder and administration are already gone
may close only its record; keep its branch. Missing administration while a folder
remains holds explicitly and names repair; nothing is reconstructed.

`worktree list` and `status` list operation ID, original path, branch, set-aside
time and restore command. Only `worktree list` and restore previews calculate
size, using `lstat` and directory enumeration; symlinks are not followed or files
read. Unreadable sizes are unknown. Status, delivered gc and internal views omit
size and never walk saved folders. Listing never changes the ledger or registry.

`worktree restore-retired <id>` previews; add `--apply` to rename back and repair.
Refuse an occupied original path. Preserve files, index, administration and stash;
undo only this operation's own HEAD/reflog changes. Reattach the saved branch only
if unchanged and not checked out elsewhere, otherwise leave detached and report
it. Retry the same restore after interruption, or resume it through explicit
delivered gc. Before unlocking, record durable retention and renew the lane lease.

Ordinary cleanup, expiry, automatic preflights, branch pruning and bulk delivered
gc protect both set-aside and restored folders, whatever their lease, head or
files. A new lane/desk at an old path is a distinct subject. Only an action naming
a restored subject can end retention, and only after success: `worktree release
<lane> --reason <reason> --apply`, or `gc --apply --delivered --lane <lane>`.
A plain checkout or desk uses its printed restored operation ID as gc selector.
An interrupted named set-aside stays protected for the same named retry. Ending
retention after its durable receipt is idempotent on resume.

Suggested release commands preview first, without `--apply`. Release removes the
folder including ignored files; the restored lane's release preview lists them.
To free disk space, restore the folder and release its lane, or remove it manually
after checking its contents. Ordinary cleanup already on main is unchanged:
explicit named release and expired-lane cleanup may remove folders including
ignored files, and coordination gc may remove eligible tombstoned worktrees,
branches and old backups. Those paths respect retirement/restore protection.
Plain `gc --apply` and automatic steps never set folders aside.
