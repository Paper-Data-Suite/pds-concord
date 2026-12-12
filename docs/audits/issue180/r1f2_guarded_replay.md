# R1-F2 — guarded replay of an exact admitted recovery

R1-F1A accepted at 8ebe57561dd2e83475601c10d06a7ad5ac04d9ba /
f129bf8e2238f290d43e2800bea40fdd6323fbde; Windows 181/187,
six symlink skips; Debian ext4 187/187, 323 deprecation warnings.
See #180 comment 7661824201. Replace both multi-argument relative_to calls
with a single composed PurePosixPath for Python 3.14 compatibility.

The new replay API requires the original reviewed plan and approval,
reacquires the existing common guard, and runs strict restart assessment
before mutation. Reuse only exact verified existing records/copies;
synchronize them again without truncation. Complete missing copies by
exclusive create; validate all before any source removal. Remove only
outstanding reviewed academic files and empty directories in plan order.
Reassess and validate strict write history; persist or verify preservation,
completion and finalization records. Remove only outstanding reviewed
fences in order. Synchronize directory changes where supported, reverify
the journal tree and atomically archive without replacement. An already
archived unchanged recovery-time state returns the identical receipt
without mutation. Any failure after beginning replay retains evidence;
no rollback, overwrite, or automatic partial-byte deletion. Both the
original and replay path use the same phase record format.

Qualification targets: resume thirteen actual advancing-process deaths
with valid evidence, refuse four actual incomplete admission/copy states,
initial directory-removal crash, published-state replay, four controlled
second interruptions, contention and changed approval. All use synthetic
work. No new authorization from journal reconstruction, historical replay
after later commits, or repair of malformed partial copies/admissions yet.
Operator must independently re-attest custody; no power-loss or remote
filesystem guarantee. F3 remains responsible for restart reconstruction,
historical receipt lookup and broader actual replay interruption witnesses.

Expected 24 new cases; 211 focused cases total. No hosted CI.
