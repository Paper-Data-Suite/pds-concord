# R1-D3B — versioned transaction evidence

R1-D3A1 accepted, Windows 83/89 (six environment symlink skips), Debian
ext4 89/89, exact 313a0ac244dbafe270b7f0653c383ef827ce5bd1 /
62e5c6bf69177312154b0210027a011f65b7ec7c; #180 comment 7537705990.

New schema-2 owner fences retain the existing paths/exclusive-create
protocol. Owner binds work, purpose, protocol, random transaction token,
host, PID and creation time (not process-start time). None of these
metadata fields proves liveness, authentication or staleness.

Under the existing guard/fence, after validation and before canonical
writes, persist transaction.prepared.json with base revision and hashes
(or initial zero base), pristine namespace observation and exact planned
canonical paths. Persist transaction.publication.json with token,
prepared-byte hash and target snapshot identity before calling _publish.
Neither record stores academic bodies. Both are exclusive-created and
synchronized via the existing storage helper. On normal completion
remove prepared evidence first, then publication evidence, then fence.
On uncertain controlled failure after preparation preserve evidence and
fence; partial-success reporting includes surviving evidence. A pending
phase file blocks writers and catalog rebuilds even without a fence.
Read-only observation recognizes the phase files and token binding;
legacy/malformed/unknown metadata remains unknown. No liveness probing.

A pristine zero-base prepared phase without any publication-attempt
record and with observed namespace bounded by prepared paths provides
initial prepublication evidence, not recovery authorization. The
closure remains ambiguous_initial; exclusive custody, identity and
full inventory verification are still mandatory. A publication
attempt (even before actual pointer replace), missing evidence,
foreign paths, ambiguous or malformed state must not be treated as
proof of never-committed work. No claim against deletion/tampering,
legacy or remote clients, power loss or noncooperating writes. No
journaled reconciliation or phase-file clearing API yet. Planned path
list binds names, not authorization to delete or expected file bytes;
reviewed plan must fingerprint observed bytes and revalidate them.

Actual child witnesses at prepared/marker/publication-attempt/published
boundaries, synthetic lost pointer, foreign paths, mismatched tokens,
malformed publication records, success/no-op cleanup, controlled failure
retention, pending evidence without fence, metadata validation and
finalization interruption. Existing file-fsync faults target the marker
specifically instead of counting fsync calls; D2's diagnostic copy now
tests that removal of the compatibility fence alone cannot bypass pending
intent. Original accepted D2 receipts remain unchanged. Qualification
pending on Windows/Linux; no hosted CI dispatched.
