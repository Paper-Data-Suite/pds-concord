# R1-I-B1 — ordinary storage containment

R8-9 was reproduced on the frozen R1-H candidate on Windows: records,
snapshots and derived directory junctions redirected successful writes.
R1-I-A evidence: issue #180 comment 7755176125.

This slice rejects lexical link/reparse ancestry before Core root resolution,
before ordinary canonical guard/fence creation and catalog build, and again
under the canonical guard. The existing canonical file read/write checks
also recognize reparse points. Preflight traverses only records and
snapshots without following redirected objects; it does not reinterpret
recovery archives or temporary-pointer policy. The catalog checks its
destination before creation and replacement. No transaction-format,
recovery authorization, pointer authority or replay changes.

Tests redirect workspace, class, work, state, records, snapshots, derived,
locks and nested record revision directories to separately retained
synthetic sentinels (actual Windows junctions, Linux directory symlinks).
Both ordinary mutations must refuse and leave complete lexical inventories
unchanged; a fresh-work probe proves rejection precedes guard creation.
No student data. Native qualification pending. No claim of resistance to
hostile concurrent namespace replacement, distributed custody, or every
possible reparse tag; supported local cooperating processes remain required.
Root aliases and reparse-tagged storage paths now refuse rather than silently
normalize/follow them. R8-1, R8-11 and other residual recovery paths remain open.
