# R1-D3A — catalog coordination

R1-D2 qualified at 82a4a8e2540536f163832742e1419ac64e6cb44a,
tree 75609e1b67e4453df3b20a5bb8426bd2a6280b5b, Windows 77/83
(6 environment symlink skips), WSL2 Debian ext4 83/83, all 83
distinct tests witnessed. See #180 comment 7534455338.

Catalog rebuild now acquires the same persistent local guard as
canonical commit, before acquiring catalog.lock or creating derived
outputs. A present canonical write fence blocks rebuild. A stale catalog
fence blocks rebuild but not canonical commits: SQLite is derived, and
its verified query detects staleness. Neither fence is automatically
cleared. New rebuild checks strict write-history invariants before
indexing, so well-formed orphan snapshots are not promoted into the
catalog. Existing read-only catalog queries remain nonmutating and
do not install/acquire the guard. Existing inventory comparison and
atomic install are retained; this is not a claim of snapshot isolation
for all read queries.

Acquisition order: shared canonical.guard, then operation-specific
durable fence, then work, verification, fence cleanup, guard release.
No nested acquisition of the guard by the private catalog build helper.
Cooperating processes only. Legacy binaries and remote/sync writers
are not governed by this protocol. Future recovery must establish
catalog quiescence, not remove a legacy catalog fence blindly.

Six new cases: occupied guard refusal without mutation; unknown write
fence refusal; well-formed orphan not indexed; legacy catalog fence
preserved while canonical writer advances; actual child canonical
writer versus catalog rebuild and actual child catalog rebuild versus
canonical commit, including forced death and guard reacquisition.
Retain original interrupted synthetic bytes. Both Windows and Linux
qualification pending. No journal, ownership metadata, first-commit
proof, recovery mutation or release authorization. No hosted CI
initiated. R1-D3B versioned ownership/intent follows qualification.
