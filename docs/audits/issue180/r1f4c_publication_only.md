# R1-F4C — publication-only cleanup interruption

R1-F4B accepted at 9c263c6b3b8c626664706a37c0805a8fbb667da8 /
8fc73935b4854834d2ba0fa0dbfc77467365c5ac. Windows 293/299,
six environmental symlink skips; Debian ext4 299/299.
Issue comment 7680976078.

The writer removes the prepared record first during successful cleanup.
Termination before publication-record removal leaves publication and owner
fences. The surviving publication record is strictly parsed for canonical
encoding, schema, work and owner token, positive revision, and digest
syntax. Its prepared digest cannot be independently verified in the
absence of prepared bytes: it is not reconstructed or treated as proof
of intent. Recovery requires a stable independently verified entire
committed closure, exact current revision and snapshot digest matching
the surviving publication, same-host valid owner and existing guard,
no prepared/catalog fence and no unexplained academic or other paths.
No inference of missing-pointer history, orphan ownership or adoption.

The publication_only plan mode permits exactly two finalize_fence actions
in publication-then-owner order. Preserve both exact byte sequences
through existing guarded admission, preservation, replay and archive.
No academic file or directory removal. Retained reconstruction and
historical verification use the same plan mode. The previous diagnostic
test for controlled cleanup failure now expects publication_only rather
than unknown; it still denies initial prepublication evidence.

Sixteen new cases: two actual process-death witnesses (initial and
advancing commits interrupted after prepared unlink), thirteen negative
witnesses covering identity, target, encoding, corruption and namespace
and one stale approval witness. Existing owner-only witnesses are
retained. Expected 315 focused cases. No hosted CI, merge or release.
Repeated initial interruption after archive, legacy fences, unknown
orphans and teacher-facing integration remain outstanding. No hostile
namespace, remote storage or power-loss guarantees.
