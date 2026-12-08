# #180 R1-B — canonical recovery architecture proposal

Status: DESIGN FOR OWNER REVIEW, not implemented or qualified. Parent #180
(R1), coordinator #158. Frozen runtime baseline
`db0e6f1e7ed467e58818133780e3a358c74373b7` /
`a3f831c170aa63420c9c2349d939e6c13f50bf0e`.

## 1. Accepted failing-before evidence

R1-A1 owner execution: candidate
`c7fa73a39d7a76fe16aa9e76a0bd90bed7bf318c`, tree
`1d8c5ce2a431d72b64727bdb348ca94bc2c7129f`, Windows AMD64 Python
3.11.9 Core 0.6.7. Ruff PASS; clean synchronized source checkout;
external evidence R1A1-20261207-220600. See issue #180 comment 7504341809.
Four actual writer processes terminated with verified exit code 137;
five baseline witnesses characterized. Actual writer refused a competing
write while alive, and stale lock refused post-kill writes. Original
synthetic crash workspace preserved in each case. Separate diagnostic
copies (known dead child, not supported product repair) establish:

| Boundary | Pointer after kill | After diagnostic lock removal |
|---|---|---|
| Lock acquired | 1 | Retry commits 2 |
| Record durable | 1 | Integrity refusal |
| Snapshot durable | 1 | Integrity refusal |
| Pointer published | 2 | Retry commits 3 |

Malformed unreferenced future snapshot: exact current graph PASS, full
history enumeration ReadError, write IntegrityError. A156-06 is a
history/write/availability defect, not evidence that all current reads
fail. Corbeau's original crash files were lost; R1-A1 is a fresh
reproduction. Raw retained evidence not independently inspected by the
coordinator. Linux, actual packet render, first creation, partial file
writes, temp pointer and recovery interruption remain separate witnesses.

## 2. Decision: rollback of uncommitted namespace, never inferred commit

Keep schema-v1 canonical record/snapshot formats and sole mutable current
pointer. Keep strict validation, exclusive immutable writes and atomic
pointer replacement; do not replace the storage system with a database,
automatic roll-forward, highest-file selection or destructive cleanup.

"Rollback" here means relocating *only proven uncommitted namespace*
out of the active canonical layout, after explicit reviewed authorization.
It never means reversing a published pointer, deleting historical Scores,
rewriting an existing committed revision, or changing academic judgment.

A complete, verified future snapshot is still uncommitted until the
pointer selects it. Structural validity is not authorization to adopt.
After a post-publish interruption, that committed graph is retained;
a stale fence is not evidence that its commit failed. At this layer
recovery does not retry a business operation or promise its idempotence.
Packet and other workflow owners must reconcile their durable outputs
against actual committed state and explicitly resume.

### Classification

| Classification | Required treatment |
|---|---|
| Active writer / active recovery | Refuse mutation, do not interfere |
| Valid current pointer and complete committed history | Exact committed bytes authoritative |
| Valid pointer with additional records/snapshots | Inventory extras, preserve bytes; only verified unreferenced future paths eligible for reviewed relocation |
| Malformed future file | Inventory as raw bytes without parsing as canonical; eligible only after positive exclusion from committed chain |
| Pointer temp file | Never canonical by filename; only exact recognized writer temp pattern after exclusion and review |
| Missing/corrupt committed record, predecessor, marker or pointer | Block recovery, preserve bytes, escalate to verified backup/operator |
| No current pointer, no marker/history | Empty work, subject to safe lock/intent checks |
| First commit interrupted before pointer | Recover only with positively established uncommitted initial transaction; missing pointer alone cannot establish never-committed state |
| Unknown path/type, reparse point, symlink, ambiguous identity | Report and block unsupported automatic action |
| Derived catalog | Non-authoritative; verified rebuild only, no row patch |

Determine committed closure from exact pointer through each predecessor
and all historically referenced record versions, not from only the
current graph, a max filename, or the set of every on-disk snapshot.
Prove required contiguity and reference identities, digest bytes and
domain invariants, including applicable Core Standards validation.
A missing Standards context is BLOCKED, not corrupt data. Any unexplained
gap or previously selected record missing is fatal. Preserve all
historically selected bytes even when superseded in the current graph.

Read-only diagnostic inventory must retain malformed unreferenced file
information without treating it as a committed parse failure. It must
not create directories, locks, journals, or catalogs. Do not claim a
consistent observation when the observed state changed during collection;
recheck pointer and inventory, label races/uncertainty. All mutating
preconditions are repeated under exclusive writer/recovery protection.

## 3. Exclusion and ownership (prototype and verify before integration)

Proposed local-filesystem protocol: a stable, work-qualified OS exclusion
object in Concord-owned state; all new canonical writers and recoverers
take the same nonblocking exclusive kernel lock for their full operation
(including journal transitions and cleanup). Windows byte-range locking
and POSIX flock are candidate implementations, to be tested against
actual concurrent processes. Kernel handle lifetime, not PID/timestamp
age, determines cooperating local liveness. Never unlink/recreate the
guard inode/file while supported processes can hold it; acquire safely
without truncation and reject links/reparse points and replacement.
Ensure explicit close on exceptions, no inheritance into subprocesses,
and same-process/thread exclusion as well as cross-process exclusion.
A directory's presence or a successful PID probe is not an OS lock.

Retain the existing exclusive-create write.lock as a compatibility fence
and durable interruption indicator; a new versioned owner record binds
work, operation, transaction token, protocol version and diagnostic owner
metadata. PID/host/process-start time are diagnostic hints, not proof
of staleness. New writer creates fence only after acquiring the common
guard; holds guard until fence cleanup and releases handle last. Fence
is kept on uncertain outcome; retries must diagnose rather than silently
remove it. Normal writers must block on an unresolved recovery journal,
even if the fence was already removed during a previous interrupted
cleanup. Normal commits must remain fail-closed if orphan history exists.

Legacy clients do not respect the new guard or pending journal. Require
exclusive local workspace custody with no legacy/foreign/sync writers
during recovery or protocol transition. Retaining the old fence is a
defense in depth, not a guarantee against concurrent old binaries.
Never infer a legacy/malformed/unknown lock is stale merely because the
new guard is free; require explicit offline operator confirmation of
quiescence, with supported proof/diagnostics, or refuse. Do not offer
blind age-based clearing or unsafe auto-recovery for a remote owner.
A crash while initially creating owner metadata can leave an empty
or malformed fence; classify it as unknown unless another valid durable
intent establishes its exact identity. No unauthenticated claim of
distributed lock support on SMB/NFS/cloud-synced replicas. Multi-host
and sync conflicts require separate Core/workspace policy and evidence.
Identify actual supported local filesystem/host scope at qualification;
do not silently treat a cloud folder as globally coordinated.

Catalog builds are currently separately locked; coordinate safe ordering
or refuse active/unknown catalog writers when relocation could race with
their reads/builds. Do not modify catalog rows. Inventory sibling
Template/Packet/arrangement/publication protocols separately; this design
does not automatically make them recoverable.

## 4. Reviewed plan and durable recovery state machine

Proposed layout under the exact Concord state root, separate from canonical
record/snapshot paths: `recovery/<recovery-id>/` containing versioned
plan, journal/phase receipts, preserved bytes and final receipt. Exact
layout/schema and naming to be specified in R1-C/D before mutation.
Do not place an unrecognized directory where historical readers or
catalog inventories interpret it as a canonical record. Audit source
inventory, backup, diagnostic and discovery compatibility explicitly.
Uncommitted bytes retain privacy at least as restrictive as the original;
no student content in public logs/receipts, no automatic disposal.

1. Diagnose read-only and present exact work identity, current pointer
   revision/hash (or positive first-creation intent), categorized file
   inventory (relative path, size, SHA-256), blockers, proposed actions,
   and consequences. Do not render raw private record bodies.
2. Prepare explicit immutable review plan with version, plan digest,
   expected pointer/closure fingerprint, exact source and destination
   identities, fence/guard metadata and permitted mutations. Present
   "preserve committed state; quarantine these uncommitted files; release
   interruption fence; derived catalog may need rebuild". The teacher
   or operator explicitly authorizes that plan with attribution, not an
   authentication claim. Unknown/conflicted state is non-actionable.
3. Acquire common exclusive guard, check quiescence and compatibility,
   re-read exact plan preconditions including any live fence and complete
   committed closure, then persist authorized recovery intent before
   changing canonical paths. Hold fence during the entire mutation;
   require recovery-specific exclusion for first/no-fence cases. If any
   identity or digest changed, refuse and re-diagnose.
4. Preserve uncertain files in a transaction-specific same-filesystem
   destination. Prefer per-file atomic no-clobber relocation where
   genuinely supported; otherwise durable verified copy then authorized
   source removal with exact digest/identity recheck. Never overwrite
   destination or silently remove an ambiguous source. Journal each
   permitted operation and its digest; fsync data/directory where
   supported. Parent directories created/emptied by incomplete initial
   operations require explicit planned handling; only proven empty
   canonical orphan directories eligible, never recursive deletion.
   No committed source path is eligible. Verify destination bytes match
   original exactly. Maintain enough durable intent to classify crash
   between each relocation and journal update.
5. Re-verify committed closure exactly; ensure strict canonical write
   history can pass without mutation (including any empty orphan identity
   directories); compare all committed bytes, no hidden record changes.
   For proven never-committed initial work, verify expected empty state
   without adopting pending academic data. If ambiguous, block and
   retain all evidence; do not attempt speculative repair.
6. Publish durable completion receipt recording exact scope, actor, plan,
   hashes, actions, preserved location, committed pointer/closure,
   verification and pending derived rebuild. Only then finalize/remove
   the appropriate fence while holding common guard, reconcile journal
   completion, and release guard. Failure after receipt but before
   fence removal is an explicit finalization-pending condition, not
   permission for a second academic commit. A recovery crash must be
   resumable using the same plan and journal; no silent rollback of
   partial recovery and no second unrelated recovery while pending.

Resume under the same guard, verify original plan/actor and observed
source/destination states, account for every move without trusting
journal phase alone. Source exists + destination absent -> pending;
source absent + verified destination -> completed; both present with
exact bytes -> reconcile only if plan/journal proves authorized copy
phase; neither, mismatch, foreign file or changed pointer -> blocked.
Re-authorize if a materially different plan is needed. Receipt and
all preserved artifacts survive retry. Re-run of completed plan is
read-only/idempotent or explicit pending finalization, not a new repair.
No automatic deletion of quarantine; institutional retention and
supported backup policy separate.

Directory fsync on Windows is not established by current implementation.
Do not equate process-kill witnesses to power-loss or storage-controller
durability. Document exact durability guarantees and unsupported
filesystem semantics; fail closed where required guarantees are absent.

## 5. Integration and slices

| Slice | Scope and exit evidence |
|---|---|
| R1-C | Read-only classifier, committed closure and privacy-safe diagnostics, exact delta tests including malformed future and committed corruption; preserve legacy APIs and enumeration semantics until deliberate reader adaptation |
| R1-D | Kernel exclusion prototype + writer integration, live competing processes on Windows/Linux, legacy/unknown lock policy, stale fence and initial intent cases; no recovery moves yet |
| R1-E | Reviewed recovery plan, durable preservation/journal and receipt, exact path containment, strict post-verification; no implicit adoption |
| R1-F | Controlled kill at every journal/relocation/finalization boundary, resumed recovery and repeat plan, first commit, partial write/temp-pointer witnesses; fixed-after tests not baseline-failure assertions |
| R1-G | CLI and teacher-visible diagnosis/review/repair entry, actionable typed blocked/partial messages, no blind retry, no raw data leakage; inventory other locks and explicit owner handoffs |
| R1-H | Real packet generation interruption/reopen/resume, no duplicate academic effects, original and committed bytes verified; installed and host qualification, independent fixed-after audit under #187 |

R1-A opt-in baseline harness remains historical; do not silently change
its expected failure assertions to manufacture a fixed-after pass.
New fixed-after witnesses must explicitly identify source candidate and
test actual storage/recovery behavior. First-commit and partial-write
witnesses may be added before recovery integration, using deterministic
process synchronization. Test active competing writer/recoverer, stale
plan, PID reuse/unknown host, unsupported filesystem, missing/corrupt
committed data, unexpected files/links, changed pointer, preservation
failure, all recovery-interruption stages, no-op/replay, and catalog
rebuild races. Keep existing historical tests and their integrity
semantics unless contract change is deliberately reviewed.

## 6. Decisions requiring review

- Adopt explicit preservation-and-reconcile (not speculative roll-forward)
  as default recovery strategy; no automatic commitment of pending data.
- Support same-host local cooperating writers first; mixed-version,
  unknown-owner and multi-host safety is explicit quiescence or refusal,
  not an assertion that kernel locks protect all clients.
- Keep canonical record schema unchanged; recovery protocol has separate
  version, with explicit compatibility and backup/discovery treatment.
- Require owner authorization for actual repair; ordinary diagnosis
  non-mutating, with easy path to supported review.
- Establish exact initial transaction proof and guard durability
  mechanism in R1-C/D; ambiguous absence of pointer remains blocked.

Review this design before implementing production storage changes.
No code changes, new CI, or release authorization by this document.
