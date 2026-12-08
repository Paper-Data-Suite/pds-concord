# R1-C — read-only recovery observations

Candidate implementation; execution pending. Approved R1-B design and
owner acceptance are recorded in #180. New API:
`concord.storage_recovery_diagnostics.inspect_recovery_state(root, work,
standards_library=...)`.

The observation proves the exact committed pointer-selected chain and all
historically referenced record revisions using existing structural/domain
validators, and fingerprints recognized files without interpreting future
files as canonical. It classifies malformed future files as unpublished
only after the full committed closure is verified. Existing strict
enumeration and write checks are intentionally unchanged. Missing pointer
with any observed material remains ambiguous; no initial-transaction proof
yet. Legacy/malformed/present locks are owner-unknown, not stale. No
kernel guard, journal, repair or recovery authorization exists in this
slice. A double observation detects observed changes; it cannot prove
an exclusive snapshot or absence of intervening mutations. Mutation-time
validation under R1-D/E exclusion is mandatory. Unknown paths are opaque;
derived directory contents excluded (catalog is not canonical). No raw
record bodies or exception messages returned. Path metadata remains
workspace-private. Windows reparse/link detection is conservative;
concurrent malicious path substitution and remote filesystem semantics
are not established by this read-only observation.

Qualification: Ruff, mypy (production), focused
`tests/test_issue180_recovery_diagnostics.py` and existing
`tests/test_storage.py tests/test_storage_contracts.py`.
Tests include historical committed closure, malformed and complete
future snapshots, stale/unknown fences, partial record, temp pointer,
missing pointer, corrupted current/historical records, unknown subtrees,
observed race and missing Standards context. Planted-state tests are
not new process-kill witnesses. R1-A1 preserved raw workspaces are still
external baseline evidence. No hosted CI initiated at this slice.
