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

Preview `syncwheel gc --delivered`; apply `syncwheel gc --apply --delivered`.
`--lane <id>` selects named lanes. Local branches and remote refs stay; no push
is performed. Version 0.54 does not automatically close stacks after merge.
Journal gc is restricted to delivered worktrees and never edits journal content
or the manifest. `--no-fetch` uses local receipts and refs only; ordinary preview
fetches delivery targets into a disposable repository without changing local refs.

### Set aside first

Delivery needs the exact merged PR head and base, with its merge reachable from
the updated delivery target. Successful local merge receipts remain usable when
the forge is unavailable. Ancestry alone is insufficient. A branch other than the PR head branch must
have commits beyond its recorded lane base or known branch creation tip; an
unknown start holds, and simply opening a branch at a delivered tip is insufficient. Foreign owners/locks,
active coordination, process use, tracked or untracked changes reported by Git,
Git operations in progress and initialized submodules hold phase 1.

No ignored-content inventory, configuration, pseudoref, stash or reflog proof is
needed in phase 1. The entire folder and Git administration stay intact. Before
moving, verify writable directories and record an intent. Keep the own lock
throughout an atomic no-replace rename and `git worktree repair`, under the same
declared root in a private random directory (mode 0700). The location must already
be ignored by the primary checkout; otherwise refuse. Repeat the cheap checks,
detach HEAD at the same commit, record a private stat snapshot and time, then
close the exact lane/desk registry record with CAS. Nothing is deleted in this run, even
with `--grace-days 0`. No copies or administration reconstruction are used.

Fingerprints are written once, atomically with file/directory fsync and mode 0600,
under the common Git directory's `syncwheel/retired-worktrees/<id>.json`. Ledger
events record only the SHA-256, file count and bytes. Later events contain the ID
and changed fields, merging with the original intent for recovery. Missing,
unreadable or digest-mismatched snapshots hold deletion but never prevent restore.
After restored/deleted receipts the snapshot is removed; retrying the same restore
or a subsequent apply cleans any terminal leftover after an interruption.

The meaningful lock reason starts with `syncwheel-retired:` and includes the
restore command. Native prune, including `--expire now`, skips locked worktrees.
Diagnostics recognise pending operations instead of classifying them as foreign,
expired or missing. `worktree list` shows each operation's ID, state, date, bytes,
delete-after date and restore command, also as JSON. A recreated original path
is reported and never overwritten.

### Restore before deletion

`syncwheel worktree restore-retired <id>` previews; add `--apply` to restore.
This works from every pre-deletion stage: rename back, repair registration,
reattach the recorded branch only if its tip is unchanged and it is not checked
out elsewhere, then release the own lock. Otherwise retain detached HEAD and
report `reattached: false`. Refuse an occupied original path. Preserve the current
files, index, administration and shared stash; undo only this operation's own
HEAD/reflog changes. Before unlocking, record durable retention in the lifecycle
ledger and renew the lane's normal lease for compatibility with older executors.
The lease is not the retention mechanism: even if it expires again, restored
lanes, desks and plain worktrees stay protected from expiry, automatic preflights
and bulk delivered retirement, including after edits, commits or amendments.
Only an explicitly named `worktree release <lane> --apply` or
`gc --apply --delivered --lane <lane>` ends retention. For a desk or plain checkout,
the displayed operation ID can be used as the named gc selector. Retention ends
only after a successful reap or a durable new set-aside receipt, idempotently on
retry. A refused or interrupted named action keeps protection; bulk gc leaves a
restored subject's unfinished set-aside for the same named retry. Previews list
these subjects as kept and print the applicable release command without
`--apply`, warning that release removes the folder including ignored files.
A restored lane's release preview inventories its ignored files even if dirty.
Registry records are matched by lane generation or desk identity. Pending plain
checkouts also match their recorded path together with device/inode, preventing
duplicate intents after interruption before the own lock.
External changes, including expiration by Git GC, are not rewound or
reconstructed. No recovery refs or reflog anchors are created.

### Delete only in a later explicit run

Only `gc --apply --delivered` can delete a previously set-aside folder. Plain gc,
automatic preflights and other commands never start or resume deletion. There is
no timer. The `worktree policy` preference `retirement_grace_days` defaults to 7
and must be positive. `--grace-days N` overrides it for one explicit delivered gc;
only that option accepts 0. Clock rollback cannot qualify an operation.

After the grace period, preview lists what will be deleted now. One strict
content check, only in phase 2, compares the recorded folder/admin stat data
(device, inode, mode, size, mtime and ctime), without hashing every file. Any
change holds, names changed paths and prints restore instructions. Process and
lock checks run again. Unknown administration entries, unique pseudoref/reflog
objects, worktree refs/configuration, nested repositories, hidden index edits,
initialized or deinitialized submodule data and valuable ignored files hold.
Files with clean/process drivers, ident or working-tree-encoding must contain
exactly the bytes a checkout would write. Other files use Git's normalised
comparison: line-ending-only differences are not compared byte for byte. `FETCH_HEAD` alone
never holds; sparse-checkout configuration keys are harmless. Unrelated Git
locks do not block every worktree.

Uncertain deletion stays held; the folder is kept and the reason and restore
command are printed. In particular, administration index/reflog/directory stat
changes caused by normal Git maintenance remain holds. No alternative semantic
index/reflog proof relaxes the snapshot. COMMIT_EDITMSG is accepted only when
literally empty or equal to HEAD's message after trimming whitespace; nontrivial
editor comments, scissors text or older reflog messages stay held. Missing sparse
paths that fail the fresh working comparison also stay held. Restore and make a
new explicitly named retirement when appropriate, rather than weakening checks.

Recognised caches include Python bytecode/tool caches and installed packages,
including nested node_modules, shipped fixtures, yarn state, modern mypy SQLite
caches, including numbered SQLite databases verified by their header, Vite and
Prisma client output. Valid pnpm workspace-state JSON is recognised; a virtual
`.pnpm/node_modules` layout without a small existing package proof remains held. Group nested caches under their top root.
Credential/secret/key-like names inside a real installed package are accepted
only when the entry is no newer than installer metadata. Newer or unqualified
entries hold and are named. `.env*`, npmrc/envrc, private `id_*` keys, databases and
dumps always hold, even when old. Outside packages the existing private-name rules
remain. Other newer package files are listed; age alone does not hold them.
Symlinks are not traversed. Files a person places inside recognised node_modules
packages or generated cache/bin/Vite/Prisma folders can be deleted in phase 2,
including custom source files. Keep personal work outside these folders or
restore the complete folder before any later explicit deletion.

Before the final rename to `proven-deleting`, record a pre-deletion checking
state. Repeat the cheap stat comparison after the rename, ignoring only the root
ctime change caused by that rename. Changes hold before any deletion; both a held
and interrupted checking state can restore from the new path. An interrupted
checking run requires restore before planning another retirement. Only after this
pass record deletion started. Delete without a timeout, then remove the matching
administration directory. Require the administration identity, owned lock token
and expected gitdir together, then atomically move it beside the snapshot, outside
`worktrees/`, before removal. Resume never touches another registration at the
old public name. The private directory also stays untouched if its identity,
token or gitdir cannot still prove ownership after an interruption. The hold
prints a no-clobber move that preserves the entire unknown directory for manual
inspection, followed by the command to finish the retirement. No replacement
proof or administration reconstruction is attempted.
A writer after this final observation can still race
rmtree: no atomic filesystem snapshot or exclusion of arbitrary writers is claimed.
Interrupted deletion only moves forward on the next explicit delivered apply; it can never restore
partial content. This path executes no Git inside the partially deleted folder,
including when its `.git` pointer has already disappeared. Missing administration
before deletion holds and preserves the folder. No forced Git removal is used.

### Missing folders, ownership and observation limits

A missing delivered lane or registered desk can close just its exact record when
its folder and administration are absent; retain the branch. A lane must predate
the merge. A remaining administration registration requires restoring the folder
and repairing it, or inspecting native prune's dry run, rather than pretending
that record-only closure completed. Pending desk releases retain their original
recovery command. Unrelated expired lanes, registries and branches stay intact.

Process checks cover cwd, root, descriptors and mappings. A foreign namespace's
direct bind of this folder or a child holds. A bind of a parent is only visibility:
translate actual process paths through its mount table into device/path pairs
and hold on real matches. A mapped file's device field need not match the mount
table: a translated path match holds. A foreign namespace with a root link other
than `/` holds as unknown because mount and path roots may differ.
Readable process paths that cannot be translated reliably hold cleanup;
unknown translation is never proof of absence. Ordinary shared host-root mounts do not
hold by themselves. Positive use or unusable proc data holds. Disappearing
processes/descriptors are skipped; permission-denied observations are counted as
limited visibility. Sequential proofs are not a filesystem-wide snapshot or
proof that inaccessible processes are inactive.
