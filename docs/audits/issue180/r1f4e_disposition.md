# R1-F4E — disposition of unproven recovery evidence

R1-F4D accepted at ee31279827d2f373aa3a7659f49bb660efc34c13 /
e9e0245f66f47e86c8e2640b2f4fba308faeafb5; Windows 320/326 (six
environmental symlink skips), Debian ext4 326/326. Issue comment 7682587972.

The approved R1-B design requires preserving unknown/conflicted state and
refusing unsupported automatic action. Legacy clients do not honor the
kernel guard or recovery journal. A PID, timestamp, free guard or valid
future snapshot does not establish safe transaction provenance. This
slice deliberately does not create a generic cleanup or quarantine API.
Legacy/foreign/malformed fences, unexplained future paths, pointer
temporaries without proven ownership, catalog fences, missing guard,
unverified committed history and ambiguous initial state remain blocked
pending supported operator evidence. A valid current graph does not
prove full committed history or authorize disposal of extra files.
Do not reconstruct a pointer from the highest revision, clear fences by
age, traverse unknown objects or adopt uncommitted records. Backup review
is an escalation, not an implemented restore mechanism.

Add a read-only disposition service for the teacher-facing integration:
no interruption observed (not a health or availability guarantee), review
a newly constructible exact plan, review a retained restart, review an
exact prefix repair, seek the original external bundle if admission cannot
be reconstructed, supply missing Standards context, retry changed
observation, or escalate to an operator. A fresh plan must match the
observed inventory; repeat the public observation before returning.
Pending journal handling uses existing strict retained/repair checks.
No acquisition of locks, writes, source removal or new authorization.
Return stable guidance, not arbitrary exception bodies; the underlying
local metadata still contains work and record identifiers and must be
handled privately. No public diagnostic upload. Mutation must independently
revalidate under guard through the existing reviewed APIs.

23 added cases: two no-interruption cases, two fresh plan cases, twelve
unsupported-state refusals, one retained review, three pending-prefix or
bundle dispositions, one unknown pending artifact, one observation-change
refusal and one Standards context case. Expected 349 focused cases.

R1-G will expose this service through the teacher workflow and connect
the explicit review, bundle, authorization and recovery APIs. R1-H
integrated physical/installed and packet-operation qualification follows.
No hosted CI, merge, release, remote coordination or power-loss guarantee.
