# R1-I-B2a — reviewed pointer temporary-file preservation

Parent: R1-I-B1 accepted 127fcf91ec17cf246b3ef6e8d1a8293709bad85c.
Residual findings: R8-1 / R8-11 (A156-01 / A156-18).

A verified authoritative pointer and complete committed closure positively
exclude recognized root-level .current.json.<writer-name>.tmp files from
canonical history. Contents may be complete, partial, malformed or unrelated.
They are not used to infer a writer, to select a revision, or to publish a
pointer. Exact name, regular singly linked object, stable inventory and
committed closure are required. Preserve raw bytes by the existing external
review, guarded admission, all-copies-before-unlink, finalization and replay
protocol. Unknown names, linked objects, unproven academic orphans, unverified
committed history and unproven fences remain blocked. No automatic removal.

Existing verified transaction recovery modes include these separately reviewed
noncanonical files without attributing them to the interrupted writer. A new
pointer_cleanup plan handles verified healthy work with no transaction evidence,
under the existing guard and active recovery namespace gate. Its deterministic
token binds the workspace and exact observed objects; it has no original fence
to clear. Legacy journal records remain unchanged. New plan mode and action scope
are decoded and validated explicitly, including historical receipt and prefix
repair. The menu distinguishes leftover files from an interrupted save.

First creation after attempted publication with absent authoritative pointer
remains blocked, even with an apparently complete temp and intent. The frozen
protocol cannot distinguish never-published state from later pointer loss with
sufficient authority. B2b / R1-I-D must establish a separately justified,
supported endpoint; this slice does not close that residual or waive it.

Qualification: actual child termination at production os.replace after temp
write/flush/fsync/close (existing + initial); exact archived bytes, unchanged
committed closure, later commit/no-op/catalog; healthy cleanup repeat, other
verified phases, unsafe/malformed/linked negatives, stale approval/guard
refusals, actual interruption of recovery and exported prefix repair. Run on
native NTFS and ext4 with authenticated Core 0.6.7; synthetic-only. No installed
qualification or independent corrective review yet. No schema or transaction
writer change, no speculative roll-forward, no real classroom files.
