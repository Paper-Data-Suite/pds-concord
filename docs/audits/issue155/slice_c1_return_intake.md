# #155 C1 — real digital return intake and shared routing

Prior B4 candidate `71191b3eb2743fd15a4ed82dd3cc77c795fd58c4`, tree `d8254007374eb2d72bb9d00b24ff89dc3d86dde4`: owner reports one
connected test PASS, 56.50 s call and 57.45 s total, clean status.
B4 CI 47243886614 was queued and B3 CI 47242812229 was in progress
when this batch began.

This extension uses actual generated PDFs from both Activities. It
rasterizes Cluster 1's two pages per class, adds distinguishable small
synthetic marks away from QR headers and saves one physical-page PNG
per logical page. It never creates replacement PDS2 payloads. Ordinary
Collect -> shared Scan Routing -> Custom Path invokes the real production
ZXing pixel decoder, Core retain-source and module-dispatch APIs, and
Concord routing handler. Cancellation is checked against the complete
workspace tree.

Page 2 of the source arrives before page 1 from the target's Collect
context; only the owning source class may change. A second shared batch
completes both two-page Artifacts and includes a synthetic missing-QR
image. Exact graph deltas, retained bytes, digests, logical page binding,
route identity, physical page number, partial/complete return lifecycle
and persisted failure metadata are independently checked. Existing
attribution proposals, review, moderation and scoring remain unchanged.
All original input files and generated PDFs remain unmodified.

This candidate is unexecuted at authoring. Digital rasterization and
marking are fixture preparation, not physical print/scan evidence.
Real assembly, duplicate/replacement occurrence selection, ambiguous
routes, attribution confirmation, actual process restart and installed
acceptance remain outstanding. Re-intake is not asserted to be idempotent:
Core retention represents individual intake events; exact dispatch replay
requires the same retained occurrence. No production runtime changes.
