# R1-D1 — standalone local kernel exclusion prototype

R1-C1 accepted at 9329390b9a0d9b9cf871a2b0ca86f73a328fe2a7,
tree b5f22b777ce11a9c615b421f33ff420bb45c29ac, Windows source:
Ruff PASS, mypy PASS (239 files), 62/67 passed, 5 host symlink skips.
See #180 comment 7504941082. No recovery was authorized.

## Proposed primitive

New internal module `concord/storage_recovery_guard.py`, with
`exclusive_local_guard(path)`. Stable, empty, non-inheritable regular
file; nonblocking Windows byte-range lock or Linux flock; leave the
file in place, never truncate or unlink it. Refuse unknown paths,
links/reparse points, missing parent, unsupported OS and nonempty file.
File identity checked before/after acquisition; no claim of adversarial
namespace-race resistance. Guard acquisition failure is fail-closed.
Normal close and process termination release the OS handle; mere guard
file presence has no liveness meaning. Legacy write.lock remains
unchanged and separate.

This primitive is deliberately **not connected** to canonical commits,
catalogs or recovery yet. The tests exercise disposable paths rather
than actual work state. Neither a free guard nor a process age/PID
establishes legacy or remote writer inactivity. The caller must
establish local filesystem suitability and exclusive workspace custody
before eventual integration. SMB/NFS/cloud sync, hostile replacement,
Windows directory fsync, and power-loss durability are NOT_RUN or
outside this local-cooperation protocol. No implication of distributed
locking.

## Witnesses and next gate

Ruff, mypy, and `tests/test_issue180_recovery_guard.py`: nested and
thread exclusion, independent guards, exception cleanup, actual
subprocess contention and verified forced death (using R1-A1's
writer/launcher identity helper), subsequent acquisition of the
same inode, missing parent, nonempty file, directory, hard link, symlink,
relative path. Test skips are explicit environmental limitations.

Run in existing Windows development environment and native Linux
environment with an exact clean checkout and admitted Core; record
host, interpreter, Core and filesystem. Windows WSL /mnt/c does not
substitute for native Linux filesystem. R1-D2 integration only after
both supported kernel primitives qualify. Remaining: exact work-scoped
guard path, shared writer and recovery acquisition order, legacy
fence/unknown-owner policy, durable intent, catalog ordering,
pending journal checks, actual canonical writer-vs-writer/recoverer
competition and compatibility. No existing behavior changed.
