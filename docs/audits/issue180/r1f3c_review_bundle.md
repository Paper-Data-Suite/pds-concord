# R1-F3C — durable pre-admission review handoff

R1-F3B accepted at launcher-completion level, exact
1f55ba248cfc937503a339785e66ff3b574d3bb6 /
3530f41d664a3a5ab472b666df9bab8754a920fb. The supplied transcript
contains Linux 249/249 and both clean reconciliations; Windows full
counts are not visible. Issue comment 7664825187.

F3B requires the exact original reviewed plan and approval to complete a
missing or partial admission. Export these before admission into a
separate, operator-selected existing local directory outside the workspace.
The canonical file is named Concord-Recovery-<token>.review.json and
explicitly declares reviewed_not_admitted. Its nested admission template
is deterministic, not a claim that any admission exists. Export under the
existing kernel guard after revalidating the original plan; exclusive
create, synchronize and verify bytes. No canonical files, phase records
or recovery namespace change. Normal exclusive-write failure semantics
apply; never overwrite an existing file, including a surviving partial
export. Choose another protected directory for a fresh review if needed.

Strict reload validates the external path, filename token, schema,
canonical round trip, plan/approval/workspace binding and full bytes.
The bundle contains metadata and hashes, not student record bodies;
operator attribution and work/record identifiers still require private
local storage. Export is not authentication or proof of current custody.
Before admission or prefix completion, require the exact reviewed bundle
digest, original actor and affirmative renewed exclusive local custody.
Synchronize the retained file and invoke the existing guarded APIs,
which revalidate the live plan or repair proposal. Prefix repair still
requires a separately reviewed proposal digest. No ordinary replay or
gate release is implied. Maintain exclusive local custody of both
the workspace and the external review directory; no network/sync or
power-loss guarantees.

Qualification targets: export/reload/admission, four actual incomplete
recovery process-death states repaired via reconstructed bundle, four
renewed-authorization refusals, five malformed bundle variants,
collision/workspace/guard refusal, copied-workspace rejection, stale
live plan refusal and changed bundle review before prefix repair.
18 new cases, 267 focused total. No hosted CI. Teacher-facing selection,
export location policy and display, later phase prefix repair, owner-only
and legacy transactions, unrelated orphans and arbitrary corruption
remain separate work. No release or merge authorization.
