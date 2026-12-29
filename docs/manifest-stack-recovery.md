# Withdraw a ledger-owned control declaration

Before 0.53.30, `stack sync` left a git-tracked shared manifest uncommitted, and
later publication and archive commands refuse that state. To keep the stack,
[finish the sync](#finish-an-uncommitted-stack-sync). To withdraw an unpublished
stack instead, when the only change is the exact declaration recorded by native
stack operations, inspect an explicit withdrawal plan from the primary checkout:

```bash
syncwheel manifest recover-stack example --reason "Declaration belongs in a personal manifest"
```

Review the stack, current primary HEAD, source tip, ledger evidence, preserved
commits and recovery refs. The plan removes the selected declaration and its
integration membership, including an earlier generation already committed in
HEAD. It does not undo product commits. Apply only the reviewed digest, keeping
the same reason:

```bash
syncwheel manifest recover-stack example --reason "Declaration belongs in a personal manifest" \
  --plan-digest DIGEST --apply
```

The command proves the complete manifest difference against HEAD and the native
ledger, retains all proven source generations, and creates a control commit that
changes only the manifest. A compensating ledger snapshot withdraws the stack
while retaining the original events. Source branches, foreign lanes, product
files, ignore files and remote refs remain unchanged. Nothing is pushed.
If HEAD already contains the desired manifest bytes, recovery reuses HEAD and records
the compensation without creating an empty commit. A nonempty manifest-only
commit is control metadata in validation and integration reconciliation; it does
not add an undeclared product commit requiring stack classification.

This recovery requires the canonical, git-tracked, non-coordinated delivery
manifest in its primary checkout. Staged changes, unrelated dirty files, manual
manifest edits, missing history, dependencies and unproven source movement refuse.
A matching stack ID alone is not ownership proof. Preview is observational and
does not create Git objects or recovery files.

Native publication or merge receipts and existing remote-tracking publication
refs also refuse. This is an offline recovery: missing local evidence does not
prove current remote absence. Inspect publication history before withdrawing a
declaration; the command preserves remote and source refs in every case.

An interrupted apply retains its original plan and explicit recovery intent.
Repeat the same command with the same digest to finish only that transaction.
Other commands must not resume it implicitly. Concurrent changes still refuse;
preserve them and inspect the reported conflict rather than editing the receipt,
restoring the manifest manually or bypassing a guard. After success, inspect
`status` and `ledger show` before the normal delivery workflow.

`manifest recover-control` handles a different case: a native replay backup and
an unchanged replay manifest. It is not an undo command for an edited declaration.

## Finish an uncommitted stack sync

Repeat the sync from the primary checkout, for a published or unpublished stack:

```bash
syncwheel stack sync example
```

It creates the missing control commit, which contains only the manifest, and pushes
nothing. It accepts the change only when all of these hold:

- the manifest is exactly the one saved by the last recorded sync of that stack,
  and differs from HEAD only in that stack's commits, with an unchanged file mode
- the source branch is still at the last recorded commit
- nothing is staged and no other tracked file has changes; untracked files are left alone
- the integration branch is checked out, with no unfinished Git operation

Manual edits and any other difference refuse without writing. If the source branch
moved, keep its newer commits on another branch, return the source to the commit
named in the refusal, sync, then restore the newer commits and sync again. Set other
tracked changes aside with the printed `git stash` command.

If Git tracks the manifest but `syncwheel_tracking` is missing or `local-only`,
`stack sync` saves it without a control commit, and later commands refuse the modified
file. With the rest of the primary checkout clean, rebuild the integration branch:

```bash
syncwheel int rebuild --reason "Record the synced stack"
```

This commits the manifest when the policy is missing or active-active coordination is
enabled. In a `local-only` repository without coordination, it drops the manifest from
the integration branch instead. It cannot settle a `local-only` manifest that the
integration base itself carries. In that case, if the repository shares its manifest,
run the printed `repo tracking set git-tracked --apply`. If that leaves
`.syncwheel/manifests/README.md` staged, unstage it with the printed command.

A sync run from a lane's own copy of a git-tracked manifest refuses and prints the
command for the primary checkout. Earlier versions left that copy modified. Sync the
stack from the primary, then inspect the copy in the lane with
`git diff -- .syncwheel/manifest.json`. Discard it with
`git restore .syncwheel/manifest.json` only if the sole difference is that stack's
commit list. Otherwise it holds an edit that exists nowhere else: keep it.

If a sync is killed after its control commit but before the index update, the manifest
shows as staged although the working file matches HEAD. Later commands recognize this
state and print `git restore --staged -- .syncwheel/manifest.json`.

## Publishing a shared control change

Local recovery does not publish the integration branch or its local ancestry.
Follow the [manifest maintenance rule](manifest-tracking.md): compare the reviewed
removal with the current remote delivery manifest first. If that manifest already
lacks the declaration and membership, there is no patch to publish for this
withdrawal. Do not copy unrelated local control changes onto the remote base.

When the remote still needs the removal, use a dedicated maintenance PR with an
ignored personal manifest, a distinct integration branch, and the repository's
existing worktree root. Here `main` is the verified remote delivery branch:

```bash
syncwheel init --personal control-maintenance --canonical-remote origin \
  --publication-remote origin --base-branch main \
  --integration-branch integration/control-maintenance/main \
  --syncwheel-tracking git-tracked --no-coordination --worktree-root var/syncwheel
syncwheel stack create control-maintenance --personal control-maintenance \
  --branch maintenance/withdraw-declaration --base BASE_SHA \
  --target-remote origin --target-branch main
syncwheel worktree open control-maintenance --into control-maintenance \
  --base BASE_SHA --personal control-maintenance --json
```

In that governed source lane, prepare and commit only the reviewed declaration
and membership removal on the current delivery base. Restore the single manifest
from the recovery commit only when the base manifest is byte-identical to its
parent; otherwise reapply the semantic removal to the current base. The source
tip must have `BASE_SHA` as its unique direct parent. Return to the primary
checkout, where the personal manifest was created, to register and publish it:

```bash
syncwheel stack set control-maintenance --personal control-maintenance \
  --base BASE_SHA --adopt-tip TIP_SHA
syncwheel stack set control-maintenance --personal control-maintenance \
  --base BASE_SHA --adopt-tip TIP_SHA --plan-digest DIGEST --apply
syncwheel stack push control-maintenance --personal control-maintenance --dry-run
syncwheel stack push control-maintenance --personal control-maintenance
```

Open the maintenance PR against the verified delivery branch using the approved
PR client. The maintenance stack belongs only to the personal manifest, not to
the shared manifest's `integration.stacks`. Follow normal review and checks, then
review `int rebuild --dry-run` through the repository's authorized integration
procedure. A refusal stops this route: there is no raw-push fallback and no reason
to publish the primary integration ancestry merely to deliver this control patch.
