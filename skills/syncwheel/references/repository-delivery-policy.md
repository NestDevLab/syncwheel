# Repository delivery policy

Use Syncwheel for managed stack, lane, composition, publication and recovery
operations. Ordinary Git reads, edits, commits and tests in the assigned source
surface do not require a global integration workflow; shared-primary and
managed-ref rules still apply. Explicitly authorized maintenance of Syncwheel
and its installation resources follows the existing
[native maintenance procedure](native-maintenance.md), not a duplicate workflow.

Review and delivery use the repository's effective authority and independent
review requirements. Do not change repository levels to obtain authority.

## Projects with separate Dev and production

Declare the release branch, Dev environment and deployment workflow in the
repository instructions. Delivery PRs target the release branch. Use integration
compositions and Dev previews when dependencies, required checks or the
requested sign-off call for them.

- Authorized direct release: qualify the PR, merge and deploy the exact
  release-branch artifact. Verify production, then align and verify Dev during
  the same delivery. Existing release restrictions still apply.
- Dev sign-off: obtain acceptance on the identified candidate before promotion.
  Requalify the affected behavior if it changes or impact is uncertain.
- Production sign-off: deploy under the applicable authorization and obtain
  acceptance on the verified live revision.

Record the PR, delivered SHA, artifact digest and environment verification in
the existing delivery record. If Dev alignment is pending, record its owner
and resume condition before closing the session.

Use the same checks for managed delivery and any explicitly authorized native
Git delivery. After merge, the custodian verifies the delivered content, closes
matching stacks with ancestry or absorption evidence and recomposes Dev from
the updated release base, preserving active stacks. A change already present
on that base needs no second replay.

## Complete source delivery

Repository work is not complete when files are merely edited.

- Before managed stack, lane, composition, publication or recovery work, use
  Syncwheel for repository discovery and tracking policy. If the tool is
  unavailable or cannot express the needed recovery, report that before
  mutating Git state. An ordinary-edit exception never bypasses a managed-state
  refusal; use the documented remedy or report the unsupported operation.
- For `git-tracked` source repositories, validate, commit the scoped changes and
  push the branch or authorized direct update unless the task owner explicitly
  requests an earlier terminal stage. An edit request does not imply local-only
  delivery merely because commit or push was not mentioned. Follow the actual
  repository authority and publication contract.
- Do not silently leave a dirty or unpushed source repository. If commit or push
  is blocked, report the exact blocker, files left behind and next command or
  decision needed. Ask when repository policy, risk or dirty state makes the
  correct delivery path ambiguous.
- For `local-only` repositories, keep Syncwheel metadata local, do not change
  committed `.gitignore`, and ask before pushing to a remote outside the task's
  ownership and authorization.
- Unrelated dirty files do not excuse incomplete delivery. Isolate the assigned
  paths, commit only the intended scope and report unrelated residue.

## Required stack integration

Use a normal Git worktree for private exploration, temporary fixes or work not
ready to enter a governed delivery lifecycle. Create a Syncwheel stack for a
declared change that must be integrated deterministically.

- New manifests require every declared stack in `integration.stacks`; do not
  create or retain a track-only active stack.
- Before migrating a legacy manifest, close stacks proved absorbed or
  abandoned, then run `syncwheel manifest require-integration --apply` and a
  dry-run `syncwheel reconcile` under the applicable mutation authority.
- A projection conflict requires an integration decision. Do not omit the stack
  or force a synthetic resolution. Resolve it in a dedicated worktree through
  the documented Syncwheel workflow, record resolved integration commits when
  needed and rerun validation.

## Tracking discovery and migration

For managed operations, inspect `syncwheel repo tracking status` before changing
coordination state. `syncwheel_tracking` is the durable decision, not a guessed
ownership heuristic.

- `git-tracked`: the manifest belongs in Git as the shared coordination
  contract. Syncwheel manages local metadata and worktree storage through the
  committed ignore policy.
- `local-only`: metadata stays local through `.git/info/exclude`; do not modify
  committed `.gitignore` for it.
- Missing policy: stop and ask the repository owner which mode applies, then
  persist the approved mode through `syncwheel repo tracking set`.

Ordinary reads, edits, commits and tests do not select this managed workflow.
Native maintenance uses its linked independent Git/forge procedure without
calling discovery or the installed revision provider.

Use Syncwheel for mode changes; never hand-edit ignore files or remove manifest
tracking manually:

```bash
syncwheel repo tracking set git-tracked --apply
syncwheel repo tracking set local-only --apply
```

The CLI owns managed ignore blocks and index migration. If manual ignore entries
would hide the manifest, pause for a repository decision rather than overriding
them.

## Agent-resource distribution and runtime drift

For repositories providing packages, rules, skills, plugins, settings,
instructions, hooks or runtime harness artifacts, use the owning artifact
manager and its configured distribution workspace. When Agentwheel owns these
resources, use its existing fleet/profile and source package or configuration;
do not copy generated resources directly into runtime homes.

Runtime harness edits are not durable delivery. Change the owning source package
or manager configuration, follow the approved source-delivery process, run an
intended-only manager dry-run, perform only the authorized install, and verify
the generated runtime result. Complete the source, configuration and lock-file
commit/push obligations as well; a runtime file change alone is incomplete.
Source-change authority alone does not grant runtime installation authority.

Treat a manual runtime hotfix as drift. Back-port it to the source package, use
the artifact manager's supported override/eject path, or remove it under the
applicable authorization before claiming completion. Do not claim success while
the scoped source or distribution configuration remains dirty or unpushed.
