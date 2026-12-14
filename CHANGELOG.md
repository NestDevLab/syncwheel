# Changelog

## 0.54.0

- End restored retention only after successful release or durable set-aside,
  preserving named retry protection. Print release previews with ignored-file
  warnings and inventory. Coalesce plain pre-lock intents by checkout identity;
  hold translated mappings despite device discrepancies and foreign process roots.

- Isolate administration deletion in private custody and retain any directory
  whose identity, token or gitdir is unproven, including during resume.
- Check process-only filters, ident and encoding. Accept only the small numbered
  mypy SQLite/header, empty editor-message and valid pnpm JSON rules; retain holds
  for administrative refreshes, nontrivial editor messages, sparse absences and
  unproved virtual node_modules instead of adding replacement proofs.

- Retain restored lanes/desks/plain worktrees until explicitly named release,
  independently of their renewed lease, working state or branch tip. Match lane
  generations and desk identities rather than hiding new subjects at old paths.
- Require contributions beyond a known branch starting point unless the branch
  is the PR head. Translate parent mounts using actual process use and hold when
  readable paths cannot be translated reliably.

- Store stat snapshots once in private, digest-bound files instead of repeating
  them in ledger events. Keep restore independent of snapshots and clean terminal
  leftovers on retry. Recheck stats after the final rename while still restorable.
- Qualify shipped credential/key-like package content against installer metadata;
  retain newer/unqualified files and always retain strict private names.

- Set exactly delivered worktrees aside intact under an owned lock, retaining
  branches and remote refs; close matching lane/desk records. Add preview-first
  `worktree restore-retired` and list operation IDs, dates, bytes and restore steps.
- Delete only in a later explicit delivered gc after a configurable grace period
  and one strict stat/content proof. Resume interrupted deletion forward without
  running Git inside partial folders. No automatic deletion or timer.
- Keep phase 1 proofs limited to delivery, ownership, processes, Git status,
  operations and initialized submodules. Remove immediate deletion and reflog
  anchoring; retain private content and complete administration for restoration.
- Tighten phase 2 administration, filtered bytes and namespace process checks;
  recognise modern Python/JavaScript caches and report newer package files.
- Support missing delivered lanes/desks, local receipts during forge failure,
  delivered-only journal gc and write-free previews. Preserve branch-kept receipts
  across subsequent gc runs. Reserve ledger metadata from journal admission.

## 0.53.26 - 2026-12-14

- Clarify repair errors to claim certainty only with proof and give recovery steps. Refresh the startup update notice after an upgrade, and add guard and lease regression tests.

## 0.53.25 - 2026-12-14

- Repair an exact set of fast-forwarded managed refs through one reviewed coordination state update. Repeat `--ref` only with `fast-forward-state-cas`; bind every endpoint, tree and bounded commit interval, refuse partial or stale plans, and CAS only one append-only state child. Preserve schema 1 plans and evidence for single refs; use version 2 multi-ref plans and evidence with strict validation. Older executors cannot apply multi-ref plans, while older state readers treat their evidence as opaque. Strict version 2 evidence validation applies only in scope `repair-evidence-set:v2`; evidence inherited by an older writer under another scope remains readable as inert history and is never used as proof. Current writers remove or replace inherited set evidence, and backfill validates its child before publishing.

## 0.53.24 - 2026-12-14

- Add digest-bound, explicit per-commit acceptance of published superseded journal snapshots when exact historical blob proof is unavailable. Preview every unproven postimage, require the exact full-SHA set and a reason, preserve the recover route when nothing is published, exclude detectable self remotes, and reject local-only content and stale content plans. Report qualified remote refs without binding their list into the digest, show pending work archives in previews, recheck publication and backup reachability before accepted alignment, and retain private decision and recovery evidence including gitlinks and deletions. Exact blob/mode proof and non-forced publication remain unchanged.
- Detect local self transports through gitfiles, Git's repository suffixes and `file://` paths containing URL delimiter characters. After backup, reject publication evidence from remotes advertising that exact fresh backup ref and object, including on the automatic path without another fetch. Servers hiding the ref can conceal opaque self aliases. Clean previews no longer claim work will be archived.

## 0.53.23 - 2026-12-14

- Add explicit journal realignment for snapshots published elsewhere whose exact content is already present or superseded in remote journal history. Refuse unique snapshots, save uncommitted files as private binary patches and a backup ref, then align under the managed ref guard without pushing.

- Reconcile journal snapshots with an advanced remote before snapshotting or publishing. Replay unpublished snapshot diffs with the existing isolated recovery transaction, stop on conflicts without changing local state, and publish with a normal fast-forward push.

## 0.53.22 - 2026-12-13

- Read the Git worktree list once per governed-lane diagnosis and share that snapshot across policy, root and branch lookups. Cleanup and release continue to refresh live worktree registrations under their existing locks.

## 0.53.21 - 2026-12-12

- Evaluate the latest effective GitHub review per reviewer when planning a pull request merge. A later approval or dismissal clears a change request only when both reviews have the same stable GitHub user ID. Comments and pending reviews leave the request in effect. Missing or unrecognized review states block the plan.

## 0.53.20 - 2026-12-08

- Accept ordinary POSIX ACLs in recovery file and parent proofs, detect ACL drift, and preserve access ACLs when replacing manifests, lane files, and Git indexes. Continue refusing all other extended attributes.

## 0.53.19 - 2026-12-04

- Accept a CI receipt with a descriptive reference when its declared job matches an exact successful forge run, job, check name, and candidate head. Keep recorded receipts immutable.

## 0.53.18 - 2026-12-03

- Keep unrelated local-only stack proposals out of coordinated draft creation, promotion, and single-stack push. Preserve their local declarations and source refs.

## 0.53.17 - 2026-12-02

- Allow explicit retirement of a clean legacy replay desk with exact private branch custody. Verify empty submodules and preserve the original worktree administration before removal.

## 0.53.16 - 2026-12-02

- Allow explicit retirement of a clean registered replay desk after a storage device identity change, with exact private branch custody and an unchanged Git registration.

## 0.53.15 - 2026-12-02

- Release an explicitly selected completed detached integration desk held at its exact tip on the canonical private GitHub repository. Preserve its receipt and worktree Git records locally before removal.

## 0.53.14 - 2026-12-02

- Isolate worktree test fixtures from machine-wide Git filter settings. Continue testing explicit filter refusals in the fixture itself.

## 0.53.13 - 2026-12-02

- Preserve local files beneath uninitialized submodules when releasing a worktree using an existing private branch. Refuse submodule paths with local contents, symlinks, or mount boundaries.

## 0.53.12 - 2026-12-02

- Release a clean governed worktree using an existing branch at the exact lane tip on the canonical private GitHub remote. Verify custody and local worktree state before removal and during retries.

## 0.53.11 - 2026-12-02

- Authorize GitHub merge exceptions only when the authenticated destination branch grants them and the local profile selects them. Default to no exceptions and stop a PR from using an exception to change the shared policy. Refuse administrative merges because GitHub cannot atomically verify the destination base.

## 0.53.10 - 2026-12-01

- Let GitHub govern PR base alignment by default and retain explicit and strict alignment checks.
- Allow a clean governed lane to plan and apply a PR merge with unrelated primary index changes, while keeping control-state and strict-policy refusals.

## 0.53.8 - 2026-11-29

- Run independent GitHub merge preflight reads concurrently while preserving the existing evidence checks and deadline.

## 0.53.7 - 2026-11-28

- Confine advisory absent-projection delivery to the authorized primary target with genuinely absent integration refs. Bind its authority to the exact forge-observed published target, reject local authority elevation and surface blocked layout anomalies in top-level warnings.
- Retain a blocked merge preview when recovery-authority discovery is unavailable, preserving the original forge failure and treating policy as unknown rather than absent.

## 0.53.6 - 2026-11-28

- Add an explicitly opted-in attributed PR recovery gate with independent authority records, cross-lane actor review obligations, shared exact-lease state, and native uncertain-publication reconciliation. Keep warnings and unrelated work outside delivery penalties.

## 0.53.5 - 2026-11-28

- Add scenario acceptance provenance, live trusted-source verification and candidate-bound agent delta assessments. Recover shared decisions from exact forge review IDs, retain unverified provenance when human identity is not distinguishable, and require renewed acceptance for changed or uncertain behavior. Bind verification to the canonical repository and live candidate, consume scenarios from the verified live destination base policy in merge planning/apply, authenticate authority host/repository ID/ref/tree/blob through the fixed live forge adapter independently of local aliases or candidate metadata, and recheck revocation before merge. Preserve private configuration CAS and keep trust policy separate from candidate data.

## 0.53.4 - 2026-11-28

- Evaluate independent PR delivery against its real required CI when integration validation is advisory, without requiring or creating a local integration projection. Retain membership, source identity, dependency, authority and forge-check gates.

## 0.53.2 - 2026-11-27

- Confine stack Git and recipe-add worktree recovery to the selected target, including pending intents, terminal registry records and path repairs. Keep unrelated lanes and lock evidence for explicit maintenance.

## 0.53.1 - 2026-11-27

- Preserve the late phase and parent when capturing cherry-pick integration-only resolutions. Recover unambiguous legacy desk phase tags retain exact empty-tail ownership evidence for legacy receipts, and refuse unproven empty captures or saved captures with an incompatible parent.

## 0.53.0 - 2026-11-27

- Place a version 1 draft before an existing integration member. Preserve historical source and resolved projection identities in replay order.
- Recover a missing stack source with a create-only ref transaction. Bind plumbing and ephemeral stack rebuilds to the observed destination.
- Bind a reviewed recipe append to the source tip and selected manifest through tracked metadata persistence.

## 0.52.1 - 2026-11-26

- Honor automatic update mode off before startup refresh, fetch or cache writes. Reuse one settings snapshot per startup, preserve explicit self commands and concurrent configuration writers, and isolate startup decisions in their owning module.

## 0.52.0 - 2026-11-26

- Add cooperative native test-slot reservations and retained-unit recovery, deriving reproducible channel input provenance from immutable control blobs and existing replay contracts. Keep caller observations distinct, isolate job inputs and outputs, and qualify physical release separately from test success.

## 0.51.1 - 2026-11-26

- Materialize pinned channels whose prerequisite commits are already ancestors of the exact base, preserving raw pins, dependencies and evidence digests. Keep unrelated equivalent patches and real conflicts fail-closed; qualify dependent, returning-author and draft-selection scenarios.

## 0.51.0 - 2026-11-26

- Activate Standard and Strict execution preferences through the existing scope resolver and gates, with custom per-field overrides and provenance. Keep logical expiry off and writer admission advisory in every preset, while preserving real locks, dirty work and CAS. Scope optional all-check validation to the exact candidate and require exact-revision provenance for mandatory forge checks under operational preferences. Preserve disabled/minimal and legacy behavior without opt-in; installed smoke remains release evidence.

## 0.50.2 - 2026-11-26

- Qualify independent conflicting compositions, preserve the last valid channel tip after failed unions, and document the composition acceptance coverage map.

## 0.50.1 - 2026-11-26

- Scope version 2 compose validation to the selected source and real dependency closure. Preserve foreign snapshots and historical tips when unrelated remote refs are missing or divergent, report their observations separately, and retain atomic source/claim/state publication and crash recovery. Treat unrelated local product projections as unqualified instead of requiring a global replay, while keeping exact local control HEAD/manifest CAS and preserving unpublished product bytes and ancestry.

## 0.50.0 - 2026-11-26

- Activate private disabled/minimal execution preferences at global, repository and generation-bound lane scopes, with per-field provenance and clear semantics. Connect optional merge gates to exact-candidate test and independent-review evidence; override private legacy validation preferences while keeping published authority, real dependencies and forge requirements enforced. Track installed-package smoke separately as release completion, preserving CAS and receipt collision protection.

## 0.49.1 - 2026-11-26

- Publish a selected coordinated stack without dereferencing unchanged foreign recipe history. Preserve exact remote state/ref checks, structural validation and target validation; report incomplete integration classification explicitly. Keep dependency closure outside the deferral scope.

## 0.49.0 - 2026-11-26

- Add private worktree preference overrides bound to stable lane IDs and generations, with explicit stale rebinding and inherited values. Recheck the lane under the registry lock before profile CAS, resolve each lane independently during admission and cleanup, and preserve physical locks, ownership, refs and lane records. General preset selection remains unavailable.

## 0.48.1 - 2026-11-26

- Extract a shared preference-resolution contract with explicit preset, layered override, provenance and mandatory-floor semantics. Keep public worktree settings and legacy behavior unchanged; operational profile selection remains unavailable until its consumers are qualified.

## 0.48.0 - 2026-11-25

- Add independent user defaults and private repository overrides for worktree lease expiry and logical writer admission, with previewed CLI updates and per-field inheritance. Preserve legacy behavior when unset, existing lane records, and physical Git, registry, publication and cleanup protections.

## 0.47.34 - 2026-11-24

- Qualify independent publication with a tracked version 1 manifest: advance two existing feature refs while preserving another author's dirty worktree and interrupted cleanup. Keep the foreign-history refusal covered and document the materialized-source precondition and the separate limits of direct landing. Publication behavior is unchanged.

## 0.47.33 - 2026-11-23

- Allow a verified linear adopted stack to transition to an ordinary recipe during coordination compose.

## 0.47.32 - 2026-11-23

- Require explicit authorization for review bypasses in GitHub merge policies, and allow policies without bypasses.

## 0.47.31 - 2026-11-20

- Read complete GitHub merge observations for pull requests with many checks. Reject responses above the size limit without truncating the JSON.

## 0.47.30 - 2026-11-20

- Allow an explicit stack manifest update to preserve all governed worktrees, recording the reason without automatic cleanup.

## 0.47.29 - 2026-11-18

- Freeze adopted source refs in detached integration desks for legacy cherry-pick projections. Reject source drift during preparation and resume while preserving the declared source history.

## 0.47.28 - 2026-11-17

- Publish an adopted fast-forward candidate with the exact tree of a locked preserved lane through an explicit retention option. Recheck remote ancestry and lane evidence, pin the candidate push source, and record both refs without rewriting or cleaning up the lane.

## 0.47.27 - 2026-11-17

- Validate adopted stack history against its pinned interval and exact source tip during GitHub merge preflight, while retaining required integration validation.
- Preserve adopted source tips during integration replay, including merge commits, with fast-forward or ancestry-preserving merge in porcelain and plumbing modes.

## 0.47.26 - 2026-11-17

- Recover a dirty shared control manifest only when native ledger evidence proves the exact stack declaration. Preview and bind the withdrawal, retain every proven commit generation, record a compensating event, and finish a manifest-only control commit through an explicit resumable transaction. Unrelated edits still refuse.
- Make the concurrent index-reader fixture advance file timestamps on every operation, including under a fixed clock and reduced Git stat precision.

## 0.47.25 - 2026-11-17

- Add a previewed worktree retire-copy command for dirty lane files already present in one declared stack commit. Verify each changed layer, preserve recovery patches and untracked files before cleanup, and keep the lane HEAD and registration. Push and release point to the preview when dirty copies block them.

## 0.47.24 - 2026-11-17

- Let stack sync report a verified, consistent adoption as a read-only no-op with the next rebuild or push previews. Keep explicit adoption guidance for stale source history. Explain why absorb cannot edit pinned history and preserve its patch while naming an existing draft as the destination.

## 0.47.23 - 2026-11-16

- Evaluate the latest verified check run per workflow and check name for PR merges. Report superseded runs as informational while preserving blocks for current failures, pending checks, distinct workflows and ambiguous history. Apply the same selection to required checks.

## 0.47.22 - 2026-11-16

- Register persistent stack replay desks and provide a reviewed CLI release path. Preserve the desk tip, index and working changes in verified local recovery refs before removing its checkout, with explicit selection for legacy desks. Stack archive names the desk release or pending-release remedy.

## 0.47.21 - 2026-11-16

- Keep status without fetch, check with --no-fetch, and worktree list observational on control metadata. Skip implicit startup maintenance, authorization nonce creation or cleanup, and persistent patch-ID cache writes while preserving manifest selection checks and explicit fetch behavior.

## 0.47.20 - 2026-11-16

- Validate the complete proposed integration before capturing commits into a stack. Keep capture preflight observational and require explicit recovery for pending control operations, so projection refusals do not leave manifest commits or ledger events. Capture no longer stages or commits tracked control metadata automatically.

## 0.47.19 - 2026-11-16

- Preserve another owner's live lane during stack capture and automatic cleanup. Record the stack ownership without changing the protected lane's lease, checkout, index or refs, and report which owner is keeping it. Unproven foreign lease expiry also preserves the lane.

## 0.47.18 - 2026-11-16

- Name path-scoped stack absorb with a new commit for uncommitted primary changes, reserving capture-integration for existing unowned commits. Refuse default amend on an empty stack before changing its base, metadata or worktrees. An empty recipe whose branch has moved from the base also refuses a new-commit absorb, preserving its undeclared history.

## 0.47.17 - 2026-11-16

- Let stack sync update selected manifest metadata while unrelated primary product files are unstaged. Preserve product bytes, indexes, ignore files and unrelated refs; require explicit recovery for pending operations instead of starting promotion recovery or worktree cleanup.

## 0.47.16 - 2026-11-16

- Prepare personal tracking updates before writing and restore their manifest and private ledger when a handled write fails. Keep the selected profile, shared ignore files, Git index and refs unchanged.

## 0.47.15 - 2026-11-16

- Keep personal-manifest tracking updates within the selected manifest and its private ledger. Neither tracking value rewrites shared ignore files, changes hooks, stages files or removes the shared manifest README from the index. Preserve unrelated dirty primary files and report actions for the selected manifest.

## 0.47.14 - 2026-11-16

- Let lane and personal manifests without an authority declaration inherit the primary shared manifest's policy. Explicit declarations may restrict that policy but cannot grant additional capabilities. Report the effective policy and its source without copying inherited authority into the selected manifest.
- Bind GitHub merge plans to the authority policy and recheck it before merging, so a revoked grant cannot be used by an earlier preview.

## 0.47.13 - 2026-11-16

- Allow bounded metadata operations with unrelated unstaged primary changes: personal manifest authority, private PR merge policy set/clear, empty non-coordinated draft close, and non-coordinated stack archive. Preserve product bytes, staging, ignore files and unrelated refs; retain the existing conflict and staged-path guards.
- Remove incidental manifest staging from authority updates and ignore-file normalization from profile and ledger saves. Pending control recovery refuses on a dirty primary and names its explicit remedy instead of starting automatically.

## 0.47.12 - 2026-11-16

- Scope guard policy to the selected manifest's managed refs when it does not own the primary checkout. A different lane integration branch no longer degrades the shared primary guard, and lane diagnostics do not recommend retargeting that guard. Primary-owner mismatches and damaged hook bundles remain visible.

## 0.47.11 - 2026-11-16

- Resolve a paused rebase through its per-worktree branch record, so `int git -- rebase --continue` and `--abort` find the detached checkout. Missing unrelated checkout directories do not prevent recovery; missing matching records still count when refusing ambiguous matches.

- Close the ways around the primary guard through `int git`. It refuses `update-ref`, `symbolic-ref` writes, branch and config writes, Git aliases, guarded configuration overrides and options that redirect Git to another repository, before creating an optional checkout. Attached `-c` and `-C` arguments are checked too. `fetch --update-head-ok`, its long abbreviations and short option bundles containing `-u` are refused even with guard hooks disabled. Only commit, reset, merge, rebase, cherry-pick, revert and am receive integration-ref authorization; all other commands run without a generated or inherited token. Branch listing and explicit config reads remain supported. A command that leaves the integration worktree on another branch exits non-zero and names the branch to switch back to.
- Classify Git passthroughs by their real command: global options before it, such as `-c name=value`, are no longer mistaken for the command name. `worktree list`, `stash list` and `stash show`, `reflog show` (each only with the subcommand first), `symbolic-ref` reads, `merge-base`, `ls-tree`, `diff-tree`, `range-diff` and a few more read-only commands now count as reads, so `int git -- worktree list --porcelain` no longer stops on a dirty primary.

## 0.47.10 - 2026-11-16

- Allow stack publication from clean, registered active lanes at the exact declared source tip without changing their owner, capture state, files or retention locks. Explicit retention also accepts active lanes; pending cleanup and changed source state still stop publication.
- Add digest-bound `stack set --base BASE --adopt-tip TIP` to adopt an existing merge tip and its explicitly listed history without rewriting commits. The base must be its unique direct projection parent. Prepared ref/manifest updates are recoverable through the same CLI operation; stale recovery states are preserved and refused. Channel pins and direct landing explicitly refuse adopted histories until those operations support them.
- Let `worktree open --into STACK --base BASE` materialize a missing empty stack branch at its exact base, using compare-and-swap and preserving concurrent work.
- Make `check` and `ck` validate journal repositories without changing their mode or evaluating an integration projection. Strict checks also report uncommitted journal changes.
- Align the skill and guides with supported `--reason` flags and require refusal reporting instead of raw-push, internal-helper or manual-state fallbacks.

## 0.47.7 - 2026-11-16

- Stop the first coordinated publication from overwriting an existing remote branch. Before any coordination state exists, `int push` (and `publish`) used the tip it had just observed as the lease, so a `main-integration` another clone had pushed was silently replaced. Now each pushed branch may only move forward from the observed remote tip; if that tip is not an ancestor of the local one, or has not been fetched, the push stops before anything is written and names the tip. `int push --adopt-remote <full commit id>` replaces the remote integration branch only when it is at exactly that tip, and is refused once coordination state is published or on a legacy manifest.

## 0.47.6 - 2026-11-16

- Stop legacy (uncoordinated) forced stack pushes from discarding work another session pushed. `stack push --force-with-lease` (or `--force`), and the stack pushes of `publish` and `reconcile --push`, now read the live remote tip first. If that tip holds a commit the stack does not own (not declared, not reachable from the local stack branch, its base or any tip a `stack rebuild` in this clone produced for the stack, and with no matching patch ID), the push stops and names the commits. Otherwise the lease is pinned to that exact tip (`--force-with-lease=refs/heads/<branch>:<tip>`) instead of trusting the remote-tracking ref, which a fetch may already have moved onto someone else's commits. A lease the caller pins to an exact tip (`-- --force-with-lease=refs/heads/<branch>:<tip>`) is kept as written and replaces that tip, which is how to drop commits once you know they may go; `--force` and `--no-force-with-lease` never turn the push into an unleased one. Dry runs print the command unchanged. Integration pushes (`int push`, `reconcile --push` on the integration branch) keep the plain lease for now.

## 0.47.5 - 2026-11-16

- Speed up whole-repository commands by remembering, for the length of one command, the Git answers that cannot change while it runs: which full commit ids exist, ancestry between two fixed commits, a commit's parents and changed files, and the Git common directory. `validate`, `status` and `check` also learn all declared commits with one `git cat-file --batch-check` instead of one `rev-parse` each. Refs are never remembered. On a 20-stack fixture `int rebuild` drops from 971 to 438 Git processes (3.6 s to 1.7 s) and `int rebuild --dry-run` from 792 to 339; on a busy production repository the patch-ID cache alone had issued 1,771 `rev-parse --git-common-dir` calls per `status`.

## 0.47.4 - 2026-11-16

- Add `worktree list` (alias `ls`), a read-only view of every governed lane with its state, health code, target stack, branch, path and remedy. `--problems` keeps only lanes that need attention, and `--json` also returns a count per health code.
- When more than three lanes need attention, the warnings printed before a command runs become one line with the count per health code and a pointer to `worktree list --problems`, instead of one line per lane. `sync`, `publish`, `stack land` and unscoped `reconcile`/`resume` likewise print one line for the lanes that need recovery but do not block them. When lanes do block a command, its error now names each lane with its health code and remedy. `worktree open` still lists every lane warning in its own output.

## 0.47.3 - 2026-11-15

- Let the GitHub PR merge policy allow release branches by pattern. An entry in `base_branches` (`--base`) can now be `PREFIX/*`, such as `save/*` or `release/*`, which allows any branch under that prefix as a delivery base. Exact names keep matching exactly; bare `*`, other glob characters and patterns with `*` anywhere but the final segment are rejected.

## 0.47.2 - 2026-11-15

- Let the clone-local GitHub PR merge policy declare integration validation advisory (`repo pr-merge-policy set --integration advisory`, key `integration`). With it, `stack merge-pr` records the stack's commits that are missing from the integration branch as one `integration_not_validated` warning instead of blocking, so an integration that other stacks keep from being rebuilt no longer stops an unrelated PR. The PR is then validated by its own checks, pinned head and live base only. The default stays `required`, which blocks as before and now says how to proceed; membership rules (`integration_membership: required`, a missing integration branch) still block in both modes.

## 0.47.1 - 2026-11-15

- Stop `sync`, `publish`, `stack land` and unscoped `reconcile`/`resume` from refusing because of lanes they do not work on. A governed lane that needs recovery (dirty, locked, outside the root, unregistered and so on) now blocks them when its target stack is still declared in the manifest, or when its folder is checked out on a branch other than its own lane branch, because gc may remove the worktree of a closed stack together with its ignored files. Any other lane, with no target or a closed or undeclared stack, is reported as a warning and left to `worktree release` or `gc --apply`. A captured lane whose cleanup fails, or that someone holds with their own `git worktree lock`, still stops these commands whatever its target. On one busy repository this cut the blocking lanes from 46 to 11.

## 0.47.0 - 2026-11-15

- Split `scripts/syncwheel.py` into domain modules: manifest schema and storage, CLI grammar, coordination state, publication and its intents, journal workflows, replay, projection, provenance, integration history, stacks, governed worktrees, revision backend, ledger, Git index decoding and shared errors. `syncwheel.py` stays the CLI and composition root, so the commands, the `main` import, the revision-provider entry points and the existing patch points keep working. Domains never import the facade; they get explicit ports, and `pyproject.toml` lists every module.
- Vendored installations now need the complete `scripts/syncwheel*.py` sibling set and `VERSION`, since a single copied `syncwheel.py` is no longer self-contained. The invocation is still `python3 path/to/bundle/syncwheel.py` and updates are still manual.

## 0.46.33 - 2026-11-15

- Stop a lane held by someone else's Git worktree lock from blocking every mutation in the repository. Mutating commands first finish lane cleanups already in progress; when a pending lane carried a manual `git worktree lock` with another reason, the cleanup lock failed with `lane_in_use` and every unrelated `stack set`, `stack sync`, `worktree lock` or `stack git --auto-worktree` stopped with "cleanup failed closed". Such a lane is intact, since its cleanup stops before touching anything (the same happens when the lane branch is checked out elsewhere), so these commands now print a warning and leave it to `worktree release` or `gc --apply`. `stack add` for that lane's own stack, and `sync`, `publish`, `stack land` and unscoped `reconcile`/`resume`, still refuse.

## 0.46.32 - 2026-11-15

- Make the `journal recover` refusal for published snapshots say why. It used to name only the first published snapshot, even when the snapshot that blocks recovery is a later one published on another ref, such as a sync branch that also carries the squash-merged one. The message now names the last published snapshot and its ref too, and says their change is not on the journal tip.

## 0.46.31 - 2026-11-15

- Fix `syncwheel status` on a journal repository, which crashed with `KeyError: 'exists'` while building a plan. A journal repository has no stacks or integration branch to plan, so status now reports its validation and an empty plan.
- Let `journal recover` drop a local snapshot that is published on another ref but whose change is already on the journal tip, for example a pull request merged with squash. Such a commit used to make recover refuse with `already-published` forever. The check compares, path by path, what the published snapshots leave with what the tip holds, over the whole published prefix, so a squash of several commits is recognised and no merge driver can make missing work look absorbed. No path is passed to git as an argument, and no diff or submodule ignore setting can hide a gitlink bump from the check. A published snapshot whose change is not fully on the tip is still refused. The dropped commits are listed under `absorbed` in the output and in the recovery receipt.

## 0.46.30 - 2026-11-15

- Keep the patch-ID cache warm across sessions. Its key used to hash the whole Git config and every `GIT_*` variable, so a different `user.email`, credential helper, remote, tracking branch or `GIT_TRACE2_EVENT` started an empty cache and the next `status` or `check` recomputed the patch ID of every commit. Sections and variables that cannot change `git log -p | git patch-id --stable` output are now left out of the key; all others, such as `diff.*` or `core.*`, still invalidate it. Patch IDs are now computed with `--no-textconv --no-ext-diff`, from Git's own diff, so a textconv filter or external diff driver, which may read any setting, can no longer shape them. The cache namespace moves to `v3`, so each clone recomputes once and rows from earlier seeds are never read.

## 0.46.29 - 2026-11-15

- Push a governed lane's tip to `refs/syncwheel/archive/lanes/<lane>-<time>` on the publication remote before its folder and branch are removed, so the work survives the loss of the local clone. The local recovery ref is kept as before, and the ledger event names both refs. The push goes to the publication remote, or to the canonical remote when the publication one is not configured. If the push fails, or neither remote is configured, the lane is kept with `archive_push_failed`; other mutating commands never stop on it, and the same `worktree release` or `gc --apply --lane` retries it. Only a repository with no remote at all keeps just the local recovery ref. Note that this publishes lane commits at removal time, including on `stack add` capture and `gc --apply`, before any `stack push`: on a public repository anyone who can fetch can read the archive refs. Uncommitted files are still never saved: a dirty lane is still refused.

## 0.46.28 - 2026-11-15

- Stop removing governed lanes because their lease expired. A mutating command such as `stack set`, `stack sync`, `sync`, `publish`, `worktree lock` or `stack git --auto-worktree` used to remove every clean lane in the repository whose two-hour lease had passed, whoever owned it, even when the command itself was then refused. The preflight now only records moved lane paths and finishes cleanups that a capture or release already started. Expired lanes stay, are reported, and are removed only by `worktree release <lane>` or `gc --apply`.
- Add `gc --lane <lane>` (repeatable) to limit a governed lane cleanup to the named lanes. Other local artifacts are then reported but not removed, and a named lane that is not a cleanup candidate is refused with its status.

## 0.46.27 - 2026-11-12

- Refuse `stack push` and `int push` from a secondary worktree when coordination is active and its control manifest differs from the primary checkout's. Such a push used to write its older manifest onto the integration branch before the publication guards refused it. The refusal now comes before any write; run either push from the primary checkout.

## 0.46.26 - 2026-11-12

- Refuse to publish a new managed branch (stack, channel or promotion target) onto a remote branch that already exists but is not managed by the published coordination state. The publication lease used to be the observed tip, so such a branch was silently replaced. An absent branch is still leased as absent.

## 0.46.25 - 2026-11-08

- Make `int rebuild --replay-mode desk` usable for a `cherry-pick` integration whose branch is already checked out, by preparing the same detached resolution desk that `merge-stacks` uses instead of refusing the only path the conflict remedy offers. A secondary checkout of the branch stays the desk.

## 0.46.24 - 2026-11-08

- Let `coordination compose` publish new commits on an already published stack while other local stacks stay unpublished. Only fast-forward commit changes to the named stack are accepted; rewrites, renamed branches, and changes to any other published stack are still refused.

## 0.46.23 - 2026-11-08

- Rebuild a journal repository's prepared commit when an unrelated writer advances HEAD before it is published, in finalize and in recover, instead of refusing forever and leaving the operation's paths dirty. A path-scoped lease is still required. Overlapping commits, an exact lease, or worktree bytes changed since preparation stay refused.

## 0.46.22 - 2026-11-08

- Let `coordination compose --stack <id>` publish only that stack when other local stacks are still unpublished. They stay in the local manifest and out of the published snapshot, and the guard that refuses `stack push` now names this command as the way through.

## 0.46.21 - 2026-11-08

- Let `int git` land every ref move of a multi-commit operation such as a cherry-pick range, instead of refusing the second commit and leaving the primary paused.
- Allow `int git -- <operation> --continue|--abort|--skip|--quit` on a primary paused by that operation, and name those commands in the refusal. Any other mutation stays refused while the operation is paused.

## 0.46.20 - 2026-11-04

- Keep targeted stack publication limited to its selected branch, claims and coordination state. Control-manifest persistence no longer implicitly publishes integration product changes; bootstrap requires an explicit integration publication. Preserve exact landed-operation recovery and narrow unlanded legacy intents before retrying.

## 0.46.19 - 2026-11-04

- Preserve tracked control manifests through normalized ephemeral integration replay. Add plan-first native recovery of verified interrupted local control persistence, retaining product trees and concurrent-edit guards.
- Bind remote coordination reads to the observed immutable commit instead of clone-global `FETCH_HEAD`, preserving state identity during concurrent fetches.

## 0.46.18 - 2026-11-03

- Scope `stack resolve-integration` preflight to its selected stack, preserving unrelated retained captured worktrees while continuing to block recovery-required lanes belonging to the selected stack.

## 0.46.17 - 2026-11-03

- Scope `stack add` recovery to its selected stack, preserving unrelated retained captured worktrees and their locks while capturing applicable source lanes. Keep selected-stack cleanup guards and scope pending promotion recovery to the same stack.

## 0.46.16 - 2026-11-03

- Allow `stack set --target-branch` to update delivery metadata after a dependency lands, preserving source commits, bases, refs and integration mappings. Reject invalid targets and conflicts with `--published`, and record previous and new targets in the normal ledger.

## 0.46.15 - 2026-11-03

- Observe complete empty GitHub rule connections through matching GraphQL evidence when REST reports the precise private-plan limitation, preserving REST evidence and existing merge gates.

## 0.46.14 - 2026-11-02

- Add plan-first journal recovery for unpublished diverged snapshots, with isolated replay, guarded local ref updates, conflict preservation, and rollback receipts. Recovery never publishes.

## 0.46.13 - 2026-11-01

- Add explicit guarded recapture and stack publication with retained captured worktrees. Require locked, clean, fully owned copies and exact contiguous history, revalidate before capture/publication, and preserve all files and cleanup metadata without weakening the default recovery guard.

## 0.46.12 - 2026-10-27

- Preserve frozen observation qualification when applying or recovering three-parent reconciliation, so valid absorbed historical source proofs remain available without changing remote or CAS lease checks.

## 0.46.11 - 2026-10-27

- Preserve exact published ancestry as a third reconciliation parent when independently delivered product history meets validated control-only local divergence. Bind the frozen published state through portable proofs, crash recovery and receipts; retain existing product, history and lease guards.

## 0.46.10 - 2026-10-26

- Direct captured-lane recovery to the existing named `worktree release` operation with the selected manifest, rather than global GC. Retry persisted current-directory/in-use blockers through the live cleanup guards; preserve recovery refs and unrelated lanes.

## 0.46.9 - 2026-10-25

- Warn by default when governed worktree capacity is reached, including manifests that specify only a limit. Continue opening independent lanes without changing existing lanes, and preserve an explicit `enforcement: "error"` hard cap.

## 0.46.8 - 2026-10-20

- Evaluate managed guard readiness against the journal branch in journal repositories, using the same branch selection as hook installation. Continue rejecting mismatched guards and degraded hook bundles.

## 0.46.7 - 2026-10-20

- Reconcile a changed desired publication tuple through the existing authenticated landing resolver instead of adopting an incompatible pending retry. Only proven unlanded operations are abandoned; landed evidence, zero-action recovery, ref claims and state leases remain enforced.

## 0.46.6 - 2026-10-19

- Bind an explicitly reviewed, exact-path draft resolution to an unresolved prepared revision-provider operation. Digest-bound plans preserve all pending leases; ordinary same-operation recovery retains hooks and atomic publication checks. Resolution itself never publishes or finalizes.

## 0.46.5 - 2026-10-19

- Reuse authenticated published derived provenance after a newer record supersedes it during revision-provider history validation. Skip reconciliation replay only when every requested commit is already proved; retain current coordination checks and the existing fallback for unexplained history.

## 0.46.4 - 2026-10-19

- Reconcile local control-only integration divergence after external canonical delivery, preserving both histories and the selected replay without implicit publication. Verify every local-exclusive transition, reject malformed controls and unexplained product history, and retain existing state, replay, intent and CAS leases.

## 0.46.3 - 2026-10-19

- Permit state-only coordination repair when unrelated managed refs were recorded and remain unpublished. Keep absent refs in reviewed guards, reject unpublished repair targets and unrelated drift, and preserve existing ownership, exact-tip and stale-plan checks.

## 0.46.2 - 2026-10-19

- Keep anonymous source-history summaries compatible with retirement-proof lookup without granting ownership to unnamed stacks.

- Preserve exact historical auto-merges of two-parent managed source tips authenticated by an absorbed close, verifying the complete merge tree and refusing abandonment-only or altered-product history.

- Recover exact empty integration-only cherry-picks through managed desk capture, preserving source refs, sibling steps, and native ancestry proofs. Reject changed operation IDs, source inputs or desk content, and recover interrupted retirement receipts without treating unknown replay failures as empty steps.

## 0.46.1 - 2026-10-19

- Add plan-first stack archival with immutable source and integration archive refs, reachability proofs, reasoned resumption receipts, and exact-lease coordination close recovery. Preserve source branches and exclude archived tombstones from automatic cleanup.

## 0.46.0 - 2026-10-19

- Record governed operations directly in journal repositories with exact-path commits, commit hooks, recoverable phase receipts, and local HEAD leases. Optional path-scoped leases accept only disjoint descendant commits under the starting provider policy.
- Add committed-only journal publication and scheduling, plus repeatable exact-path snapshots that preserve unrelated staged and unstaged work.
- Add plan-first delivery-to-journal migration with converged branch checks, archived manifests and stack refs, and reasoned guard retargeting.

## 0.45.8 - 2026-10-19

- Prepare explicit merge-stack integration conflict desks in detached worktrees before automatic ancestry reconciliation, preserving the primary checkout and published refs.
- Capture staged desk resolutions with `stack resolve-integration --worktree`, bind them to the reviewed source revision, and consume them in ordinary rebuilds and shared coordination state. Reject stale inputs, unresolved indexes, unstaged changes, and occupied desk paths.
- Preserve legacy unbound merge-stack metadata and pending replay steps; publish bound resolutions with a newer coordination schema, use the resolver identity, and preview the detached desk in dry-run.

## 0.45.7 - 2026-10-18

- Publish pending draft changes before coordinated promotion so commits added after draft creation can be promoted without weakening branch ownership checks.
- Resolve `stack add` against the primary control manifest from governed authoring lanes, while interpreting revision specs such as `HEAD` in the lane.

## 0.45.6 - 2026-10-14

- Stop the automatic cleanup after `sync` and `publish` from deleting `backup/*` refs. It applied the explicit `gc` backup retention to every backup in the clone, so a `publish --stack <id> --skip-integration` deleted backups that belonged to other stacks and lanes. Only an explicit `syncwheel gc --apply` now prunes backups, with the same keep-two, 30-day policy.
- Limit that automatic cleanup to the selected stacks. With `--stack`, it reaps only tombstoned artifacts of those stacks; without it, the existing full-scope tombstone cleanup is unchanged.

## 0.45.5 - 2026-10-10

- Preserve ownership of a stack's previous source generation when the same published stack and ref were rebuilt from a newer base before an absorbed close. Require an authenticated state chain, exact successor delivery, and a conflict-free merge proving the old source adds no unique product to the current delivery tree.

## 0.45.4 - 2026-10-10

- Add a reviewed, replay-backed way to retire stale derived graph-lock provenance after an authenticated integration reconciliation replaces the recorded bytes. Require exact reconciliation, path, state, and ref evidence; leave integration publication to the existing coordinated push.

## 0.45.3 - 2026-10-09

- Compact `journal publish` plan and apply output by replacing the `excluded` path list with `excluded_count` and nested `pull.kept_local` with `pull.kept_local_count`. `journal status --json`, `journal snapshot`, and `journal pull` retain their full diagnostic lists.

## 0.45.2 - 2026-10-09

- Preserve every selected source commit during integration ancestry reconciliation. Recognize old-parent-only commits carried by a verified two-parent replay, including a 46-commit, ten-stack regression, without assigning ownership to unrelated history. An unselected stack cannot justify dropping its unique product bytes.
- Recognize exact, already delivered superseded stack history and exact auto-merges of declared source commits. Keep unrelated or unproved commits blocked.
- Let Agentwheel repair stale derived graph-lock provenance one declared path at a time. A provider operation succeeds only when the stale set shrinks within its requested paths; other validation errors still block.

## 0.45.1 - 2026-09-29

- Let `git pack-refs`, and so `git gc --auto` after an ordinary commit in any worktree, through the primary integration ref guard. Packing moves a loose ref into `packed-refs` as `0 -> current`, then prunes the loose copy as `current -> 0`; the guard read both as a move of the integration branch and failed maintenance with `refusing unauthorized primary integration ref move(s)`. A transaction line now passes when the ref still resolves to the same commit afterwards: a new value equal to the current one, or a prune whose old value is the current one and is already in `packed-refs`. Every real move or delete of the integration ref is still refused, including a delete of a packed ref, which always carries a `0 -> 0` line for the packed store. A degraded guard lets packing through for every branch the same way. The check runs before the ref-move authorization, so a Syncwheel command's own `gc --auto` no longer spends its single-use authorization on a no-op.

## 0.45.0 - 2026-09-24

- Make the governed worktree capacity configurable per repository with an optional manifest block, `"governed_worktree_capacity": {"limit": 4, "enforcement": "error"}`. `limit` is a positive integer and defaults to 4. `enforcement` is `error` by default, which keeps the current refusal; `warn` opens the lane anyway and reports the capacity message, with its `stack add` queue commands, among the lane warnings. Lanes with an expired lease still count toward the limit, because a lease is set once at `worktree open` and never renewed. An invalid block is rejected when the manifest loads.

## 0.44.0 - 2026-09-22

- Stop committing `.syncwheel/manifest.json` for local-only manifests without active-active coordination; drop an unpushed legacy control commit while keeping the file. Such a repository now gets no control commit after an integration rebuild, and an integration tree without the manifest is the convergent state, so reconcile stops planning a rebuild or a push to reach control-manifest parity. A control commit left by an earlier release is dropped the next time the branch is rebuilt. Before the rebuild resets the branch, Syncwheel records the bytes of every manifest source the reset can reach and untracks the file in the checkout that holds the integration branch; afterwards it puts back only the sources the reset removed, so the file survives byte for byte for a default, `--manifest` or `--personal` path, and no deletion is staged in a checkout on another branch. The previous tip stays reachable through the automatic backup ref, and a control commit that was already pushed still needs a reviewed force-push.
- Never push a local-only manifest past the integration branch. Every Syncwheel push, whichever command builds it (`int push`, `publish`, `reconcile --push`, `stack push`, `stack land`, channel and journal publication, coordination repair), passes one check before anything is sent: for a local-only manifest, a commit whose tree carries `.syncwheel/manifest.json` may only update the integration branch, and not when that branch is `defaults.base_branch` on the canonical remote, or a Syncwheel coordination state or claim ref. Stack, pull-request, channel and landing branches are refused. The canonical remote is recognized by its normalized push URL, so a second remote name for the same URL is the same remote. A manifest the integration base already carries unchanged is a product file and passes. Git-tracked and journal repositories are unaffected, and `int push --dry-run` runs the same check.
- Warn, in `validate`, when a local-only manifest publishes its active-active coordination state on the canonical remote, naming the remote and the state branch.
- Control commits use `Syncwheel Control <control@syncwheel.invalid>`; published control tips change SHA once. Upgrade all clones together. The commit keeps the replay parent's commit time in `+0000`, pins `i18n.commitEncoding=UTF-8` and clears `GIT_CONFIG_PARAMETERS`, so neither a clone configured with another commit encoding nor an ambient one computes a different SHA. The formula is recorded as `control_identity` in the persistence intent; an intent written by an older version still recovers, and a control tip published by an older clone is still recognized.

## 0.43.35 - 2026-09-22

- Scope a coordinated `stack close` to the closed stack. The close publishes the published coordination state minus that stack, so an unpublished local change to another stack no longer blocks it and is not published by it, and a stack another clone published stays published even when the local manifest lacks it. The local manifest is still saved without the closed stack.
- Make an interrupted published close retryable. Before any delivery or ancestry proof, the retry looks for the close's token in the state history and in the closed ref's claim history; intents written before 0.43.35 are checked in the claim history. A close that already landed completes locally without publishing again, whatever changed locally or on the delivery branch since, and refuses only a different `--reason`, naming the original one. When this clone declared the same stack id again after that close, or its published entry matches the local one, the old intent is recorded as recovered and the command closes the stack as a new operation. A close that never landed is abandoned and the retry writes a new intent against the current state, unless the stack's published entry changed since the interrupted attempt: then it stops with `close_superseded` and the next run starts fresh. A published close that cannot read the coordination state now shows the underlying error, and only an unreachable remote gets the restore-access retry line.
- Name the stack and commit when an integration projection replay fails. When the same whole-stack check that `stack close --reason absorbed` uses proves the stack is in the base, the error says so and names `syncwheel stack close <id> --reason absorbed`; that check now also works without a local stack branch. Every other failure names the stack, the commit, and either the conflicting paths, the other stack that already changed them, or the first line of Git's own error, plus the desk rebuild command.
- Name the pending stacks and their owners in revision-provider refusals. `integration declared stack(s) are missing from integration` and `active-active handoff manifest is not aligned with fresh coordination state` now list each pending stack with its state and owner (last local actor, last published state), say that the owner must publish or reset it, and point to `syncwheel handoff`. The handoff refusal also names `syncwheel stack set <id> --published` for a commit-only change whose published commits are present locally. `syncwheel int rebuild` and `syncwheel int push` are named only when the local and published snapshots are equal and just the control-manifest digest differs. Long lists end with `and N more stack(s)`, and the whole refusal stays inside the protocol's error-length limit.
- Name the owner when a coordinated publication is blocked by another stack's unpublished local change. The refusal suggests `syncwheel stack set <id> --published` only for a commit-only change whose published commits are present locally; otherwise it says the owner must publish or reset it and points to `syncwheel handoff`.
- Add `syncwheel stack set <id> --published` to drop an unpublished local commit change to a published stack. It resets the stack's commits to the published entry, records the previous commits and the actor in the ledger, and prints the `stack set` command, with its `--repo`, `--manifest`, or `--personal` option, that restores them. It refuses for an unpublished stack and for a difference in anything other than commits. When published commits are missing locally it fetches the coordination remote once; if they are still missing, it refuses and names the owner.
- List the local proposal against the published state in `handoff` text and in `handoff --json` under `coordination.local_proposal`.
- Record the acting agent as `actor` on stack create, add, set, capture, promote, close-intent, and push ledger events. Set `SYNCWHEEL_LANE_OWNER` to name the agent; otherwise the actor is the local user, host, and parent process id.

## 0.43.34 - 2026-09-22

- Let revision-provider `recover` accept a benign Git stat refresh of a prepared journal the way `finalize` does. When the index still stages the same content, the match is recorded in `indexLeaseSemanticMatches` as `recovery preflight` and the one-time lease renewal stays unused. Only a real index change, or any byte change in a journal written before 0.43.31, spends that renewal, which now waits up to two seconds for a foreign `index.lock` before failing closed. This corrects the 0.43.31 note saying that recovering a prepared journal still fails at once on a foreign lock.
- Let `recover` resume an interrupted index alignment after a tracked file's stat data changed. A rebuilt replacement index that differs from the journaled one only in stat data reuses the journaled backing file while it exists, or replaces the alignment record once the backing is gone. Both cases are recorded as `product alignment replay` or `control alignment replay`. Journals written before 0.43.31 stay byte-exact, a changed backing file or any staged content, mode, flag, stage, or path change still fails closed, and the real index is never refreshed or written to make a check pass.

## 0.43.33 - 2026-09-21

- Stop minting a ref-move authorization for Git children that can never move a ref (`rev-parse`, `cat-file`, `ls-files`, `log`, `config --get` and similar read-only commands). Each authorization cost a synced file write plus a `rev-parse --git-common-dir`, so an `int rebuild` on a small repository spent most of its time on them: 5.6 s before, 1.9 s after. Every command that can commit or move a ref still gets its authorization exactly as before.

## 0.43.32 - 2026-09-21

- Run coordination test CLI subprocesses through the module loader to reuse cached Python bytecode and shorten the test cycle. Runtime CLI behavior is unchanged.

## 0.43.31 - 2026-09-21

- Keep revision-provider index leases valid across benign Git stat refreshes. A lease still holds when the index bytes change but a parsed semantic digest of every entry's path, mode, object id, stage, and flags, plus resolve-undo and other non-cache extensions, is unchanged. Each such acceptance is journaled with both byte hashes. Split, sparse, unknown, and corrupt indexes stay byte-exact. Leases journaled before this release stay byte-exact until their operation ends; snapshots compared within one provider call are compared semantically.
- Stop revision-provider index checks from contending with a concurrent `git status`. Index trees are computed from a private copy of the observed index instead of the real index, and a foreign `index.lock` at the start of `finalize` or `recover` or at the alignment lock step is waited out for up to two seconds, with the lease rechecked, before failing closed. Recovering a prepared journal whose index bytes changed still fails at once on a foreign lock.
- A journal prepared by this release cannot be recovered by 0.43.30 or older: those versions reject the new lease keys and fail closed.

## 0.43.30 - 2026-09-21

- Add `journal pull` so several clones can write to one journal. It fetches
  the journal branch, stops on divergence, keeps local edits the remote did
  not touch, accepts edits identical to the remote tip, and fast-forwards under
  a Syncwheel ref-move authorization instead of bypassing the
  `reference-transaction` guard.
- Add `journal pull --park-conflicts`: conflicting local versions are saved
  under the git dir and three-way merged back after the fast-forward. Overlapping
  edits stay parked with their base, local, and remote versions for an agent to
  resolve.
- `journal publish --apply` now pulls before publishing and returns an
  unpublished snapshot to the working tree when its push loses the lease.
- Write the journal branch, not the normalized default integration branch, to
  the primary guard when installing hooks in a journal repository.

## 0.43.29 - 2026-09-21

- Recognize an exact historical commit from a coordinated abandoned stack only when every path it changed has the same mode and blob in the local integration, published integration, and current delivery base. Keep unknown history and undelivered paths blocked in rebuild and revision-provider checks.
- Inspect revision-provider dirty paths through a verified temporary index copy so Git stat refreshes cannot change the leased real index. Preserve staged, unstaged, mode, untracked, and split-index observations.

## 0.43.28 - 2026-09-21

- Recover a failed published-stack close with a new reason or changed manifest only after proving its old token did not reach coordination. Check merged delivery against the freshly fetched target tip.
- Allow a governed worktree to start at an explicit stack tip with `worktree open --into <stack> --base <ref>`, requiring the exact declared projection.
- Keep revision-provider read-only Git checks from refreshing the real index. Recover one prepared, pre-effect index-byte change only after a full fresh preflight proves every other lease unchanged.

## 0.43.26 - 2026-09-20

- Recognize initialization commits containing the manifest and the strictly validated managed ignore block during cross-clone resume.
- Exercise real CLI publication and second-clone recovery in CI, recording command durations and enforcing timeouts.

## 0.43.25 - 2026-09-20

- Ignore unavailable integration objects from non-current coordination states
  consistently while reconstructing closed-stack history. Current state and
  shallow-clone verification remain strict, and an unavailable proof never
  grants ownership to historical commits.
- Preserve absorbed-stack evidence when its exact managed tip is a two-parent
  reconciliation merge rooted at the declared stack commit, allowing a
  patch-equivalent parent already present on integration to be classified.

## 0.43.24 - 2026-09-20

- Add an explicit clone-local `checks: "none"` GitHub PR merge policy for
  repositories without CI. The default remains `all`; opting out produces a
  visible plan warning and never bypasses checks required by GitHub rules.

## 0.43.23 - 2026-09-20

- Let `stack promote` adopt an equivalent promotion already completed by
  another coordinated clone. Adoption requires the exact published stack,
  managed ref tip, and promotion tombstone, terminalizes a superseded local
  intent, updates only the local branch layout and manifest, and leaves the
  remote coordination state unchanged.

## 0.43.22 - 2026-09-20

- Let stack creation and integration align, rebuild, and push operations
  proceed while unrelated governed lanes are dirty or expired. Their
  diagnostics remain visible as warnings, and recovery stays an explicit
  `worktree release` or `gc` action.

## 0.43.21 - 2026-09-20

- Add the plan-first `missing-ref-create-cas` coordination repair backend. It
  recreates one absent, actively managed ref at its recorded tip and publishes
  its ownership claim plus append-only repair state in one atomic, create-only
  transaction. A durable operation intent makes an interrupted publish
  recoverable without repeating the ref update; inactive and tombstoned refs
  remain absent.
- Keep `stack close`, `stack promote`, `stack rebuild`, and `stack push`
  isolated from pending promotions belonging to unrelated stacks.
- Let stack-scoped `reconcile` and `resume` preserve unrelated dirty governed
  lanes instead of attempting global cleanup before the selected repair.
- Reuse valid coordinated `absorbed` tombstones when reconciling historical
  integration commits after the delivery branch has advanced on the same
  paths; exact or patch-equivalent closed commits are accepted while unrelated
  integration history and force-closed stacks remain blocked.
- Recognize the exact pre-local-ledger managed `.gitignore` block while
  validating historical control-only integration commits, so upgrading that
  block remains classifiable without accepting arbitrary managed patterns.
- Reconcile legacy delivery and stack merges only when their result differs
  from a delivery-backed or durably closed parent by valid control metadata.
  For older squash closes recorded as `merged`, require an exact reconstructed
  stack tree on the delivery first-parent chain, and carry a later verified
  `absorbed` close through its delivery-identical stack revisions, coordinated
  draft promotion, authoritative managed-tip history, and original delivery
  target. Content rewrites of the same stack generation cannot inherit that
  delivery proof.

## 0.43.20 - 2026-09-19

- Allow an explicit governed `worktree release` to preserve and remove its
  named lane while unrelated unstaged product files remain dirty in the
  primary checkout. Index conflicts, unrelated staged paths, and a dirty
  control manifest remain blocked.

## 0.43.19 - 2026-09-19

- Authorize revision-provider product and control commit validation through the
  managed primary-checkout guard. The provider still validates the exact
  prepared index and message before any managed ref moves.

## 0.43.18 - 2026-09-19

- Let integration reconciliation ignore only historical coordination publishers whose integration objects are unavailable in a complete repository. Current-state and shallow-clone verification remain strict.

## 0.43.17 - 2026-09-19

- Teach `stack close` help and failure output to use `--reason absorbed` for
  squash or rebase delivery. Verified content absorption closes normally
  without `--force`.
- Require agents to read the exact nested `--help` before first use of a
  mutating subcommand, and align the skill, agent guides, README, and website
  with the installed command contract.

## 0.43.16 - 2026-09-18

- Let `worktree open` create an independent lane while unrelated expired or
  dirty lanes await explicit recovery. Keep branch, path, capacity, and shared
  registry conflicts blocking; report unrelated lanes as warnings without
  reaping them.

## 0.43.15 - 2026-09-18

- Allow a coordinated stack metadata correction when its managed branch is an
  unchanged or safe successor of the published ref, even if a historical
  declared commit object is missing. Require complete commit evidence before
  considering the separate exact-rebase exception; unsafe rewrites remain
  blocked.

## 0.43.14 - 2026-09-17

- Cache stable patch IDs by immutable commit and Git diff semantics in the
  shared Git directory; batch uncached commits through one streaming log and
  patch-id pipeline. Verify cached rows, recompute when the cache is damaged
  or unwritable, and invalidate on replacement refs or shallow history changes.
- Preserve a witnessed, squash-delivered integration prefix when a later
  unmerged stack adds new product changes; continue rejecting unowned changes
  after that prefix.

## 0.43.13 - 2026-09-17

- Ignore orphaned historical coordination publishers as reconciliation evidence
  while keeping the current state, broken chains, and unreadable integration
  tips fail-closed. Report each skipped state ID.
- Reconcile published integration history after squash delivery when both the
  published and local final product trees exactly match the delivery base;
  retain the current state and ref leases and reject unowned ignore rules.

## 0.43.12 - 2026-09-16

- Preserve unchanged unrelated dirty paths while revisioning exact declared
  paths, including no-delta and manifest recovery, without weakening index,
  owned-file hash, or managed-ref lease checks.
- Scope stack metadata, publication, and absorb preflights to their owned
  paths; keep integration rebuilds guarded and reject dirty absorb targets.

## 0.43.11 - 2026-09-16

- Arm newly installed journal timers on the first interval, report whether an
  installed timer has a pending trigger, and upgrade only the exact legacy
  timer template without overwriting foreign systemd units.

## 0.43.10 - 2026-09-16

- Verify the observed live GitHub PR base by fetching the exact remote tip
  before checking ancestry. Accept historical `baseRefOid` values only when
  the PR head contains the current base; fail closed on a changed or missing tip.

## 0.43.9 - 2026-09-16

- Project a declared merge-tip stack against the unique merge parent already
  contained in its base, and skip replay when preceding commits already yield
  its exact tree, preserving the original fast-forward branch history.
  Refuse merge-tip rebuilds before mutation when replay would rewrite ancestry.

## 0.43.8 - 2026-09-16

- Recognize an absorbed squash of a declared merge-tip stack when deterministic
  replay cannot reconstruct the merge. Require the exact materialized tip,
  declared commit ancestry, and matching delivered content on every path
  changed against each commit parent; reject missing content and stale branches.

## 0.43.7 - 2026-09-15

- Allow an explicit `private_free_rules` merge-policy fallback when GitHub Free
  withholds branch-protection and repository-rules APIs for a private
  repository. The fallback accepts only the exact plan-limit response, keeps
  every other readiness check active, records a visible warning, and leaves
  final enforcement to GitHub. Public repositories and unrelated API failures
  remain blocked.

## 0.43.6 - 2026-09-14

- Keep revision-provider draft ownership changes uncommitted until the provider
  creates its single control commit. Finalization therefore observes the
  product revision at `HEAD` and retains provider ownership of the control
  commit.
- Compose a new stack over a published coordination state when the local
  integration tip adds only a linear manifest-only control suffix. Bind the
  plan to that ordered suffix and to the reviewed local, ref, digest and state
  leases; rederive unlanded pending plans and verify landed adoption results
  before saving local state. Product, merge, missing, behind, diverged and race
  cases remain fail-closed while unrelated published stacks and unmapped
  integration bytes are preserved.
- Rebuild declared stack product changes from a published partial projection
  while refusing unexplained product loss. Apply the integration-successor
  check to every operation that changes the integration ref, preserve the
  existing complete claim and landing proof checks, and refresh legacy
  coordination digests when they migrate to the current manifest form.
- Bind replay resets to separate leases for the source checkout and the
  observed destination checkout. Recheck the source HEAD, index, status,
  manifest and managed `.gitignore`, and the destination path, branch checkout,
  index and status; allow only declared control metadata changes, refuse
  concurrent dirt or path drift, and reset only the leased destination.

## 0.43.5 - 2026-09-05

- Include `.gitignore` in the same path-limited transaction commit as the
  tracked manifest when Syncwheel itself upgrades the managed ignore block.
  Existing repositories that first learn a new managed metadata pattern no
  longer remain dirty after an otherwise successful stack mutation, while
  pre-existing `.gitignore` changes are still rejected by the normal clean
  checkout guard rather than silently captured.
- Exercise the complete pre-upgrade flow: `stack create` upgrades the managed
  ignore block, commits exactly `.gitignore` and `.syncwheel/manifest.json`,
  and leaves `git status --porcelain` empty.

## 0.43.4 - 2026-09-05

- Commit a `git-tracked` Syncwheel manifest at the successful end of the same
  locked transaction that writes it. The commit is restricted to the manifest
  path, leaves unrelated staged and unstaged work untouched, and is skipped for
  `local-only`, personal, and external manifests. Stack mutations therefore no
  longer leave their tracked coordination contract dirty, while the existing
  manifest lock and active-active leases continue to serialize concurrent
  writers. No command publishes the commit automatically.
- Allow reconciliation and integration rebuild/alignment preflights to ignore
  every status under `.syncwheel/`, including tracked modifications, instead of
  only untracked entries.
- Ignore personal manifest ledger directories matching
  `.syncwheel/manifests/*.local-ledger/` in the managed Git ignore block.

## 0.43.3 - 2026-09-04

- Narrow the managed ref guard to the surface it protects. `hooks ref-guard`
  now classifies the incoming transaction first and leaves before any Git call
  when it carries no branch ref, so remote-tracking updates from `git fetch`,
  the pseudo-refs `git worktree add` writes, tags, notes and stash are no
  longer refused. When `guard.json` is missing or malformed the guard still
  refuses moves of the integration ref and manual commits on it in the primary
  checkout: with no usable configuration it cannot tell which branch is the
  integration one, so it refuses every branch ref and names
  `syncwheel hooks install --apply` as the repair. Fetch, worktree creation,
  tags, notes, stash and `HEAD` keep flowing, so a repository whose hooks
  predate `guard.json` stays usable instead of rejecting every ref
  transaction.
- Stop Syncwheel's child Git processes from inheriting `GIT_DIR`,
  `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR`, `GIT_PREFIX` and
  `GIT_NAMESPACE` from the hook environment. A guard running inside a linked
  worktree pointed its `git -C <other worktree> status` at the calling
  worktree's index and rewrote it, after which the merge that triggered the
  hook died with `fatal: stash failed`. An explicit `env=` override still wins.
  This applies to every Syncwheel invocation, not only to hooks, so
  `GIT_DIR=... syncwheel <command>` from outside a checkout no longer selects
  the repository; pass `-r <path>` instead.
- Skip the workspace-wide preflights for the `hooks guard`,
  `hooks worktree-guard` and `hooks ref-guard` callbacks. They run inside a Git
  process that is mid-operation and must decide about the incoming refs, not
  scan other worktrees.

## 0.43.2 - 2026-09-04

- Fix `validate_coordination_publication_base` (A14) to run the integration-ref
  successor check whenever `integration_ref` is in the operation's
  `changed_refs`, as the amendment specifies, instead of only for `int push`
  and `reconcile --apply --push`. The narrower scope condition let an ordinary
  `stack push` from a stale-but-honest clone silently overwrite another
  clone's already-published integration tip with `rc 0`.
- Add a direct unit test isolating the claim proof's scope check (L2) from its
  changed_refs check (L3), covering the gap noted in the round-11 review where
  the scope check could be removed without failing the existing test.

## 0.43.1 - 2026-09-03

- Fix the claim-proof changed_refs test fixture to match a real ref-set
  mismatch under A9's control-manifest fold-in instead of a stale ref count.

## 0.43.0 - 2026-09-03

- Publish each active-active draft's source ref and coordinated state atomically
  when it is created, so independent drafts cannot strand one another before a
  normal stack publication or close.
- Serialize ownership of every managed source ref through an atomically advanced
  `syncwheel/claim/heads/...` ref. Existing manifests default to advisory claim
  validation; `coordination claims backfill` prepares an explicit move to
  required validation without overwriting a foreign claim.
- Close never-published drafts remote-first: record an intent, atomically publish
  a tombstone claim and state child, save the manifest, then terminalize the
  ledger event. A retry completes only from the same tombstone generation; a
  later claim produces the terminal `close_superseded` outcome instead.
- Create draft refs with create-only compare-and-swap, reject non-CAS worktree
  reattachment, and recover interrupted create operations from generation-bound
  ledger intents. The create claim carries the intent token, and a retry removes
  its deterministic temporary worktree registration after process death.
- Journal every coordinated publication intent before its atomic push. A retry
  whose exact token is already present in claim and state completes locally
  without advancing either ref again.
- Prove that a coordinated operation landed from its own operation token in the
  published state chain instead of from current ref tips, so a legitimate push by
  another clone on the same ref no longer reports a landed operation as
  superseded, undoes its local rename, or writes that claim to the ledger.
- Terminalize coordinated publication intents. An intent whose token is in the
  published state chain completes as `already_published`; one that never reached
  the remote is abandoned as `coordination_publish_abandoned` by the next
  publication, `reconcile`, or `resume`, with reason `not_landed` when nothing
  else published meanwhile and `superseded` when the reviewed state tip was
  overtaken. A lost race, a push the remote refuses, or process death before the
  push no longer blocks further coordinated publication from that clone.
- Complete a promotion whose push landed before its manifest was saved from the
  published state: `stack promote`, `stack push`, `int push`, `stack create`,
  `stack close`, and `reconcile --apply` all finish it, rebuilding the promoted
  branch and dropping a rematerialized draft instead of requiring an exact local
  branch layout.
- Name the pending intent's own remedy command when one blocks a publication.
- Decide `close_superseded` from the claim of the pending close generation
  instead of the shared state tip, so an unrelated publication no longer aborts
  a retry that only had to complete an already-published tombstone.
- Report an unreachable coordination remote during `stack push`, `int push`,
  `stack promote`, `publish`, and `reconcile --apply --push` as an operational
  failure that names the retry command, and report an atomic push the remote
  refused without moving anything as a rejection with the same retry command.
- Adopt a pending reconcile publication intent only when it matches the
  fingerprint of the current operation.
- Prove `absorbed` against an explicitly fetched delivery SHA by comparing the
  composed stack result for a non-empty NUL-separated touched-path set,
  including squash-equivalent deliveries while rejecting odd-path omissions
  and content removed by a later revert.
- Serialize every coordinated publication cycle in a clone behind
  `<git-common-dir>/syncwheel/coordination-publication.lock`, held from the
  intent through the push, the local remainder and the terminal event. A second
  command exits 2 naming the live owner's pid instead of terminalizing an intent
  that is still in flight, and a plain retry after it finishes succeeds. Process
  death releases the lock, so the next command still recovers a dead owner's
  intent; dry runs and `handoff` take no lock.
- Record the owner (installation, host, pid, process start time, lock token) in
  every publication intent and name it in the abandonment event. Intents written
  by earlier versions stay terminalizable and are marked `legacy_intent`.
- Refuse a second terminal ledger record for one operation token.
- Prove that a coordinated operation landed from a state commit inside the
  intent's own window that declares its token, scope, changed refs, projection
  status and manifest digest, and from a claim carrying that token for every
  touched source ref. A token reused for a different operation, a state chain
  scanned before the recorded expected tip, and an intent with no recorded
  expected tip no longer prove a landing, and a claim still carrying the token
  proves one the state chain no longer carries.
- Undo the local rename of an abandoned promotion only when the remote carries
  neither the promoted ref nor a claim bearing that operation token.
- Derive the coordination token of a channel publish or close from the operation
  itself instead of the caller's `--operation-id`, which stays the clone-local
  idempotency key, and record it in the channel operation events so a retry
  recovers the same token.
- Record and terminalize a publication intent for
  `coordination claims backfill --apply`, whose claims now carry that operation
  token, and name the retry command when the coordination remote is unreachable
  during it or during `stack create --draft`.
- Complete a landed promotion at the head of `stack rebuild`, `stack sync` and
  `stack add` as well, and anchor a diverged rematerialized draft branch under
  `refs/syncwheel/recovery/drafts/` before dropping it, so a promotion that
  landed before its manifest save can no longer block unrelated stacks or name a
  remedy that refuses itself.
- Record the publication scope and the operation's whole ref set in every
  coordination claim, and require both from the claim evidence a recovery
  accepts. A claim that carries the operation token under another scope or
  another ref set proves a different operation, so the pending intent is
  abandoned instead of completed. Claim evidence stays confined to the recovery
  paths: a publication still decides from the state chain alone.
- Fingerprint a coordinated operation over the public manifest snapshot without
  `integration.derived_provenance`, which the intent and the published state
  resolve from different sources by design. On a manifest v3 clone whose
  remote-tracking state is behind, a retry of the interrupted command now
  completes from the published state instead of publishing it a second time.
- Take no exclusive publication lock on the planning and dry-run paths, so
  `reconcile`, `resume`, `stack push --dry-run`, `int push --dry-run` and
  `stack rebuild --dry-run` report the state instead of being refused for the
  duration of another command's network push.
- Refuse a second terminal ledger record when it is written rather than when the
  ledger is read, and name `ledger show` as the command that inspects one, so a
  ledger that already carries two stays readable.
- Prune the publication lock's retained stale inodes with the governed worktree
  registry's, instead of leaving one behind for every recovered dead owner.
- Name the retry command when a coordinated publish stops because the remote
  state changed after the reviewed plan.
- Stop the coordinated-publish control-manifest bootstrap from saving the
  caller's in-progress manifest to disk before the caller's own network push,
  so a remote-first close still reaches the remote before anything local is
  written even on a clone whose integration branch has never been published.
- Compute a published coordination state's `manifest_digest` from the control
  manifest committed at its own `managed_refs[integration_ref]`, carrying the
  value over from the parent state when the operation does not touch the
  integration ref, so the digest a clone writes always matches what
  `classify_coordination_state_manifest_digest` recomputes on read.

## 0.42.7 - 2026-09-03

- Add the `state-digest-heal` coordination repair class for a manifest_digest
  that matches neither the raw control-manifest digest nor the legacy
  snapshot form. This happens when a prior repair moved a managed ref while
  the manifest it pointed at genuinely changed: repair preserves the
  parent's digest byte for byte by design (it corrects transport evidence,
  not topology), leaving the digest orphaned even though the ref itself is
  correct. Previously `coordination_repair_plan` classified this state as
  neither raw nor legacy, swallowed the error, and reported `noop`, leaving
  every publish path permanently blocked. The plan now reports
  `digest-heal-required` and recomputes the digest from the manifest already
  committed at the aligned integration tip; apply appends a state child that
  changes only the recorded digest, under the same state-only CAS boundary as
  the other evidence backends, and records
  `coordination_state_digest_healed` in the ledger with both digests. A ref
  that also needs its own topology repaired is never healed alone (topology
  repair keeps priority), and an unreadable or missing registered tip stays a
  fatal error rather than a healing candidate.
## 0.42.6 - 2026-09-03

- Fix the GitHub adapter to read commit identities from the `authors[]` shape
  returned by `gh pr view`, while preserving fail-closed records for unresolved
  commit authors and supporting the legacy author shape.
- Add regression coverage for resolved and unresolved commit author identities.

## 0.42.5 - 2026-09-03

- Add a private, clone-local GitHub PR merge policy with strict provenance
  filters, dry-run/apply/clear CLI commands, and preservation of unrelated
  profile keys.
- Add the fixed `syncwheel-github` adapter and digest-bound
  `stack merge-pr` plans with exact head pinning, review-only admin bypass,
  CI/rules/thread gates, post-merge verification, idempotent reconciliation,
  and ledger receipts.
- Document the fail-closed merge contract and add focused policy, adapter,
  preflight, and transaction tests.
- Guard the shared primary checkout against manual integration commits and tracked
  changes before built-in mutations, with manifest-derived capture or queue remedies,
  a visible reasoned opt-out, persistent common-Git guard state, and fail-closed
  stable installed hooks with single-use authorization nonces. Required hook status
  is explicit: absent hooks do not block ordinary Syncwheel commands, while an
  installed hook without its stable CLI fails closed and reports as degraded.
- Make `guard.json` the atomic common-Git source of truth, run Syncwheel before every
  chained hook while propagating either failure, preserve live concurrent-process
  nonces, reject CLI paths from repository/lane/worktree state, audit disable intent
  before removal, and derive mutation preflight from one exhaustive command table.
- Honor shared, personal, and explicit manifest selection throughout guard lifecycle;
  validate every guard-state read and expose branch drift as degraded; bind nonces to
  process-start identity, audit stale malformed cleanup, and extend mutation coverage
  through revision-provider method savers and the exact recovery-remedy set.
- Treat non-UTF-8 guard state as degraded and explicitly repairable; require and ledger
  guard retarget reasons; keep partial bundles in degraded mode; rebaseline changed
  chained user hooks without overwriting them; and consolidate command and internal
  writer policy in one entrypoint registry with execute-time manifest classification.
- Document that git 2.54 runs the `reference-transaction` hook in a pre-lock
  `preparing` phase, where a chained user hook rejects before the guard decides
  in `prepared`.
- Stop counting repo-local Syncwheel state as primary-checkout dirt, so a
  git-tracked manifest a Syncwheel command just wrote no longer refuses the next
  mutation with capture and lane remedies that cannot move it.
- Let the reasoned guard opt-out lift the dirty-primary refusal too, so a clone
  that deliberately keeps shared work in its primary checkout can still run
  built-in mutations. An enabled guard still refuses, and the warning stays.
- Register the guard install and remove lifecycle and `journal schedule` as
  internal ledger writers, so every writer is classified in the single
  entrypoint registry without pulling recovery commands into the global
  manifest transaction.

## 0.42.3 - 2026-09-03

- Accept both recorded control-manifest digest forms in coordination state:
  the digest of `.syncwheel/manifest.json` on the state's integration tip, and
  the normalized public snapshot of that same manifest recorded before 0.42.2.
  Verification reports which form matched; any other value still fails closed.
  Without this, every publish, stack push, and compose from a state published
  before 0.42.2 stopped with no available publication path.
- Migrate a legacy state on its first successful publication: the successor
  carries the control-manifest digest and the ledger records
  `coordination_state_digest_migrated` with both digests and both forms.
- Add the `state-digest-migration` repair backend for a legacy state whose
  managed refs are already coherent. The plan reports
  `digest-migration-required` instead of `noop` and binds both digests; apply
  appends a state child that changes only the recorded digest under the same
  state-only CAS boundary as the other evidence backends.

## 0.42.2 - 2026-09-03

- Preserve the control manifest across integration rebuilds: reject an
  unexplained pre-rebuild manifest divergence, then restore and commit the
  manifest when the rebuild itself replaces it. The manifest-only control
  commit is built deterministically with an isolated index, verified before
  its integration ref CAS, and recorded with actor, command, and reason.
- Finish control-manifest persistence idempotently after a crash: align a
  checked-out integration branch after the ref CAS, rewrite external sources
  from the same desired manifest, and deduplicate the durable ledger receipt.
- Publish one manifest digest in coordination state: the canonical digest of
  `.syncwheel/manifest.json` on the recorded integration tip. Additive compose
  binds that digest and compares public topology snapshots structurally.
- Derive the global manifest-write transaction from one statically checked
  saver registry, including repository authority and coordination compose.
  Every parser command declares its behavior in that registry, and the
  command table is a projection of it.
- Publish the updated control commit from `stack push` as well, so the
  integration ref advances whenever a stack push changes the manifest.
- Probe the integration checkout before the control ref CAS: unrelated
  uncommitted work there now refuses the command, names the checkout, the
  paths and the command to rerun, and leaves the ref where it was. When the
  same work appears after the CAS, the operation still finishes, aligns the
  control manifest alone, and warns instead of leaving a pending intent.
- Settle a pending control-manifest intent from any manifest writer, not only
  from `stack push`, `int rebuild` and `int push`, so a later `stack create`
  can no longer strand the delivery commands. A source that already carries a
  newer proposal is kept: the interrupted operation is receipted when its
  control commit is already on the ref, and `int rebuild --reason` abandons it
  otherwise.
- Accept a modified `.syncwheel/manifest.json` as rebuild input, so the
  reviewed-proposal remedy named by a cross-clone divergence refusal can
  actually run in the checkout that carries the divergence.

## 0.42.0 - 2026-09-02

- Project Agentwheel revision-provider commits authored on a declared
  integration projection onto that exact integration tip, recording the
  integration-first base explicitly on the resulting draft stack instead of
  replaying conflicting lock changes against `origin/main`.
- Expire manifest-invalidated pending provider receipts with one local ledger
  event and the named remedy to run a new Agentwheel update; projection
  conflicts now name both their paths and the base used.
- Add manifest v3 `integration.derived_paths` and a verified Agentwheel
  revision-provider route decision. A candidate whose product blobs reproduce
  from the manifest base remains a draft stack; an allowed lock-only delta that
  does not reproduce is a trailer-marked derived integration commit, never a
  stack, draft ref, manifest mutation, or publication.
- Classify only trailer-marked derived commits, require every declared
  integration stack to be present, bind derived receipt recovery to the ordered
  integration composition, and make expiration journal-first and ledger
  idempotent. Conflict diagnostics use Git's name-only merge-tree output.
- Make the persisted route and hook-validated candidate immutable across
  recovery, keep manifest-base provider stacks landable despite their
  manifest-only control commit, and return one terminal expiry result from
  `check`, `preflight`, `finalize`, `recover`, and `release` as applicable.
- Report `derived-projection-stale` with affected paths after rebuild, preserve
  `derived_paths` through active-active coordination, and parse ownership only
  from Git's actual trailer block. Accepted cost: a derived lock does not reach
  `main` through Syncwheel until a later update qualifies for the
  `manifest-base` route.
- Route add, edit, and deletion by resulting blob equality, including an empty
  projection, and read every Git path list as NUL-delimited data without
  stripping significant line feeds or spaces.
- Bind each derived commit to a second `Syncwheel-Derived-Paths` content trailer
  and durable operation/commit/path provenance. Active-active snapshots carry
  that provenance so fresh peers retain `derived-projection-stale` after a
  rebuild; a mode-`0600`, atomically replaced and fsynced Git-common-dir store
  carries unpublished provenance across linked worktrees, while the ledger is
  an audit projection only.
- Keep narrowed or empty `integration.derived_paths` loadable and report the
  affected commits and paths as `derived-paths-narrowed`. Its named `int
  rebuild --reason 'reconcile narrowed derived paths'` remedy drops excluded
  derived commits and reconciles their provenance without disabling status,
  planning, or integration push inspection.
- Reject manifest-v2 coordination snapshots carrying derived provenance just
  like local manifest loading, and turn a partial revision-provider journal
  without valid `productPathObjects` into a named release-and-update recovery
  error.
- Treat the published coordination snapshot as the derived-provenance source and
  the Git-common-dir store as a local cache of unpublished records. A cache entry
  the snapshot has moved past is reported as `derived-provenance-diverged` by
  `validate`, `status`, and `plan` and then ignored, instead of failing every
  command that loads the manifest; two peers publishing the same declared path
  set no longer leave either of them without a usable command.
- Add `syncwheel coordination provenance reset --reason`, which discards the
  superseded clone-local records, and `--all`, which clears an unreadable store,
  both recording a `derived_provenance_reset` ledger event. Every provenance
  write now rebinds to the snapshot observed at that moment, and collects the
  temporary files a crash between write and rename would leave behind.
- Document that the common store is neither cloned nor pushed: without
  coordination a second clone sees the derived commit as unmapped, the landing
  guard does not fire there, and the provider refuses that clone.

## 0.40.2 - 2026-09-02

- Reap a registered lane with a missing path when its lease expired or its local
  owner PID is dead, regardless of its old configured-root location; retain a
  recovery ref for every existing lane-branch tip before removing the registry
  record, including a tip equal to the lane base.
- Honour `syncwheel_worktree_root` when opening a governed worktree lane.
- Add dry-run-first `worktree release <lane> --reason <why>` with explicit
  `--apply`, recovery refs, registry removal, and ledger evidence; existing
  dirty worktrees remain protected and name their recovery remedy.
- Let `gc --apply` reap eligible expired governed lanes even when active-active
  coordination is disabled.
- Resolve a moved lane through Git's current branch worktree before expiry
  cleanup, preserve dirty or locked worktrees, and report a clear dirty-race
  remedy if state changes immediately before removal.
- Restrict automatic lane cleanup to commands that are actually applying a
  mutation, while keeping previews read-only; worktree-creating `stack git` and
  `int git` forms are explicitly included.
- Make recovery-ref creation, pending cleanup, and ledger append retries
  idempotent, preserving release event type and reason after interruptions, and
  make `gc` preview and apply enumerate the same pending categories.
- Make governed-lane cleanup lock-first: acquire a tokenized Git worktree lock,
  verify its exact admin-dir and `gitdir`, persist retry intent, then anchor and
  delete refs through expected-old operations before touching the worktree.
- Probe tracked and untracked state immediately before removing only the
  verified registration, retain reappearing or changed paths, and never use a
  global worktree prune; interrupted removal and ref conflicts remain
  retryable through their recovery ref.
- Verify that the ref transaction reports `commit: ok`, accept the documented
  release retry for `branch_advanced`, and cover non-UTC lease expiry plus every
  lock, ordering, persistence, and targeted-cleanup invariant with
  mutation-sensitive tests.
- Recover a clone-local governed-worktree registry lock after `SIGKILL` when its
  owner is dead, reused, or zombie, and recover an empty or truncated lock after
  a short initialization grace; retain the atomically renamed stale inode and a
  durable recovery log.
- Fsync a cleanup-intent ledger event before refs, save registry generations by
  durable pre-image-digest CAS, and reconstruct an interrupted cleanup from the
  ledger even if the registry rolls back.
- Keep cleanup intents and terminal events selected by stack create, add, or
  capture in the effective external or personal manifest ledger.
- Make the real automatic `branch_advanced` state retryable through both `gc
  --apply` and an explicit release that re-anchors the new tip, make completed
  releases idempotent after a lost response, and select GC candidates under the
  registry lock so a reused lane id cannot yield a null-code failure.
- Answer `worktree release` with the terminal another concurrent Syncwheel
  command already wrote for the lane, instead of an unknown lane, and record the
  operator's `--reason` as a `governed_worktree_release_noted` ledger event
  whenever the terminal carries a different one.
- Let `worktree release` complete every pending reap state, not only
  `branch_advanced`, keeping the terminal type and reason of the intent already
  fsynced for it.
- Report an uninitialized registry lock recovery as such rather than as a stale
  owner, and prune retained stale lock inodes nobody holds during the next
  cleanup, keeping the recovery log as the durable evidence.

## 0.40.1 - 2026-09-02

- Pass the managed ref move handshake to shell replay steps, so plumbing
  rebuilds and `reconcile --apply` are no longer refused by the
  `reference-transaction` guard that told the user to run exactly those
  commands.

## 0.40.0 - 2026-09-02

- Add an optional `authority` block to the manifest so a repository can declare
  how far agents may take a change without a human gate: `human-gated` or
  `ai-managed`, with `source_change` and `runtime_change` as grantable classes
  and `destructive_rewrite` always denied. Absent means `human-gated`; the block
  is validated on load, never injected or enabled automatically, and stays out
  of coordination state.
- Add `syncwheel repo authority status` and `syncwheel repo authority set`
  (dry-run by default, `--apply` to write) and report the policy in
  `repo tracking status` and `status --json`.

## 0.39.1 - 2026-09-01

- Name manifest-derived capture or queue commands whenever an occupied primary
  checkout, a governed-worktree capacity limit, or an expired lane stops the
  workflow, rather than leaving agents to reconcile work manually.

## 0.39.0 - 2026-09-01

- Add plan-first `stack classify-integration` for manifest-only ownership of an
  integration commit. The operation requires an exact plan digest, updates no
  refs or worktrees, and preserves the commit in later cherry-pick and
  `merge-stacks` integration projections without materializing it on the stack
  source branch.

## 0.38.1 - 2026-09-01

- Guard the base branch and every stack landing target in the `pre-push` hook.
  A raw `git push origin HEAD:main` used to go through while the same push to
  the integration branch was refused; only `stack land` may publish there now.

## 0.38.0 - 2026-09-01

- Add explicit, clone-local governed worktree lanes through `syncwheel worktree
  open`, with a four-lane capacity, owner and lease records, configured-root
  containment, optional `--full` mode, and no automatic fallback from the
  primary checkout.
- Retain unfinished lane state visibly, recover committed clean lanes to a local
  recovery ref before reaping them, and expose machine-readable diagnostics plus
  terminal warnings for dirty, expired, pending, or unknown governed lanes.

## 0.37.1 - 2026-09-01

- Resolve the worktree path through `syncwheel_worktree_root` in `stack rebuild`,
  `int rebuild`, and `--auto-worktree`. They went straight to the hardcoded
  sibling layout, so a repository declaring a root still got worktrees dropped
  next to it while only `reconcile` honoured the setting.

## 0.37.0 - 2026-09-01

- Add a `reference-transaction` guard that refuses to rewind a manifest-managed
  branch onto a commit that does not contain its current tip, closing the gap
  where a plain `git reset --hard` silently dropped committed work that
  `pre-commit` and `pre-push` never observe.
- Resolve the ref directly when Git reports a zero old value, so a rewind
  performed with `git branch -f` is not mistaken for a branch creation.
- Authorize Syncwheel's own rebuilds per spawned Git process rather than through
  its ambient environment, and fail the hook open so a missing interpreter or an
  unreachable `syncwheel` can never block an ordinary commit.

## 0.36.3 - 2026-08-31

- Publish a local-ahead manifest-only integration control commit instead of
  normalizing it back to an older remote projection with the same product tree.

## 0.36.2 - 2026-08-31

- Allow a governed revision-provider handoff when `main-integration` is ahead
  of coordinated state only through manifest-only control commits.
- Treat declared stack commits already contained by the canonical base as
  absorbed instead of replaying them into artificial lock-file conflicts.
- Accept integration projections that differ only by the tracked Syncwheel
  manifest while continuing to reject unprojected product changes.
- Use the same absorbed-stack and manifest-control semantics for reconcile
  reports and the final coordinated publication gate.

## 0.36.1 - 2026-08-31

- Treat patch-equivalent replayed commits as satisfying stack and integration
  projections, while still rebuilding branches whose base or projected tree is
  genuinely stale.

## 0.36.0 - 2026-08-30

- Add a strict Agentwheel revision-provider protocol with exact path and hash
  leases, clean-checkout gating, and deterministic operation ownership.
- Validate product and manifest-only control commits through repository hooks
  before compare-and-swap ref updates, without publishing remote state.
- Add crash-safe, idempotent recovery for product commits, draft ownership, and
  control state, including audited no-commit and no-delta outcomes.
- Lease the physical Git index and pinned base ref across every provider phase,
  snapshot typed direct and symbolic ref identity across hook and final checks,
  and make ledger records and checkpoints fsync-backed with deterministic
  incomplete-tail recovery.
- Reject managed-branch base aliases, normalize bounded error responses, and
  recover only provably operation-owned `index.lock` files after fatal process
  interruption.
- Preserve typed symbolic-ref leases without dereference collisions and require
  bounded manual cleanup for unprovable Git 2.43 ref locks after process-group
  termination, before every recovery shortcut or terminal response.
- Restrict revision-provider bases to direct leased refs or exact commit SHAs,
  reject revision syntax, abbreviated hashes, and symbolic refs, and persist the
  owned stack on the immutable peeled base commit.
- Report the projected `draftTipSha` separately from the integration control
  commit, with all-or-none terminal draft ownership fields.

## 0.35.2 - 2026-08-30

- Converge the required repository hook bundle before every normal repo-aware
  Syncwheel command, including status and validation, while preserving explicit
  hook lifecycle commands, `local-only` clones, and reasoned clone-local disables.

## 0.35.1 - 2026-08-29

- Add `check --strict` as a deterministic readiness gate for validation
  warnings and non-empty reconciliation plans while preserving the observational
  exit behavior of plain `check`.
- Detect undeclared commits on local and publication-remote stack branches, and
  report published local/remote branch misalignment.
- Isolate each personal manifest's append-only ledger and replay checkpoint from
  the shared manifest and other personal operators.

## 0.35.0 - 2026-08-29

- Add a fast-forward coordination repair backend that binds the complete
  recorded-to-observed commit interval, both endpoint trees, and all guarded
  refs into a reviewed plan before appending state-only evidence.
- Refuse non-descendant histories, intervals above 1024 commits, ownership or
  plan uncertainty, state lease loss, and managed-ref drift without updating
  the managed branch.

## 0.34.9 - 2026-08-28

- Reject persistent desk replay for an empty stack before refs, worktrees,
  ledger events, or manifest state can mutate; keep automatic and plumbing
  replay available for empty stacks.
- Define desks as conflict-resolution or isolated validation surfaces for
  non-empty materialized stacks, and direct routine authoring and validation to
  the integration checkout.
- Initialize the source Syncwheel skill metadata at version 1.0.

## 0.34.8 - 2026-08-22

- Add a tree-equivalent coordination repair backend that proves identical
  managed-ref trees, binds every observed ref into the reviewed plan, and
  appends only coordination evidence under an exact state-ref lease.
- Stop fail-closed on different content, ownership uncertainty, state lease
  loss, or managed-ref drift before or immediately after the state CAS; the
  existing `github-lock` backend remains unsupported and non-mutating.
- Add digest-bound `coordination compose` for one additive local stack proposal
  derived from a known append-only base state. It preserves independently added
  remote stacks and unmapped integration commits while atomically publishing
  only the new stack ref and an append-only partial state child.

## 0.34.7 - 2026-08-22

- Treat the declared journal branch as the compliant primary checkout, so the
  managed checkout and commit guards do not apply delivery integration rules to
  a journal repository.

## 0.34.6 - 2026-08-22

- Bootstrap a missing remote journal branch with an exact absence lease, while
  retaining the existing fail-closed exact lease for an already-published ref.

## 0.34.5 - 2026-08-21

- Allow `resume` and `reconcile` to select their requested replay mode when
  their parser does not expose legacy `--in-place` or `--worktree` fields.

## 0.34.4 - 2026-08-21

- Accept a published stack ref rebuilt onto an advanced declared base only when
  Syncwheel can reproduce the exact deterministic replay of the prior declared
  commits. Divergent source content, ownership changes, and topology changes
  remain blocked by the managed-ref guard.

## 0.34.3 - 2026-08-21

- Compare the raw persisted manifest after an in-place replay, while retaining
  normalized validation for the manifest transaction. This accepts an unchanged
  tracked manifest whose omitted defaults are normalized only in memory.

## 0.34.2 - 2026-08-21

- Defer reconciliation manifest persistence until every requested stack and
  integration replay succeeds, so a tracked manifest cannot make its own
  in-place integration rebuild fail.
- Verify the exact manifest state materialized by an in-place replay before
  allowing the final atomic manifest write.

## 0.34.1 - 2026-08-21

- Recognize a single-parent integration commit whose patch is already reachable
  from the declared integration base as absorbed delivery evidence during
  reconciliation, instead of requiring manual ownership recovery.

## 0.34.0 - 2026-08-20

- Add `stack land`: a plan-first direct-landing path for a declared stack that
  validates exact source and integration projections, dependencies, clean
  worktrees, delivery observation, active-active alignment, required local
  checks or verifier-bound attestations, and a digest-bound exact lease.
- Keep PR promotion explicit: policy, check, merge-conflict, linear-history,
  or remote-rejection stops return the `stack promote` route and never create a
  pull request automatically. Landing supports fast-forward or deterministic
  two-parent merge candidates, durable operation receipts, and observation-only
  retry reconciliation.

## 0.33.4 - 2026-08-20

- Preflight every local reconciliation rebuild or alignment target before the
  first mutation. A dirty later target now stops `reconcile --apply` and its
  `sync` and `publish` wrappers without changing an earlier stack, manifest,
  or ledger.

## 0.33.3 - 2026-08-20

- Extend repository hooks with a primary-checkout guard: `post-checkout` reports
  branch drift immediately and `pre-commit` blocks commits outside the declared
  integration branch while feature worktrees remain allowed.
- Automatically install or upgrade the reversible hook bundle before mutating
  Syncwheel operations in required `git-tracked` clones; keep status and
  validation read-only and explicit about missing, stale, or tampered hooks.

## 0.33.2 - 2026-08-16

- Add plan-first `hooks status|install|remove` lifecycle for a composable managed-ref pre-push guard.
- Derive protected integration, stack/draft source, channel, coordination-state, historical owned, and journal refs dynamically.
- Scope publisher bypass to a short-lived, single-use remote/refset authorization and route every Syncwheel publisher through it.
- Document the local `--no-verify` limitation and GitHub ruleset/App hardening path.
- Make the guard required-by-default for owned `git-tracked` clones, with visible
  compatible migration, fail-closed mutation enforcement after activation, and a
  persisted reason-required opt-out.
- Permit fail-closed partial adoption of real new stack refs without rebuilding
  integration when integration shape and existing membership are unchanged.

## 0.33.1 - 2026-08-16

- Add plan-first `coordination repair` with a serialized reviewed plan, exact
  coordination-state CAS, append-only byte-preserving child state, ownership
  and pending-merge stops, idempotency, and post-application verification.
- Require a continuous external write freeze or transactional backend for
  apply; reject GitHub branch locks as unsupported because administrators can
  bypass or change them concurrently.

## 0.33.0 - 2026-08-15

- Add manifest version 3 deployment channels: ordered, pinned stack
  compositions materialized as rebuildable Git branches without treating branch
  publication as proof of an environment deployment.
- Add plan-first channel create, add, remove, replace, refresh, promote,
  channel-local resolve, apply, publish, and close lifecycles with deterministic
  plan digests, durable operation intent, terminal receipts, and
  observation-only reconciliation.
- Publish channel refs with exact leases and active-active coordination state;
  reject stale plans, changed refs, conflicts, and unknown outcomes instead of
  silently replaying them.
- Add shared and explicitly expiring ephemeral channels, exact dependency and
  stack-pin provenance, deterministic diff and inspection output, and bounded
  ledger evidence for channel operations.
- Document the difference between stacks, the full integration branch, pinned
  channels, and deployment-provider state across the CLI, agent contract, and
  public site.

## 0.32.0 - 2026-08-14

- Add manifest `repository_mode: "journal"` with explicit branch, remote,
  include/exclude allowlists, maximum file size, and a default 30-minute interval.
- Add plan-first `journal status`, `journal snapshot`, `journal publish`, and
  Linux systemd user scheduler install/status/remove commands.
- Snapshot through a locked temporary index, reject sensitive or secret content,
  verify HEAD and file stability, avoid empty commits, and realign the real index
  without changing the worktree.
- Publish only from an unchanged observed remote parent with an exact lease and
  stop on remote-ahead, divergence, or lease loss without history surgery.

- Bring the published surface in line with the working model: the landing page, README, `llms.txt`,
  `AGENT.md` and the bundled `syncwheel` skill no longer present a dedicated worktree per branch as
  the way to work. They now describe a single checkout, automatic replay-mode selection, and draft
  stacks, and the skill documents `--replay-mode`, `stack create --draft`, `capture-integration`,
  `promote` and `demote`.

- **`auto` no longer creates a worktree.** The default replay mode now selects
  `plumbing` where Git supports `merge-tree --write-tree`, and falls back to
  `ephemeral` below that threshold; `in-place` is still used when the target
  branch is already the current one, and `desk` when it already has a worktree
  or you ask for one. Routine `stack rebuild`, `int rebuild` and
  `reconcile --apply` therefore stop leaving a worktree behind — the last one
  matters most, since it is where worktrees used to accumulate. `desk` remains
  available and becomes what its name says: a place someone deliberately chose
  to work, and `reconcile --apply --replay-mode desk` restores the previous
  behaviour when that is what you want. Selection is available at
  four levels, most specific first — the `--replay-mode` flag, `replay_mode` in
  the repo-local `.syncwheel/profile.local.json`, `defaults.replay_mode` in the
  manifest, then built-in `auto`. Use the new `syncwheel replay-mode` command to
  read or set the repo-local default. An unavailable mode makes `auto` fall
  back rather than fail. The chosen mode is now recorded in `plan --json` and in
  the `stack_rebuilt` and `integration_rebuilt` ledger events. `use <name>` now
  keeps the other keys in `profile.local.json` instead of replacing the file.
- Add `--replay-mode plumbing`: Git 2.38+ replays directly through
  `merge-tree --write-tree`, `commit-tree`, and one final `update-ref`, without
  creating a working tree. Git capability is detected at runtime; older Git
  releases use the existing ephemeral replay path. A plumbing conflict names
  its paths and stops with an explicit `--replay-mode desk` retry command. The
  target ref must not already be checked out.
- Publish draft source refs to the coordination remote. Under `active-active`
  coordination, `stack push` and `reconcile --push` now carry
  `refs/heads/syncwheel/draft/*` through the normal atomic leased publication,
  so a second clone can rebuild a draft from the manifest alone. Pushing a draft
  anywhere else — a target/forge remote, an overridden `--remote`, or any
  uncoordinated manifest — is still refused and names the state.
- Add the explicit `--replay-mode ephemeral` rebuild path. It replays in a
  detached temporary worktree, updates the real branch ref before ledger
  collection, and removes the worktree on both success and failure.
- Add `stack capture-integration` to assign integration-first commits to a
  stack, rebuild only that branch through the shared replay executor, and keep
  no capture worktree after completion. Unmapped integration diagnostics now
  offer capture into a new draft stack as the durable remedy.
- Introduce an internal replay plan/execution seam while preserving the current
  porcelain replay behavior and dry-run transcript byte-for-byte.
- Add a hermetic, clone-per-execution replay determinism harness covering
  replayed commit identity, moved bases, binary files, renames, file mode
  changes, merge rejection, and the explicit stop policy for empty commits.
- Make stack and cherry-pick integration replays reproducible by carrying each
  source commit's author and committer metadata, while disabling clone-local
  rerere and non-reproducible GPG signing for replay commands. The first rebuild
  after this release can rewrite existing replayed branch SHAs once to their
  stable deterministic values; unchanged later rebuilds are no-ops.
- Make `merge-stacks` integration merge metadata deterministic by deriving it
  from the tip of each merged stack.
- Add draft and published stack state with a backwards-compatible published
  default, coordination-safe draft state transfer, and derived publication state.
- Add materialized `stack create --draft`, `stack promote`, and `stack demote`
  lifecycle commands. Promotion transfers managed branch ownership through an
  explicit active-active coordination permission, publishes a tombstone for the
  retained draft ref, and reports an old-name reconcile worktree path instead
  of moving it. Draft publication is refused while draft rebuilds remain
  available.
- New manifests require every declared stack to participate in integration;
  `stack create` now includes it by default under that policy.
- Add `manifest require-integration` to preview and apply an explicit migration
  after absorbed or abandoned stacks are closed.
- Reject required-membership manifests that leave declared stacks outside
  `integration.stacks`.

## 0.22.1 - 2026-08-02

- Document lossless dirty-checkout relocation, patch-equivalent merge proof,
  metadata-first stack closure, and recovery retention through verified delivery.

## 0.22.0 - 2026-07-31

- Require the primary Git worktree to remain on the manifest integration branch while allowing
  feature commands from dedicated worktrees; block status, validation, planning, checks, and
  handoff when the invariant is broken.

- Harden the Syncwheel skill with managed-repo detection, post-merge
  housekeeping guidance, squash-merge verification, and a housekeeping design
  spec.
- Default Syncwheel-managed worktrees to repo-relative `.syncwheel/wt/` while
  preserving explicit `var/syncwheel` manifest settings.
- Clarify that feature PRs deliver to their intended branch, never to
  `main-integration`, and document the post-merge stack cleanup flow.

## 0.21.3 - 2026-07-31

- Derive the checked-in GitHub Pages version labels from the root `VERSION`
  file, update them through the pre-commit release flow, and reject drift in CI.

## 0.21.2 - 2026-07-27

- Preserve canonical and publication remote identity in public coordination
  state without exposing local aliases, and reject unassigned remote aliases.
- Validate typed remote references at the remote-state boundary before handoff,
  race classification, or merge acceptance can consume them.

## 0.21.1 - 2026-07-27

- Prevent a tombstoned branch that becomes active again from becoming a local
  GC candidate, and require the tombstone's original remote tip before cleanup.
- Let closed-stack worktree locks be released by stack ID and revalidate GC
  candidates immediately before local deletion.
- Keep local remote aliases and remote-qualified local refs out of public
  coordination state while preserving each checkout's local transport config;
  retain canonical versus publication remote roles in schema 2 and reject
  ambiguous aliases.

## 0.21.0 - 2026-07-24

- Add manifest version 2 active-active coordination with a persisted disabled
  mode, explicit migration, and safe defaults for new `git-tracked` manifests.
- Publish managed refs and append-only remote coordination state through one
  atomic, exact-lease protocol; fail closed when atomic push is unavailable or
  a stale manifest would erase a remotely published stack.
- Add `handoff`, `coordination init`, `coordination disable`, `gc`, local
  worktree locks, and tombstone-backed `stack close` commands.
- Classify concurrent publication races as equivalent, explicitly mergeable
  disjoint stack changes, or conflicts; require `publish --accept-merge` for
  a reviewed merge.
- Add public protocol documentation and temporary-bare-remote coverage for
  atomic rejection, ownership, partial publications, legacy compatibility,
  privacy-safe state, tombstones, locks, and local cleanup.

## 0.20.0 - 2026-06-14

- Add short CLI aliases for common repo, manifest, JSON, dry-run, reconcile,
  push, remote, worktree, tracking, stack, integration, and self-update options.
- Add `spoke` as a readable CLI alias for `stack`.
- Document the short-flag map for agent and human workflows.

## 0.19.0 - 2026-06-13

- Add repo-local `syncwheel_tracking` policy for `git-tracked` and
  `local-only` Syncwheel manifest setup.
- Add `syncwheel repo tracking status` and `syncwheel repo tracking set` for
  inspecting and migrating manifest tracking modes.
- Default Syncwheel-managed worktrees to repo-relative `var/syncwheel/` through
  `syncwheel_worktree_root`.

## 0.18.0 - 2026-06-10

- Add uv packaging with a `syncwheel` console script while preserving direct
  `python3 scripts/syncwheel.py ...` execution.
- Add an idempotent `scripts/install.sh` for production uv installs and
  editable development installs.
- Extend `self status`, `self check-update`, and `self update` to distinguish
  git checkouts, uv tool installs, and plain script execution.
- Teach uv tool installs to check the upstream `VERSION` file directly and
  update with uv.
- Add CI coverage for editable and git-sourced uv tool install modes.

## 0.17.0 - 2026-05-13

- Add a segmented append-only ledger under `.syncwheel/ledger/` with a replayed
  checkpoint for cross-machine recovery state.
- Record manifest saves, stack rebuilds/pushes, and integration rebuilds/
  alignments/pushes into the ledger.
- Add `ledger show` to inspect the current replayed ledger state.
- Teach `resume` to restore previously known historical stacks from the ledger
  when ownership is deterministic and the historical branch still exists.

## 0.16.1 - 2026-05-13

- Remove Jira-specific stack auto-creation from `resume` so the recovery flow
  stays tracker-agnostic.
- Keep `resume` conservative: it now auto-registers only commits with exactly
  one already-detected owner and leaves all other cases in manual review.

## 0.16.0 - 2026-05-13

- Add `reconcile --mode resume` and the top-level `resume` command for
  cross-device recovery flows.
- Let `resume` auto-register unmapped integration commits on a deterministic
  owning stack.
- Allow integration rebuild/alignment to proceed from the primary checkout when
  that checkout is dirty only because of untracked `.syncwheel/` metadata.

## 0.15.0 - 2026-05-07

- Add commit-level guidance for unmapped integration commits in `check` and
  `reconcile` output.
- Include changed files, containing branches, likely stack owners, related
  declared commits with matching subjects, and suggested next commands.
- Add JSON diagnostics under `diagnostics.unmapped_integration_commits` for
  automation and tests.

## 0.14.0 - 2026-05-05

- Add top-level `sync` and `publish` lifecycle commands.
- Make safe local-to-remote alignment the default for `reconcile --apply`,
  `sync`, and `publish` when local and remote both match the manifest
  projection, with `--no-align-local-to-remote` as the escape hatch.
- Improve reconcile plan wording for remote projection alignment, local
  projection publishing, unassigned integration commits, and manual review
  cases.

## 0.13.2 - 2026-05-05

- Make `stack add` validate integration-first commits immediately.
- Reject commits made on top of a stale integration projection before mutating
  the manifest, and validate the updated stack projection before saving.

## 0.13.1 - 2026-05-05

- Stop writing the fallback `Syncwheel <syncwheel@example.com>` identity into
  target repository Git config during projection worktrees.
- Respect normal Git identity resolution for commit-creating commands and emit
  a yellow warning before using the Syncwheel fallback identity only when
  `user.name` or `user.email` is missing.

## 0.13.0 - 2026-05-05

- Add `stack absorb` for integration-first workflows where changes are made on
  the integration branch and then moved into the owning stack branch.
- Support pathspecs, `--staged`, default amend behavior, `--no-amend` with a
  custom commit message, and worktree creation/reuse for the target stack.
- After a successful absorb, update the manifest commit list and remove the
  absorbed patch from the integration checkout.

## 0.12.1 - 2026-05-05

- Show `git status --short --branch` in `reconcile` output before validation
  and drift sections so dirty working trees are explicit.
- Include `working_tree_status` and `working_tree_dirty` in `reconcile --json`
  output.

## 0.12.0 - 2026-05-04

- Add `reconcile --align-local-to-remote` for history normalization when local
  and remote branches both match the manifest projection but still differ by Git
  history.
- Keep that normalization explicit so normal `reconcile` remains a content
  no-op in the both-valid case.
- Add regression coverage for stack and integration branches with diverged
  history and identical projected trees.

## 0.11.1 - 2026-05-04

- Fix `reconcile` no-op detection when rewritten local and remote histories
  already match the manifest projection by tree but do not contain the exact
  historical manifest SHAs.
- Prevent validation SHA-containment drift from forcing rebuilds when
  `local_matches_projection` is already true.
- Add a regression test for diverged commit history with the same projected
  tree.

## 0.11.0 - 2026-05-04

- Make `reconcile` converge stale local managed branches to remote refs when
  those remote refs already match the manifest projection.
- Avoid regenerating new replacement SHAs, updating the manifest, or pushing
  again in the normal multi-device case where another device has already
  published the correct projection.
- For `merge-stacks` integration projections, let `reconcile` evaluate remote
  stack refs that already match the manifest so stale local stack branches do
  not cause false integration rebuilds.

## 0.10.0 - 2026-05-04

- Make `reconcile --push` use `--force-with-lease` by default, matching the
  normal multi-device lifecycle for rebuilt managed branches.
- Add `reconcile --no-force-with-lease` as the explicit escape hatch for normal
  Git pushes.

## 0.9.1 - 2026-05-04

- Add explicit `--force-with-lease` support to `reconcile --push`, `stack push`,
  and `int push` so the common rewritten-branch publish path does not require
  remembering Git passthrough syntax.
- Keep Git passthrough after `--` available for advanced push flags.

## 0.9.0 - 2026-05-04

- Add top-level `reconcile` / `rec` as the preferred multi-device maintenance
  workflow for manifest-owned stacks and integration branches.
- Report stack and integration drift against local branches, remote refs, and
  manifest-projected trees.
- Support dry-run-by-default planning, explicit `--apply`, optional `--push`,
  worktree-root rebuilds, stack filtering, publication remote override, and
  manifest SHA refresh after stack rebuilds.
- Add tests for reconcile planning and apply behavior with an external
  manifest.

## 0.8.2 - 2026-05-04

- Add `self install-hooks` so any Syncwheel clone can install the tracked Git
  hooks with a standard Syncwheel command.
- Report hook activation state in `self status`.

## 0.8.1 - 2026-05-04

- Add a tracked pre-commit hook for the version-bump guard.
- Add staged-file mode to `scripts/check-version-bump.py` so local hooks can
  reject commits before they are created.

## 0.8.0 - 2026-05-04

- Add `int sync-status` to compare local integration, remote integration, and
  the manifest-projected integration tree.
- Add `int align-remote` to backup and reset a clean shared integration checkout
  to its remote only when the remote matches the manifest projection, unless
  explicitly forced.
- Add `manifest compare` to inspect different integration compositions and
  identify shared, divergent, and composition-only stacks.
- Add end-to-end Git tests covering shared-integration remote alignment and
  multi-manifest comparison.
- Add a version-bump guard so release-relevant CLI changes must update
  `VERSION`, `CHANGELOG.md`, and the README current-version line.

## 0.7.2 - 2026-05-02

- Publish the detached-head update-detection fix as a new release version so pinned installs can verify the notifier behavior against a newer tagged version.

## 0.7.1 - 2026-05-02

- Detect available updates for detached-head and submodule-style syncwheel installs.
- Reuse existing target worktrees more safely during rebuilds.
- Clarify detached-install update detection in the docs.

## 0.7.0 - 2026-05-02

- Add built-in self update commands: `self status`, `self check-update`, and
  `self update`.
- Add automatic per-install update policy with `self mode off|notify|auto`.
- Emit visible update notices on normal syncwheel usage so human operators and
  AI agents do not silently keep using an outdated checkout.

## 0.6.0 - 2026-04-30

- Make `main-integration` the default shared integration branch created by
  `init`.
- Update the documented default operating model so day-to-day combined work
  happens on the integration branch and `main` remains the promotion branch.

## 0.5.1 - 2026-04-30

- Document `init` as the default manifest bootstrap command; keep `--stdout`
  as an advanced piping option.

## 0.5.0 - 2026-04-30

- Add repo-local profile selection with `use <profile>` and `use --shared`.
- Resolve `.syncwheel/profile.local.json` automatically when no explicit
  manifest or personal profile is passed.

## 0.4.0 - 2026-04-30

- Add `check`/`ck` as a single fetch + validate + plan command for the common
  inspection flow.
- Add short aliases for common commands (`st`, `v`, `pl`, `s`, `i`, `s new`,
  `s rb`, `i rb`, `g`) and `-p` for personal manifests.
- Add `SYNCWHEEL_REPO` and `SYNCWHEEL_PERSONAL` environment defaults so host
  projects can provide concise wrapper commands.

## 0.3.0 - 2026-04-30

- Add `init --personal <name>` to create ignored local manifests under
  `.syncwheel/manifests/<name>.local.json`.
- Add `stack create` so stack entries can be created without hand-editing the
  manifest.
- Document command-first manifest and stack creation flows for humans and AI
  agents.

## 0.2.0 - 2026-04-30

- Replace the previous materialization UI with the object/action CLI:
  `stack ...` and `int ...`.
- Add `stack sync`, `stack set`, and `stack add` so commit lists do not need to
  be edited by hand.
- Add `stack rebuild` and `int rebuild`, with worktree mode, `--in-place`, and
  `--dry-run`.
- Add `stack push` and `int push` wrappers around `git push`, including
  passthrough arguments after `--`.
- Add `stack git` and `int git` wrappers for running arbitrary Git commands in
  the target branch worktree.
- Add `integration.strategy: "merge-stacks"` for merge-shaped integration
  branches.
- Create automatic backup branches before rebuilding existing targets.
- Document the worktree-first model and human command recipes.

## 0.1.0 - 2026-04-29

- Initial manifest-driven status, validation, plan, and deterministic branch
  rebuild workflow.
