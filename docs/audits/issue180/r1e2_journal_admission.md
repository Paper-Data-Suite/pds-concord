# R1-E2 — Explicit approval and durable journal admission

R1-E1 accepted at 8481555ca313727dfef81d538e67b1a9209e18e0 /
5689210c0f8a7db305de939e6179b6c00fd3d627; Windows 113/119,
six host symlink skips; Debian ext4 119/119. #180 comment 7574330031.

The new admission API requires an immutable reviewed plan, matching SHA-256,
explicit approval, a printable attributed actor and affirmative exclusive
local custody attestation. NTFS on Windows and ext4 on Linux are the initial
attested filesystem scope. These fields do not authenticate the operator or
independently certify filesystem suitability, local custody, or absence of
legacy/remote/sync writers. The caller must establish those preconditions.

Acquire the existing common guard without creating a replacement, rederive
the plan under exclusion and compare exact canonical bytes. Refuse stale or
changed plans before creating a recovery namespace. After validation,
exclusively create state/recovery and its transaction-token child, sync
directories where supported, exclusive-write and verify admission.json.
The immutable journal contains exact plan and digest, operator attribution,
custody/filesystem attestation and admitted_pending status. No academic
record bodies are serialized. No ACL guarantee on Windows or power-loss
guarantee. Preserve uncertain admission artifacts; no rollback or overwrite.

Canonical commits and catalog rebuilds now refuse ANY recovery namespace,
including an empty directory, malformed file or incomplete admission.
Read-only diagnosis reports recovery.journal_pending, retains unknown
classification and does not traverse it. This is deliberately conservative:
completed journal interpretation, replay, and subsequent admission after a
completed recovery are NOT implemented in E2. No preservation destination,
canonical file relocation, directory removal, fence cleanup, completion
receipt or automatic repair is introduced. Normal reads remain available
subject to existing strict read validation. Recovery must later coordinate
with legacy clients under exclusive local custody.

Qualification: explicit approval and custody, actor/digest/filesystem
validation, live guard contention, stale plan and missing guard refusal,
exact admission bytes, repeat refusal, write/catalog gate even if old
phase/fence files are absent, partial directory/file admission, read-only
diagnosis. Windows/Linux source execution pending; no hosted CI.
