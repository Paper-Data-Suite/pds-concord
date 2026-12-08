# R1-D2 — canonical writer integration

R1-D1 qualified on exact 086ed69482f5a51d76cb5bbdaaf5901bcbc0ec56
(tree 6d58929f9f9ec2df747f9dd1359f5b798312f0a2): Windows 24/26
(2 environmental symlink skips), WSL2 Debian ext4 26/26; all 26
distinct cases witnessed; both real child termination tests passed.
See #180 comment 7505277325.

This slice adds a persistent `state/.locks/canonical.guard` to
ordinary canonical commits. It is held throughout the existing
exclusive-create write.lock lifecycle including final verification
and cleanup. No record/snapshot format changes; no adoption or removal
of orphan records; no automatic clearing of legacy or interrupted
fences. The existing canonical writer body is moved into a private
under-guard helper, not redesigned. Existing errors and immutable
history checks remain. Guard release after a successful operation is
reported as partial success if an OSError arises.

Guard installation is a one-time infrastructure delta on first
attempt to write a work, including a first rejected commit, not a
canonical academic change. It must never be unlinked/recreated by
ordinary writers. Reads do not install it. Recovery inspection recognizes
a regular empty singly linked guard by metadata (no reading of a Windows
locked range); presence is not proof of ownership or liveness. Existing
catalog source inventory excludes .locks. Older binaries ignore the
kernel guard: the legacy exclusive-create fence remains mandatory.
The guard supports Windows/Linux local cooperating processes; unsupported
platforms fail closed. No new distributed locking guarantee. Filesystem
suitability/custody for actual recovery must be verified separately;
this integration does not certify remote/cloud filesystem semantics.

Focused qualification on both previously qualified hosts:
`tests/test_issue180_canonical_guard.py`,
`tests/test_issue180_recovery_guard.py`,
`tests/test_issue180_recovery_diagnostics.py`,
`tests/test_storage.py`, `tests/test_storage_contracts.py`.
Actual child writer before/after pointer publication, second canonical
writer conflict and unchanged bytes, post-kill guard availability,
durable fence refusal, separate synthetic diagnostic copy after known
death, historical graph integrity and no-op. No recovery is implemented.
Baseline R1-A opt-in witness remains historical; do not rerun against
changed runtime. Catalog coordination, versioned transaction/owner
intent, first-commit proof and pending recovery-journal gating remain
R1-D3/E. Broad workflow/installed qualifications remain outstanding.
Execution pending; no new hosted CI.
