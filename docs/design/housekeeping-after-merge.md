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
The full proof is repeated under the retirement lock before removal; the final
status and process probe follows immediately before Git removes the worktree.
Plain removal is preferred; only Git's submodule refusal permits a forced retry
with another full proof. Detached HEAD first receives a local recovery ref.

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

## Operation identity and observation limits

An unfinished intent binds the exact head, branch, lane generation, desk
generation and Git administration directory. A changed binding starts a new
operation and recovery anchor; a completed terminal is never a resumable intent.
Terminal replay only finishes matching registry metadata after folder removal.
It cannot adopt a new worktree or a reopened lane on the same path. Creation time
is waived only for the same operation and lane generation. Immutable merge facts
recorded with an intent remain evidence, independent of lifecycle completion.

Only active lanes without pending legacy cleanup intents can use delivered
retirement. Finish an interrupted legacy release through its original lifecycle.
The optional `delivery_hint` is advisory and never replaces lane health codes or
remedies. Default delivery targets use `canonical_remote`, as stacks do. A live
lane on a different PR head branch is held until its lease timestamp expires.

Any unproven nested `.git` entry holds, including inside ignored dependency and
cache directories. A bare repository signature (`HEAD`, `objects`, `refs`) is
also checked there. Worktree-specific `refs/rewritten/*`, as well as worktree and
bisect refs, must be preserved. Commits reachable only from the worktree HEAD
reflog are anchored automatically before removal, using only the tips of that
commit graph, and recorded in
`reflog_recovery_refs` in the durable receipt. Resume also enumerates the exact
operation prefix, recovering a ref created just before its event was interrupted.
Text output lists every recovery ref. Commits already retained by the
kept branch's own reflog need no extra anchor, including amended or rebased
predecessors. Anchoring failures hold. Submodule administration is removed with
the worktree, so its branch reflogs do not count as retained history: reflog-only
submodule commits still require external recovery before retirement. A failed Git
worktree enumeration is unknown, never evidence that a folder is unregistered.

Process checks cover cwd, root and open file descriptors. Planning scans `/proc`
once for all delivery-matched subjects, using path strings with component
boundaries. Apply defers process checks to one fresh scan per removal attempt
(or record-only closure), without repeating them in intermediate full proofs. Permission-denied
observations for any user do not hold; their distinct process count is reported
once per run as `process_visibility.unreadable_processes` and in text. The
existing `unreadable_other_users` field counts its foreign-user subset. A process
or descriptor that disappears during the scan is skipped. A positive match
holds, and an unusable `/proc` holds as `in_use_unknown`. Limited visibility is
not proof that inaccessible processes are inactive.

Before removal, run the fresh process scan first, then repeat all mutable local
proofs: worktree registration and HEAD, reflog, owner/coordination gates, nested
repositories, recursively proven submodule contents, refs and stashes, and the
fresh-index comparison that detects skip-worktree and assume-unchanged edits.
A newly observed reflog-only commit holds this attempt; a new preview anchors it
through the normal lifecycle. This recheck does not perform another process
scan. End with ignored content and Git status as the last calls before removal;
no scan or ledger write sits between those last file observations and removal. Release Syncwheel's own
Git worktree lock and first try plain `git worktree remove`, preserving Git's
native dirt and foreign-lock checks. Force is allowed only after Git specifically
refuses submodule removal, with another full proof under the owned lock and a
fresh final probe. A single force cannot override a newly acquired foreign lock.
The durable `removal` result records whether force was used and why. Cooperative
writers are protected by ownership and visibility checks; an uncooperative writer
can still race after the final observation, especially on the forced submodule
path. The repeated local proofs are sequential, not atomic: an uncooperative
writer can change an earlier observed submodule while a later proof runs. The
post-process-scan interval through the removal invocation is measured on clean
plain and submodule fixtures; it is an observation, not a guaranteed time bound.
No filesystem-wide atomic snapshot or cross-user visibility is claimed.

One removal error is reported with completed results and a nonzero exit; other
items still run. If Git removed registration but left a folder, the dedicated
`retirement_folder_remaining` hold requires preserving its contents and explicitly
reconciling that folder before retrying. No raw directory deletion is attempted.
Automatic gc in sync/publish conservatively excludes locally evidenced delivered
branches from tombstone and backup deletion, without resuming completed intents.

Every gc caller also consults local merge facts and branch-kept terminal
receipts, even when no worktree record remains. Later gc runs preserve these
branches and exclude them from tombstone and backup deletion. Path observations
use lossless decoding; an individual planning error holds that item while other
items remain observable.

Apply releases only the operation's verified own lock in `finally`, including
refusals and errors. If a matching unfinished operation is held by the plan,
apply can release its stale own token without retiring the held folder. Preview
never releases a lock; foreign tokens stay intact. Diagnostic text escapes
undecodable filesystem bytes, including on strict UTF-8 output streams.

A matching unfinished operation can release its own stale lock on apply even
when delivery evidence is currently unknown; preview still changes nothing.
Completed-record observations are isolated per item. Apply reports a refused or
unreadable completed record in `failures` and continues with the remaining items,
retaining the refused registry entry for retry.
