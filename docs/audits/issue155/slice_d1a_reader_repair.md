# #155 D1a — Standards-context read repair

Owner local execution of `db7c9b39160630975bf611f350998504f137a46d` (tree `2709994fa1e8a887a0e3c6673c6d546ade7afa6e`) failed
after 161.02 s. All earlier connected stages and source Detailed Review
commit/native graph checks completed before current_artifact_review
raised ConcordStorageValidationError: standards_library is required
for this Activity. The ordinary View current Review menu calls this
same reader. Source inspection identified the same omitted canonical
Standards input in the other two Review and four Moderation readers.
Their failure is inferred from source, not seven independent failures.

Reuse the existing Artifact graph reader's canonical Core Standards
resolution in those seven read paths. Preserve explicit Standards input
where supported, missing-library refusal for Standards-dependent
Activities, and evidence-only behavior. No mutation paths, storage
validation, record schema or Core API are altered.

New focused service-seeded regression covers seven readers in mixed,
standards-based and evidence-only Activities, missing-library refusal,
explicit override compatibility and unchanged workspace bytes. The
seeded observation fixture is not a menu witness. The original connected
test remains unchanged. No acceptance until focused and connected
qualification complete and exact-head CI qualifies.
