# Defer a stack with retained history

`stack archive` removes a stack declaration and its integration membership
without claiming delivery, ancestry, or patch absorption. Use it when work is
being deferred and must survive rebuilding integration.

Preview, review the exact endpoints, then apply the same request:

```bash
syncwheel stack archive feature --reason "Deferred pending review" \
  --resume-intent "Review retained commits before adding them to integration"
syncwheel stack archive feature --reason "Deferred pending review" \
  --resume-intent "Review retained commits before adding them to integration" \
  --plan-digest DIGEST --apply
```

The preview is read-only. It binds the complete manifest generation, local
source tip, each declared source and integration commit (including a resolved
integration replacement), coordination state, managed remote refs, and the
source claim. Missing remote objects require an explicit fetch or handoff before
planning. Active writer lanes, source checkouts, locks, dependent stacks, and
referencing channels must be resolved first. There is no force option.

Apply atomically creates immutable local `refs/archive/<source-epoch>/<stack>/
<generation-digest>/<endpoint>` refs. An existing endpoint is accepted only at
its exact intended SHA. Every declared commit must be reachable from a retained
ref before the native close protocol runs. Source branches and remote refs are
preserved. Product files and `origin/main` are unchanged; the ordinary control
manifest commit may advance local integration.

The local `stack_archive_prepared` event and the close intent/receipt record the
plan digest, full endpoint IDs, source generation, reason, resumption intent,
retention timestamp, and a 30-day minimum retention requirement. Archive refs
are never automatically expired. Archived source branches are excluded from
tombstone garbage collection, including in other clones; removal requires a
separate explicit recovery review after the retention period. Local archive refs
are not remote backups: retain the clone and its existing remote source branches.

Active-active archival uses the existing exact-lease claim tombstone and
append-only coordination state publication, then saves the local manifest. It
does not delete remote branches or claims. The inert state remains evidence.
A publication failure preserves the declaration and archive refs. Retry the
exact command and digest: a landed close is recovered from its operation token
without republishing, while a changed generation or lease fails closed. A
completed request is idempotent and cannot archive a newly recreated stack.

Inspect `syncwheel ledger show` for the receipt. To resume, inspect the retained
commits and create a new native stack with the reviewed endpoints; archival does
not automatically restore or apply deferred content.

## Release a replay desk

A source branch checked out in a persistent replay desk must be released before
archiving its stack. Desks created by `stack rebuild --replay-mode desk` are
registered separately from writer lanes and appear in `worktree list --json`
under `desks`. A pre-existing checkout reused during replay is not automatically
registered as a Syncwheel desk.

Stop the desk's editors, builds and other writers, then preview and apply the
same request with the returned digest:

```bash
syncwheel stack release-desk feature --reason "Release completed review checkout"
syncwheel stack release-desk feature --reason "Release completed review checkout" \
  --plan-digest DIGEST --confirm-writers-stopped --apply
```

For a desk created before registration was available, verify its ownership and
add `--legacy-worktree PATH` to both commands. This explicitly selects one
checkout; a matching pathname alone does not establish ownership. The primary,
governed writer lanes and ambiguous checkouts are not eligible for this path.
Keep the same `--personal` or `--manifest` selection that identified the stack.

The preview binds the selected stack, checkout identity, source tip, index and
files. Apply rechecks those inputs, saves the tip and separate index, staged and
working state in local recovery refs, and verifies recovery before removing the
checkout and Git registration. The source branch remains available. Retain the
returned `recoveryRefs`; these are local recovery evidence, not a remote backup.

`--confirm-writers-stopped` is an operator attestation. A Git worktree lock does
not stop a process that already has a file open. Detected changes preserve the
desk or its reported quarantine instead of completing removal. Unsupported
states or data must be resolved without discarding them before release. If a
removal is interrupted, follow the printed recovery instruction for that exact
plan; a replacement checkout at the same path is not the original desk.

After a successful release, retry the original `stack archive` preview.

### Release a clean legacy replay desk with private Git custody

Use the primary or personal manifest that declares the desk's branch. An existing
branch on the canonical private remote must point to the exact desk tip:

```bash
syncwheel stack release-desk feature --personal NAME --legacy-worktree PATH \
  --existing-private-branch BRANCH --reason "Retire completed review checkout"
syncwheel stack release-desk feature --personal NAME --legacy-worktree PATH \
  --existing-private-branch BRANCH --reason "Retire completed review checkout" \
  --plan-digest DIGEST --confirm-writers-stopped --apply
```

This path requires a clean index and checkout. Tracked gitlinks must be present
as empty directories. Missing, populated or redirected gitlinks and submodule
administration in the linked worktree prevent release. Apply preserves the exact tip and Git
administration in local recovery refs, then removes the checkout without force.
Use the same arguments and digest to retry an interrupted release.

On Linux, this mode also retains POSIX access and default ACLs. Decode
`linux-posix-acls.json` from the base64 members of the returned admin recovery
blob. Its `checkout` and `admin` maps contain relative paths (`.` is each root),
and base64-encoded bytes keyed by ACL xattr name. These are numeric-ID ACLs.
Restore them on the corresponding recovered paths after recreating files and
directories, without following symbolic links, and verify the resulting xattr
bytes. Non-ACL extended attributes prevent release.


### Release a clean registered replay desk after a device ID change

For a desk registered to the canonical manifest, verify that its checkout and
Git administration kept their original inode numbers and that only their device
ID changed. Identify an existing branch at the exact desk tip on the canonical
private remote, then preview and apply the same request:

```bash
syncwheel stack release-desk feature --existing-private-branch BRANCH \
  --attest-device OLD:CURRENT --reason "Retire completed review checkout"
syncwheel stack release-desk feature --existing-private-branch BRANCH \
  --attest-device OLD:CURRENT --reason "Retire completed review checkout" \
  --plan-digest DIGEST --confirm-writers-stopped --apply
```

A closed stack remains eligible when its unique desk registration still matches
the canonical manifest and exact branch. This mode requires a clean checkout
and index, including ignored paths, and refuses submodules and interrupted Git
state. It verifies private custody and retains local Git recovery refs for the
tip and worktree administration, then removes only the checkout and its desk
registration. If interrupted, retry with the same digest and arguments.



### Release a completed detached integration replay desk

Stop all processes using the exact checkout. Select its manifest and pass an
existing branch at the exact replay commit on the canonical private remote:

```bash
syncwheel int release-desk --worktree PATH --existing-private-branch BRANCH \
  --reason "Retire completed replay checkout"
syncwheel int release-desk --worktree PATH --existing-private-branch BRANCH \
  --reason "Retire completed replay checkout" --plan-digest DIGEST \
  --confirm-writers-stopped --apply
```

The command requires the selected completed replay receipt and a clean detached
checkout without submodules, extra filesystem metadata or unresolved Git state.
A completed historical receipt remains eligible after its input manifest changes.
Apply retains the exact commit and a local Git blob with the original receipt
and worktree Git records, removes the linked checkout without force, then clears
the active receipt. It leaves the private branch intact. After an interruption,
retry the same reviewed command. Retained paths after a partial removal require
inspection. The recovery refs are included in the release output.
