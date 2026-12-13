# R1-F4B — narrowly scoped owner-only fence recovery

R1-F4A accepted at 189ad7b021773bd7b1256c794be2e7ecbb3be8d3 /
4203e060cf8f2643592eafb76724a5e7baab82d3. Windows 278/284,
six symlink skips; Linux 284/284. Issue comment 7675562546.

An owner-only canonical fence can survive a process death before the
prepared intent is written, or after both transaction phase files have
been removed following a successful commit. Require stable observation,
valid schema-2 owner for the same work and local host, existing guard,
no prepared/publication evidence, no catalog fence, and either a
verified complete committed closure with no unexplained files or
directories, or an empty academic namespace containing infrastructure
only. The latter does not prove any prior history or authorize adoption
of data. Never treat an owner token or PID as evidence of liveness or
ownership of an orphan. In both cases the sole approved action is
preserve the exact write.lock and remove it during normal finalization.

Add owner_only plan mode to existing canonical serialization, replay,
and retained-admission decoding, with scope limited to that single fence.
No new storage mutation path. Existing guarded admission, verified copy,
strict history, receipt, finalization and archive remain the authority.
Legacy/foreign locks, missing guard, incomplete publication evidence,
unexplained material, damaged pointer and catalog fences remain blocked.

Four actual writer deaths: initial and advancing before prepared, initial
and advancing after both phase files removed. Exercise fresh recovery
and retained replay, historical receipt, restored write and catalog
availability, and byte preservation. Nine negative namespace cases
plus stale review and guard contention. 15 added, 299 focused expected.

Publication-only cleanup interruption, legacy fences, repeated initial
interruption after a prior archive, unexplained orphans and arbitrary
corruption remain separate. No power-loss or remote filesystem claim,
hosted CI, merge or release.
