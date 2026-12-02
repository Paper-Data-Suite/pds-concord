# Changelog

All notable changes to this project will be documented in this file.

## Unreleased

- #153: adopt released Core 0.6.7 shared headers and Notes & Tasks at two
  explicitly eligible choice boundaries, with genuine 0.6.6 fallback;
  improve local navigation, clearing, conflict recovery, classroom dates
  and technical-details disclosure. Preserve existing academic authority.
- #153: qualify both official Core releases across 16 OS/Python CI lanes
  and retain the historical Core 0.6.6 installed acceptance contracts.
- #154: reconcile release history, supported-version policy and active
  verification instructions without changing the package version or
  dependency range.

Other post-v0.3.4 development work is tracked in
[the teacher-first reliability umbrella](https://github.com/Paper-Data-Suite/pds-concord/issues/139);
the unreleased release summary is not yet exhaustive.

## 0.3.4 - 2026-10-19 (UTC publication)

### Fixed

- #136: teacher-menu standards context on mixed and standards-backed Activities.
- Normalize student-feedback combined-PDF metadata for deterministic output.

### Added

- #136: immutable class-scoped saved groupings, reviewed reuse through fresh Activity GroupPlans,
  explicit operational Group Session snapshots, teacher menu and CLI, and optional CSV interchange.
- #136: synthetic six-group/29-student acceptance; group-versus-individual scoring and
  Core academic-result publication/neutral reader invariants.

### Compatibility

- Requires Core v0.6.6 or later within the supported `pds-core>=0.6.6,<0.7` range.


Published from `68ddd804d2733fa900ee396ac7a2ba6bd98aa819` (PR #137).
See the [official release](https://github.com/Paper-Data-Suite/pds-concord/releases/tag/v0.3.4).

## 0.3.3 - 2026-10-17 (UTC publication)

### Changed

- #134: teacher-readable, disambiguated choices and chronology for
  routed scans, historical Artifact assemblies, Reviews, Scores, Packets
  and publication history, preserving exact evidence identity.
- Use released Core 0.6.6 viewer-safe Windows opening for deep local paths;
  report launch requests truthfully rather than claiming display.
- Preserve the public academic-result manifest and reader v1 contracts,
  immutable evidence, authorization and native workspace compatibility.

### Compatibility

- Requires `pds-core>=0.6.6,<0.7`; Python 3.11–3.14 covered by CI.
- Physical Windows PDF, deep HTML and folder opening is reported in the
  published release; this is not a general physical classroom qualification.

Published from `6472215e43a740d195257ecbe6b099b2d0648df5` (PR #135).
See the [official release](https://github.com/Paper-Data-Suite/pds-concord/releases/tag/v0.3.3).

## 0.3.2 - 2026-10-10

### Changed

- Issue #132 upgrades the required ZXing-C++ Python binding to
  `zxing-cpp>=3.1.1,<4`, allowing a shared installation with ScoreForm
  v0.13.0's optional QR recovery backend.
- Concord's existing `read_barcodes(image)` scan decoder and retain-first
  PDS2 routing contracts remain unchanged; real image/PDF and cross-module
  decoding are qualified under ZXing-C++ 3.1.1.


## 0.3.1 - 2026-10-09

### Added

- Issue #129 corrects Core Standards identity handling across native state,
  manifest generation, publication, public reading, analysis, and reporting,
  preserving punctuation-bearing durable `standard_id` / `profile_id` values
  while keeping `code`, `short_name`, and Profile title presentation-only.
- Concord now requires `pds-core>=0.6.5,<0.7` and advertises
  `concord_academic_result_reader_v1` for
  `concord_academic_result_manifest_v1` through Core
  `PublicationReaderSupport`; downstream compatibility is keyed to the stable
  reader/data contract rather than an exact Concord package version.
- v0.3.1 release qualification authenticates the exact released Core 0.6.5
  wheel, repins the active installed-smoke matrix, and includes an isolated
  noneditable Standards -> publication -> public-reader acceptance path.


- Issue #114 adds immutable share-safe `StudentFeedbackProjection` output from current Core-student Score lineage heads, preserving exact native values and non-score dispositions while excluding teacher-local rationale, evidence, history, technical IDs, Grade/proficiency inference, and non-student target fan-out.
- Issue #114 adds zero-write whole-roster/selected review, explicit `PREPARE AVAILABLE ONLY` handling for incomplete all-roster requests, literal `PREPARE` execution, #124-bounded individual feedback filenames, `Print All Feedback.pdf`, static `Feedback Index.html`, and versioned `concord_feedback_distribution_v1` integrity metadata.
- Issue #114 hardens explicit external distribution destinations with staging verification, path/reparse containment, atomic no-replace final promotion, exact conflict detection, and historical exact-package reuse without rewriting bytes or consulting advanced source state.
- Issue #114 integrates the local package under Activity Share and adds `concord feedback distribution-preview|distribution-prepare|distribution-verify`, verified Core local-open behavior, and final isolated candidate-wheel qualification against authenticated Core 0.6.4 under `python -I` without raising the declared Core dependency floor.

- Issue #110 makes one Packet generation the first-class render/reprint runtime unit, using one exact Activity snapshot, shared exact immutable Template/layout dependencies, stable target ordering, and one bounded canonical lifecycle reconciliation rather than reconstructing per-target render context.
- Issue #110 adds teacher-readable complete-generation selection with reviewed-snapshot currentness, literal `RENDER` for eligible first/incomplete rendering and literal `REPRINT` for fully generated sets, while keeping route recovery and planned/failed/cancelled targets explicit.
- Issue #110 structural qualification locks the 1, 10, and 30 target cases to one full Activity graph materialization, one current-pointer check, and one canonical lifecycle commit, with real standalone-versus-generation PDF/hash/route parity and no replacement route allocation.

- Issue #109 replaces machine-ID transcription in teacher-friendly Routing Review with teacher-readable failure selection and exact existing Concord destination picking, using known-Activity binding or Class -> Activity -> page browsing and explicit `DEFER` / `RESOLVE` confirmation.
- Issue #109 candidate discovery now projects from one exact current Activity graph, authenticates every selectable page through its existing immutable Core route registration and shared Concord target validation, preserves Packet target / Artifact Author / Artifact Subject distinctions, and keeps `human_fallback` display-only.
- Issue #109 recovery qualification locks zero-write browsing, stale-resolution protection, retained-source fail-closed checks, exact ScanReference replay, destination-currentness validation, and byte-for-byte route-registration immutability with no route creation or repair.
- Issue #109 final installed qualification authenticates released Core 0.6.4, installs the candidate Concord wheel in isolation, runs `pip check` and `python -I`, and proves unbound/bound teacher routing, exact RESOLVE dispatch, replay, stale-state protection, package content, and installed menu reachability without raising the declared Core dependency floor.

- Issue #123 final qualification adds isolated candidate-wheel acceptance against the authenticated released Core 0.6.4 wheel, covering all five Score target kinds, correction history, Standards lookup, JSON/CSV/PDF output, long-label path safety, provider health, and canonical/publication nonmutation under `python -I`.
- Issue #123 adds immutable teacher-facing Activity Score Analysis over one exact verified Activity snapshot, with current Score lineage heads as the default population, explicit Score History, distinct target kinds, exact Criterion/Scale-revision distributions, non-score disposition counts, and Standards / Criterion grouping without Grade or proficiency inference.
- Issue #123 local reporting adds privacy-minimized Activity Analysis and teacher-local Target Detail exports in deterministic JSON, CSV, and paginated PDF formats, all consuming the same derived numerator/denominator/percentage semantics.
- Score Analysis export now follows a deliberate prepare/preview/literal `GENERATE` workflow with bounded #124 `cgo_<24hex>` report-package identity, fixed leaves, create-or-verify/reuse behavior, and no silent overwrite or automatic publication.
- Issue #123 source acceptance documents the report/privacy/publication boundaries and locks long-label-independent canonical identity, fixed leaves, shared generated-path policy, link-like output rejection, and the absence of a second filename sanitizer.

- Issue #124 establishes bounded, domain-separated Concord-generated output names and applies them prospectively to new Packet-rendered PDFs while preserving stored historical Packet output paths exactly for reprint/open compatibility.
- Packet rendering now constrains output specifically beneath `rendered/packets/`; existing Packet identities, routes, output metadata, and workspace files are not renamed or migrated.
- Issue #124 path-pressure qualification now exercises real Packet PDF rendering, returned-Artifact assembly, and immutable Academic Result Manifest writes from a deliberately deep workspace root, including each surface's existing staging/replay behavior.
- Issue #124 installed qualification now authenticates the exact released Core 0.6.4 wheel, proves fresh bounded retained-source provenance plus historical Core 0.6 retained-path compatibility, and requires the generated-path helper in candidate packages without raising Concord's declared Core dependency floor.
- Issue #124 now also defines a bounded human-readable output filename contract: a 56-byte sanitized visible stem plus an opaque 10-hex canonical-identity disambiguator, with a 79-byte total filename budget for future teacher-facing report and feedback exports without exposing routine raw IDs.

- Issue #108 streamlines explicit routine Artifact scoring from one exact
  reviewed Artifact, preserving native evidence identity while replacing
  manual machine-ID reconstruction with explicit target, Criterion, Scale,
  value, Subject-context, Session, and final `SCORE` decisions.
- Routine scoring now supports canonical reload between sequential Scores,
  deterministic navigation to another current `concord_score_ready`
  Artifact, and Advanced Score escape without creating a completion matrix,
  persistent queue/cursor, implicit Moderation, or parallel current Score
  heads for the same target + Criterion.
- Issue #108 qualification adds stable public workflow exports, package
  content enforcement, import-cycle regression coverage, and isolated
  installed-wheel acceptance against released Core 0.6.3 using `pip check`
  and `python -I`.

- Issue #107 streamlines routine first Artifact Review with explicit
  ready/qualified Quick Review bundles, same-selection returned-evidence opening,
  internally generated Review IDs, and deterministic Review next while preserving
  Detailed Review, correction history, attribution, Moderation, and Score
  boundaries.

- Issue #106 adds exception-focused **Review attribution** in Collect, allowing
  current straightforward Artifact Authors and Subjects to be confirmed together
  with one reviewed `CONFIRM`, or as an explicit paginated subset, while keeping
  disputed/unresolved/correction cases in individual review.
- Homogeneous Core-student multi-Author and multi-Subject creation now generates
  association IDs internally, validates every selected student and shared semantic
  context first, and publishes the reviewed batch in one atomic canonical commit;
  Advanced attribution tools retain the complete heterogeneous workflows.
- Issue #106 qualification proves the 20-Artifact / 40-relationship case uses one
  full-state load and one commit, preserves recorder-for-Group and roster authority,
  and adds isolated installed-wheel teacher-flow acceptance against Core 0.6.3.

- Issue #105 adds read-only opening of exact existing returned-Artifact evidence
  from Collect, Review, and Score through the operating system's default PDF
  application, without implicit assembly, Review, Moderation, Score, or view state.
- Exact occurrence selection, retained-source custody, assembly manifest/PDF
  integrity, and selection-to-open snapshot currentness all fail closed before
  the Core local-open boundary; routine teacher errors remain privacy-minimal.
- Isolated installed-wheel acceptance proves real PDS2 return/assembly/opening,
  canonical nonmutation, stale-selection rejection, tamper/missing-manifest
  rejection, and viewer-failure translation against released Core 0.6.3.

- Issue #104 makes ordinary opened-Activity rendering reuse one exact,
  operation-scoped verified Activity state for its summary and local
  Plan/Prepare/Collect/Review/Score attention instead of repeatedly
  reconstructing the same current graph.
- Inactive Share attention now reuses that verified Activity identity and
  snapshot while preserving Core class validation; registered Share retains
  its independent manifest/publication reconciliation authorities.
- Issue #104 regression and benchmark coverage proves bounded canonical graph
  loading across 0, 1, and 20 Artifacts, preserves corruption/read-only and
  standards behavior, and extends installed-wheel task-menu acceptance to
  render real Activity attention through the optimized path.

- Issue #103 adds inbox-first teacher scan routing from Core's shared
  `scans_inbox/`, with deterministic bounded selection, read-only Refresh,
  and the existing custom file/folder fallback.
- Numbered inbox selection remains read-only through explicit `ROUTE`
  confirmation, then delegates unchanged to retain-first Core PDS2 routing;
  source-level intake errors are now surfaced truthfully in the teacher result.
- Shared installed-wheel acceptance proves the bare Concord menu can select an
  exact synthetic inbox scan and cancel before routing with no workspace
  mutation, retained evidence, or routing-review state.
- Issue #101 adds read-only opening of exact existing rendered Packet PDFs and
  their controlled rendered-Packet directory through Core local-open, with
  canonical path/digest verification and no render/reprint side effects.
- Teacher Prepare and post-generation workflows now expose privacy-minimized Open
  actions, while deterministic `packet instance-open` and
  `packet instance-open-folder` commands provide the same verified boundary to
  noninteractive callers.
- Isolated-wheel acceptance now proves exact rendered-output resolution/opening,
  canonical and route nonmutation, tamper rejection, and missing-output
  non-regeneration against released Core 0.6.3.


## 0.3.0 - 2026-08-31

### Added

- Concord now exposes structural readiness through the same Core v1
  `paper_data_suite.module_operations` profile introduced by issue #67,
  preserving attention as an independent capability.
- Readiness distinguishes safely determined not-ready state from unavailable
  evaluation, requires an explicit workspace, performs no repair/mutation, and
  keeps roster/task backlog outside global structural readiness.
- Issue #68 qualifies the existing `concord = concord.cli:main` launcher and
  Core PDS2 route handler for future Suite doctor/launcher/mixed-intake use,
  including mixed-route ownership and per-page failure isolation.
- Installed-wheel operations acceptance now proves both readiness and attention
  against exact Core 0.6.3 with no Suite/sibling dependency or source shadowing.

- Read-only Activity attention and deterministic next-action guidance now derive
  current `Plan` / `Prepare` / `Collect` / `Review` / `Score` / `Share` work from
  canonical Concord/Core state without persisting dashboard/task state.
- Teacher Activity screens expose bounded attention discovery and owner-routed next
  actions while preserving issue #66 numbering, workflow authority, privacy, and
  the Information Density clear/redraw contract.
- Concord now installs a Core v1 `paper_data_suite.module_operations` attention
  provider with stable codes/count units, partial-versus-unavailable handling,
  and `readiness_provider=None` for the issue #68 handoff.
- Issue #67 qualification adds package metadata checks and isolated installed-wheel
  provider acceptance against released Core v0.6.3 with no Suite/sibling module
  dependency and a file-fingerprint read-only assertion.

- Opened Activities now use task-oriented `Plan`, `Prepare`, `Collect`, `Review`,
  `Score`, and `Share` teacher navigation with one bounded Advanced escape hatch
  that preserves the exact record-oriented workflows.
- Assessment configuration now lives under Plan while routine Score contains only
  explicit Score record/view/revision actions; Collect and Review likewise expose
  focused existing Artifact services without collapsing Author, Subject, Review,
  Moderation, or Score authority.
- Routine Share now presents existing Core-backed registration/publication
  behavior in teacher language while hiding manifest paths, hashes, publication
  IDs, catalog internals, and first-versus-superseding mechanics.
- Issue #66 qualification adds isolated installed-wheel task-navigation acceptance
  against released Core v0.6.3 and preserves the #65 Information Density
  clear/redraw contract.

- Guided `Create Classroom Activity` and recoverable `Continue setup` teacher
  workflows now compose existing Activity-copy, Group/GroupPlan, reusable-preset,
  assessment, and Packet preparation services without persistent wizard state.
- Activity setup now generates routine native IDs internally, uses teacher-facing
  classroom language, derives resume status from canonical records, and preserves
  each underlying workflow's review/confirmation boundary.
- Guided classroom materials can use an active saved Packet or turn one exact
  saved Template Version into a normal reusable one-part Packet before entering
  the existing reviewed Packet-generation/PDS2 path.
- The Concord teacher interface now records the suite Information Density policy:
  clearing/redrawing is the default and only current-action context should remain
  visible.
- Issue #65 qualification adds installed-wheel guided setup acceptance against
  released Core v0.6.3.

- Workspace-level reusable Role, Responsibility, Criterion Set, and Scoring
  Scale presets with strict immutable revision storage, explicit retirement,
  exact Core standards validation, and no sibling PDS runtime dependency.
- Saved Role/Responsibility application creates fresh assignment state; saved
  Criterion/Scale setup atomically materializes fresh Activity-native records
  and creates zero Scores.
- Positive-allowlist save-from-existing previews deliberately exclude students,
  Groups/context, native IDs/history, evidence, and Scores and bind commit to
  the exact reusable source semantics.
- Direct `*-preset` command families and a workspace-level Reusable Presets
  teacher menu share the same typed services; routine Role/Responsibility and
  scoring setup now offer saved definitions without exposing storage mechanics.
- Issue #64 qualification adds isolated installed-wheel preset acceptance
  against released Core v0.6.3.

- Safe Activity copying now reuses only an explicit positive allowlist of
  configuration, creates a fresh draft Activity plus one fresh planned Session,
  tightens context-bound privacy, and excludes operational/history state.
- `concord activity copy-preview|copy` and Activity Management `Copy an Activity`
  share deterministic review-digest preparation and create-only persistence.
- Issue #63 qualification adds isolated installed-wheel Activity-copy coverage
  against the authenticated released Core v0.6.3 wheel.

- Activity-specific reusable Packet instantiation now resolves exact Packet and
  Template Versions against one explicit Activity Session, previews concrete
  targets/copies/pages/routes without mutation, freezes teacher rendering
  bindings behind a review digest, and commits fresh PacketInstance, Artifact,
  ArtifactPage, and immutable Core PDS2 route identities only after approval.
- Deterministic Packet PDF rendering now supports the full 30-starter
  `concord_starter_layout_v1` library, exact reprint without route reallocation,
  typed route/render partial-success recovery, direct CLI and opened-Activity
  teacher workflows, and read-only Packet Instance inspection.
- Issue #62 qualification now includes an installed-wheel Packet generation
  smoke, adversarial planning/signal privacy checks, documentation invariants,
  and the accepted synthetic 30-starter / 35-PDS2-page visual-review gate.

- A deterministic package-owned library of 30 synthetic collaborative-learning
  starter Templates spanning discussion, reading, synthesis, teamwork, projects,
  peer feedback, science/STEM, problem solving, and reflection.
- Strict non-executable `concord_starter_layout_v1` JSON rendering specifications
  with stable starter/Template/Version identities, exact packaged SHA-256
  binding, shared copier-safe paper conventions, semantic response regions, and
  identity-free privacy/authorship/Subject defaults.
- Read-only starter browsing plus explicit/idempotent install-one/install-all
  workflows through canonical #58 Template storage, with collision detection,
  teacher-state preservation, bounded multi-Template partial-success reporting,
  direct `concord template starter-*` commands, and a teacher Template Library
  `INSTALL` flow.
- Wheel/package qualification now proves the complete 30-asset starter catalog is
  shipped and loadable from an isolated installed Concord distribution.

- Canonical workspace-level reusable Packet storage under
  `shared/concord/packets/` using `concord_packet_library_storage_v1`, with
  strict typed/canonical JSON, immutable Definition/Version record revisions,
  digest-linked snapshots, guarded current pointers, explicit head/current
  Version state, and fail-closed path/history validation.
- Explicit Packet successor, activation, metadata-update, Version-retirement,
  and whole-Packet-retirement workflows with exact Template dependency
  eligibility/revalidation, exact expected-Packet-snapshot concurrency,
  per-Packet locking, no-op suppression, and bounded partial-success reporting.
- Strict `concord_packet_authoring_v1` prepare/commit input with exact source
  fingerprint revalidation, plus the noninteractive `concord packet ...`
  command family and workspace-level teacher Packet Library over the same public
  workflow services. External `ModuleRecordRef` components remain
  structural/source-owned and require no sibling runtime dependency.

- Public immutable reusable `PacketDefinition` / `PacketVersion` contracts with
  deterministic ordered `PacketComponent` composition, exact Template
  Definition/Version identity pairs, source-owned Core `ModuleRecordRef`
  external components, positive `copies_per_target`, identity-free audience and
  role intent, bounded non-executable conditions, and typed deterministic
  packet-level rendering rules.
- Shared `ROLE_KEYS` now backs both operational `RoleAssignment` validation and
  reusable Packet role intent so the built-in role vocabulary cannot drift,
  while namespaced role-key extensions remain supported.

- Canonical workspace-level reusable Template storage under
  `shared/concord/templates/` using `concord_template_library_storage_v1`, with
  strict typed/canonical JSON, immutable Definition/Version record revisions,
  digest-linked snapshots, guarded current pointers, exact rendering-
  specification bytes, and fail-closed path/history validation.
- Explicit Template successor, activation, metadata-update, Version-retirement,
  and whole-Template-retirement workflows with independent head/current Version
  state, exact expected-Template-snapshot concurrency, per-Template locking,
  no-op suppression, and bounded partial-success reporting.
- Strict `concord_template_authoring_v1` prepare/commit input with exact
  authoring/rendering source fingerprint revalidation, plus the noninteractive
  `concord template ...` command family and workspace-level teacher Template
  Library over the same public workflow services.

- Public immutable reusable `TemplateDefinition` / `TemplateVersion` contracts
  with typed page manifests, rendering-input declarations, response regions,
  identity-free privacy/authorship/Subject expectations and compatibility,
  exact rendering-specification SHA-256 binding, and explicit separation from
  Activity-native storage until #58.
- Shared Activity/Artifact category, scoring-orientation, page-kind, return, and
  authorship vocabularies now back both operational Artifact models and reusable
  Template validation, preventing contract drift.

- Exact approved-GroupPlan application preparation and atomic application,
  including deterministic application-bound Group/Membership IDs, semantic
  preview digests, exact snapshot/roster/signal revalidation, explicit fallback
  Membership context, empty-group preservation, leave-unassigned handling, and
  one guarded batch containing the applied GroupPlan plus every canonical Group
  and Membership.
- Direct `concord group-plan application-preview|apply` commands and a
  teacher-menu exact write-set preview with literal `APPLY` confirmation.
- Applied GroupPlans now retain the exact `applied_application_id` and
  `applied_application_digest`, while canonical Group/Membership records exclude
  signal bands, signal provenance, missing-signal disposition, planning seeds,
  targets, and planning strategy.
- Explicit missing-signal `manual`, seeded `random`, and `leave_unassigned`
  GroupPlan dispositions with exact Core `missing_student_signal` authority,
  canonical-digest revalidation, structured provenance, preview invalidation,
  and the narrow approved-unresolved exception for deliberate leave-unassigned.
- Direct `confirm-missing-manual`, `distribute-missing-random`, and
  `leave-missing-unassigned` GroupPlan commands plus a teacher-menu decision
  workflow with missing-only seeded placement preview and no canonical Group or
  Membership creation.
- Deterministic `similar_signal` and `mixed_signal` GroupPlan generation from one
  explicitly selected Core signal/dimension, with shared full-roster size/count
  targets, exact canonical-digest binding, balanced represented-student placement,
  visible unresolved missing coverage, and fail-closed roster races.
- Direct `concord group-plan create-similar-signal|create-mixed-signal` commands and
  bounded teacher-menu signal-plan creation with explicit signal/dimension selection,
  neutral band-distribution diagnostics, in-memory membership preview, reviewed
  roster/digest preconditions, and `CREATE` confirmation without canonical
  Group/Membership creation or Meridian runtime dependency.
- Core-backed grouping-signal discovery, exact immutable signal inspection,
  explicit dimension diagnostics/selection, and teacher-controlled
  `grouping_signal_csv_v1` import with complete/projection identity semantics,
  immutable replay/conflict handling, and no Meridian runtime dependency.
- Direct `concord grouping-signal list|show|diagnose|import-csv` commands plus a
  bounded teacher-menu `Grouping signals` workflow with explicit signal and
  dimension selection, missing-only partial-coverage review, `IMPORT`
  confirmation, and reviewed canonical-digest binding before write.
- Deterministic seeded random GroupPlan generation over the exact Core roster,
  with the versioned `pds-concord:group-plan-random:v1` SHA-256 ranking contract,
  exact size/count targets, balanced nonempty groups, and exact-roster race
  protection.
- Direct `concord group-plan create-random` and bounded teacher-menu random-plan
  creation over the same typed workflow, preserving manual-edit/preview/approval
  behavior while creating no canonical Group/Membership or signal dependency.
- Native planning-only `GroupPlan` and `PlannedGroup` contracts registered in
  Concord's descriptor-driven record graph, with exact mapping conversion,
  Activity/class/context validation, existing immutable record-history
  qualification, and no canonical Group/Membership side effects.
- Typed GroupPlan create, full-proposal replacement, privacy-minimized list/show,
  explicit preview, guarded approval, and cancellation services with exact Core
  roster drift checks, native expected-snapshot concurrency, and no generic
  `applied` transition before #56.
- Teacher-controlled manual GroupPlan authoring with stable plan-local groups,
  exact Core-roster student placement/movement/unassignment, explicit roster
  refresh, preview-to-draft edit behavior, and exact no-op history suppression.
- Strict deterministic UTF-8/BOM-aware `student_id,group` arrangement CSV
  parsing plus atomic new-plan import and existing-plan replacement with bounded
  row diagnostics, no identity normalization, and no persisted source-file data.
- A complete noninteractive `concord group-plan ...` command family and bounded
  teacher-menu `Plan groups` path sharing the same typed services while keeping
  operational Group/Membership management separate and first-class.
- Authenticated Core v0.6.1 `grouping_signal_set_v1` compatibility fixtures, public-contract tests, immutable exchange/digest coverage, exact roster diagnostics, and producer/Meridian isolation checks for Concord's future GroupPlan workflows.
- A Core grouping-fixture verifier that authenticates the vendored golden payload and, when supplied, the exact released fixture ZIP asset.

### Changed

- Signal-backed approval now revalidates the frozen Core signal/dimension/digest
  and current missing set; ordinary plan edits preserve the explicit disposition,
  while changed roster refresh invalidates it for a fresh teacher decision.
- Random and signal-backed generated planning now share one pure full-roster target
  resolution/balanced-size implementation while preserving the frozen #52 random
  ranking and seed behavior.
- The teacher-facing `Groups and Participants` screen distinguishes planning
  (`GroupPlan`/`PlannedGroup`) from operational Group/Membership management;
  GroupPlan approval still creates no canonical Groups, while issue #56 now
  implements the sole explicit canonical application boundary.
- Current v0.3 development now targets the latest released PDS dependency baseline,
  `pds-core>=0.6.3,<0.7`; active CI/package/installed acceptance authenticates
  the exact released Core v0.6.3 wheel while historical release/fixture evidence
  remains bound to the versions under which it was originally qualified.


### Fixed

## 0.2.0 - 2026-08-16

### Added

- Clean-wheel installed producer acceptance against the authenticated Core
  0.6.0 wheel, covering the complete synthetic collaborative Activity,
  retained Artifact, Score/non-score, registration, two-revision publication,
  Core verification, authorized historical Artifact, withdrawal, registry
  audit, and immutable-history lifecycle.

- A pure `concord.academic_result_reader` facade for exact canonical Academic
  Result Manifest v1 bytes, whole-model validation, exact producer-native
  lookups, and type-sensitive Scoring Scale values.
- A separate `concord.academic_result_artifacts` authorization-gated reader for
  exact historical Concord Artifact evidence with authorization-before-I/O,
  bounded page/Artifact PDF representation, retained-source integrity, and
  privacy-minimized Author/Subject projection.
- A shared neutral Artifact rendering layer used by both consumer reads and the
  existing teacher assembly workflow, including verified-byte rendering and
  fail-closed missing/ambiguous retained evidence.
- Isolated-wheel reader smoke coverage and explicit wheel-content checks for the
  public reader modules without adding sibling PDS runtime dependencies.

- Explicit Core Academic Work Registration for Concord Activities plus immutable
  `concord_academic_result_manifest_v1` generation with semantic no-churn
  revisioning and publication-safe projection.
- A separate `paper_data_suite.publication_producers` Concord profile, explicit
  first publication/supersession/withdrawal, Core catalog reconciliation,
  deterministic publication-series status, and partial-success recovery.
- Direct `concord publication ...` commands and an Activity-scoped teacher
  Publication menu with read-only preview, deliberate confirmations, and no
  implicit publication from scoring mutations.
- Explicit Artifact Review workflows with coherent readiness/outcome state,
  one current supersession lineage per Artifact, and auditable Review
  correction history.
- Evidence Moderation workflows with exact immutable evidence lineage,
  canonical zero/one/many Subject scope, permitted-use restrictions, public
  Core Publication verification, and deterministic applicability readers.
- Direct and teacher-facing Review/Moderation interfaces plus installed-wheel
  persistence and nonmutation acceptance coverage.
- Returned Artifact state roll-up and reproducible PDF assembly from exact
  Core-retained Scan Reference lineage, with immutable derivative manifests.
- Explicit zero-to-many Artifact Author and Artifact Subject workflow services,
  including true unknown Author state, status revision, semantic correction,
  durable supersession, and correction history.
- Direct Artifact/assembly/Author/Subject CLI commands and teacher-facing
  Artifact, assembly, Author, and Subject menus.
- Core PDS2 Artifact Page integration with native preallocation, one immutable
  route per physical page, verified PDF rendering, and an installed Concord
  `paper_data_suite.modules` profile.
- Retain-first PDF/image scan intake, mixed installed-module dispatch, native
  Scan References, exact replay idempotency, and Core v2 append-only routing
  failure/resolution workflows.
- Direct Artifact/Page/scan commands and teacher-facing Artifact Pages and
  global Scan Routing menus over the shared typed services.

- Installable, typed `pds-concord` package baseline for v0.2.0 development.
- Side-effect-free help and version CLI.
- Authenticated released-Core integration, packaging, documentation, and CI
  validation tooling.
- Concord-owned canonical storage with immutable record revisions and work
  snapshots, atomic current-pointer publication, optimistic concurrency, strict
  graph reconstruction, and stable storage errors.
- Disposable per-Activity SQLite catalog, deterministic storage diagnostics,
  lock inspection, and conservative recovery documentation.
- Persistence durability hardening for complete orphan-free history checks,
  full snapshot-chain proof, structured post-publication and retained-lock
  outcomes, minimized catalog metadata, and native graph diagnostic codes.
- Typed Activity and Session workflow services with atomic Activity-plus-first-
  Session creation, standards validation, compact read models, guarded updates,
  and exact no-op behavior.
- Activity-specific Group workflows plus Core-roster-backed contextual
  Membership, Role, and Responsibility add/end/reassignment services.
- Atomic multi-student Membership addition for an existing Group and atomic
  Group-plus-initial-Membership creation.
- Fully noninteractive direct CLI command families for workspace, Activity,
  Session, Group/Membership, Role, and Responsibility workflows with stable exit
  codes and exact expected-snapshot protection.
- Teacher-facing menu with contextual H/B/M/Q navigation, explicit write
  confirmations, compact pagination, staged screen clearing, reusable in-memory
  actor context, standards selection, and one/several/remaining-Activity
  Effective Context choices.
- Installed-wheel workflow smoke coverage for read-only help, menu launch,
  synthetic Core class/roster integration, collaboration-context creation,
  immutable history, and derived-catalog rebuilding.

### Changed

- Group Membership supersession preserves participant identity while allowing
  explicit reassignment to a different Group/context, matching the accepted
  collaboration workflow contract.
- Bare `concord` and `python -m concord` now launch the teacher-facing menu;
  `--help` and `--version` remain direct and read-only.


### Fixed

- Canonicalize derived Concord capability ordering when verifying Core
  Publication Records, including historical reload for supersession, so mixed
  `criterion_scores`, `standards_ratings`, and `moderated_scores` manifests
  agree with Core's canonical capability tuple.
