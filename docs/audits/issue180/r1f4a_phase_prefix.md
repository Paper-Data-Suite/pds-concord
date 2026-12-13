# R1-F4A — later-phase exact-prefix receipt completion

R1-F3C1 accepted at 9035ead4db3d290f42383b87ac32f0df5bd756d4 /
3d9c3101f8e4f013f6a366e654eb9115f86cbc8a. Windows 265/271, six
environmental skips; Debian ext4 271/271. Issue comment 7674851146.
The readiness marker correction and prior failing witness passed.

Extend the explicit reviewed prefix repair to execution.started.json,
preservation.json, completion.json and finalization.json. Require a
complete exact retained admission, a single incomplete artifact, the
exact expected canonical receipt prefix, and matching file identity.
The private restart observer may account for that one record as the
candidate completed phase, but must validate all actual prerequisites
and reject later records, unrelated bytes or a second partial artifact.
In particular a partial start cannot coexist with preservation content;
partial preservation requires all reviewed copies and academic removals;
partial completion cannot coexist with any original fence removal;
partial finalization requires all fences removed. Full committed closure
and reconciled history remain required. No ordinary restart/replay
exception for incomplete files. The repair remains explicit, guarded,
digest-bound and append-only; it does not remove sources or fences or
release the active namespace. Separate ordinary replay finishes recovery.

Thirteen new cases: four actual receipt-prefix process deaths, four
nonprefix refusals, four invalid phase prerequisites, and a controlled
second suffix interruption requiring a fresh review. Verify exact
remaining evidence, committed bytes, write gate and subsequent commit.
284 focused cases expected. No hosted CI, merge or release.

Owner-only, legacy, unrelated orphan and repeated initial interruption
after archived recovery are separate remaining work. Arbitrary corrupted
or ambiguous evidence stays blocked. No power-loss or remote guarantee.
