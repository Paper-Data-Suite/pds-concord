# R1-E1: read-only reviewed plan contract

R1-D3B qualified on exact 2e2ec9272e217b8652f408073ffcdd929af73914
(tree 6553f710a5dec3b299c61137dde147f884b6dee7): Windows 98/104,
six host symlink skips, Debian ext4 104/104. Combined 202 successful
case executions. Issue #180 comment 7573748688.

The new storage_recovery_plan module builds an immutable deterministic
plan from a stable committed closure and matched local versioned owner
and prepared intent. It distinguishes pristine initial prepublication,
verified base, and verified published target. It binds the exact work,
a hash of the absolute state path, transaction token, complete observed
inventory (including filesystem identities, sizes and byte fingerprints),
current identity, actions, and the required authorization/custody flags.
The plan digest covers canonical JSON. No record bodies or raw owner
metadata are serialized. Derived contents are opaque, not read, relocated
or included in the canonical closure. Read-only revalidation rederives
and compares the whole plan. Neither a plan nor a matching digest is
authorization, authentication, or proof of process inactivity.

Scope is deliberately narrow: valid prepared evidence with matching local
owner, no catalog fence, known regular paths, no unrelated material.
Publication attempt with absent pointer, unknown/legacy/foreign fences,
owner-only or missing intent, unrelated orphan files, pointer temporaries,
and uncertain histories are blocked. These remain later reviewed paths,
not silently accepted. No lock is acquired/created by planning. A live
cooperating writer may yield a plan but the future executor must acquire
the kernel guard and revalidate, plus enforce exclusive local custody.
Do not execute any plan on the basis of this module.

Destinations are proposed under state/recovery/<transaction-token>/preserved
with exact source-relative paths. Existing recovery material blocks E1.
Proposed file preservation precedes removal of explicitly enumerated
orphan record directories (deepest first, only if empty). Phase/fence
finalization actions retain their bytes and order; committed files,
guard and shared roots are never proposed for removal. Actual recovery
journal, destination validation, no-clobber preservation, explicit
approval, restart/resume and completion receipts are R1-E2/F. No mutation
path or automatic fence release is introduced.
