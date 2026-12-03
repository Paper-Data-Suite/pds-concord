# #153 G1b — integrated acceptance ledger

**Superseding closeout:** [G1b final evidence](https://github.com/Paper-Data-Suite/pds-concord/pull/177#issuecomment-7329866830),
[G2 independent PASS](https://github.com/Paper-Data-Suite/pds-concord/pull/177#issuecomment-7330278093),
and [final issue closure](https://github.com/Paper-Data-Suite/pds-concord/issues/153#issuecomment-7331053190)
close the pending A1/G1/review statuses below. Merged tree
`bea6a75e0fbddf898f915264834a58e03b798bba` is identical to the qualified tree;
[post-merge CI](https://github.com/Paper-Data-Suite/pds-concord/actions/runs/46782499277)
passed 16/16 jobs. The original ledger is retained as a historical checkpoint.

## Qualified implementation

Owner-reported local canonical acceptance on Windows at
`140957443cb22d8c13a89fdd6183e9ffc60a2ace`, tree
`8be2186853c4f155f2485450be7010ea032e68b1`.
The supplied terminal tail ends with CONCORD #153 G1a LOCAL QUALIFICATION
PASSED and both exact identities. Remote branch identity was independently
read back before recording this ledger. This document does not change
the qualified runtime, tests, workflow or packaging inputs.

Command: `python scripts/validate_repository.py --core-wheel <official-0.6.7-wheel> --legacy-core-wheel <official-0.6.6-wheel> --reuse-static-caches`.

Total canonical time 1506.437 s; pytest 899.522 s. The supplied tail
does not include the final full-suite pytest counts; do not derive them
from the earlier failed run. All canonical stages completed, including
package build, Ruff, Mypy, documentation, release compatibility, Twine,
candidate wheel contents, release artifacts, #153 isolated installed smoke,
all historical installed smokes, #136 legacy reader/grouping acceptance,
and final clean-tree verification. #153 smoke duration 22.330 s.
The installed smoke uses real released Core and built Concord outside
the checkout; synthetic input/records are not physical classroom evidence.

Earlier repair preflight (behaviorally identical after four verified
Ruff-only test-file corrections): 385/385 modern, 355/385 legacy with
30 intentional capability-specific skips, zero failures, strict Mypy,
Ruff and attribution census passed. The 18 historical failing cases
were repaired, not waived. F focused acceptance and G1a adversarial
tests include 33 Notes cases; 26 require Core 0.6.7, with four additional
header-specific skips in the legacy preflight.

## Release identity and ownership

- Core 0.6.6 official wheel SHA-256:
  `d6d21e426092b0329bcfd69b6fbee44c345edc46794a914d847d5ea73a2b7301`.
- Core 0.6.7 official wheel SHA-256:
  `f2e6cc3ce38683a9eb574782a6f61369be0f237ed4d19dd3e6a3fd55596dd0dd`.
- Core 0.6.7 source/tag identity and capability tokens are recorded in
  [admission checkpoint](acceptance_reconciliation_core067.md).
  Header requires terminal.header.v1; Notes requires
  terminal.notes_command.v1, notes.records.v1 and notes.menu.v1 under
  pds_core.teacher_experience/1. Core owns renderer/parser/menu/storage.
- Authentic installed package byte verification: 75 files (0.6.6),
  109 files (0.6.7), plus dependency checks in preflight.
- Concord remains 0.3.4 with pds-core>=0.6.6,<0.7. The candidate is
  not a released distribution. No release/tag/version authorization.
- #136 legacy installed acceptance separately reports its built
  Concord wheel SHA-256
  `9923621daaa78ab447a1fb18f8fa75ded3b3d77f9cfe65f7e2903a98348ca1d6`;
  this is that temporary smoke build, not an official Concord wheel
  or a digest for every build in the validator.

## Issue acceptance matrix

Dispositions below concern the bounded #153 scope, not #155, #159 or
#162. PASS denotes accepted local evidence; remote CI/review remains
a separate G1 gate. Referenced slice records preserve the original
source identities, witness limits and test contracts.

| ID | Disposition | Evidence and limits |
| --- | --- | --- |
| A1 | Outstanding final inventory reconciliation | [A1](slice_a1_baseline.md), [A2a](slice_a2a_findings.md), [A2b](slice_a2b_navigation.md), [frozen prompt manifest](slice_a2a_prompt_scope.json), release checkpoint and F prompt audit. Baseline census reproducibility reported; exact frozen manifest-to-census match and final current census still to be explicitly recorded. Not an exhaustive semantic audit. |
| B1 | PASS — local/installed | B1a/B1b/B1c audits, 339/339 subordinate-header preflight, actual released Core renderer and isolated #153 wheel smoke. Task-only generic screens retain their existing bodies; no blanket invented context. |
| B2 | PASS — local; CI pending | [B2](slice_b2_terminal_compatibility.md), F qualification records live Windows VT, green identity, NO_COLOR and TERM=dumb; real redirected subprocess tests and authentic 0.6.6 fallback. Stream fixtures are not live console tests. |
| C1 | PASS — local | [C1](slice_c1_iterative_navigation.md), [C2](slice_c2_screen_lifecycle.md), D2/D3a/D3b1–3 and full suite: iterative retry, 59 corrected unwind boundaries, currentness and all-page selection. No exhaustive #162 claim. |
| C2 | PASS — local | C2 feedback present at input after clear, unavailable/readiness return, default clearing/noninteractive foundation and result regressions; preserve acknowledgement. |
| C3 | PASS — local regression preservation | C/D navigation and cancellation regressions plus full existing canonical suite and installed historical workflow smokes; no new implicit deletion/readiness/history mutation. |
| D1 | PASS — preservation, no unsupported approval removal | [D1](slice_d1_conflict_recovery.md), E2c and actor/Packet/Score regressions; before/after journeys below. No demonstrated redundant substantive approval was removed; required independent approvals retained. No measured classroom efficiency claim. |
| D2 | PASS — local synthetic/controller and domain regressions | D1 conflict classification, read-only reload, failed reads, existing authoritative currentness guards; G1a actual Core workspace-switch and injected caller read failure. Not a real concurrent sync experiment. |
| D3 | PASS — local | D1 partial outcome/pointer witnesses, [E2a](slice_e2a_partial_receipt_details.md), F/G1a typed-return tests, full authoritative collect/score/group/receipt preservation. No blind repeat or cloud propagation claim. |
| E1 | PASS — local | [E1](slice_e1_classroom_date.md), 53/53 including 15 new cases: reproduced UTC/local rollover condition, explicit clock/date, DST offset fixtures and persisted date/provenance. Original historical run not independently reproduced; OS timezone database not validated. |
| E2 | PASS — scoped local | E2a/b/c, 29/29, 76/76, 114/114 respectively; explicit technical-details routes, preserved identity/ambiguity and output location. No exhaustive redaction certification. |
| F1 | PASS — local | [F](slice_f_notes_integration.md) real released parser, exactly two opted-in callsites (root and verified Activity), AST witness, literal data/nonapproval/shortcut tests. |
| F2 | PASS — local/installed | F repair and isolated #153 installed smoke, actual Core-owned Notes save/cancel and Activity class/work attachment, same synthetic workspace, actor invalidation, unchanged Activity. |
| F3 | PASS — local; CI pending | F genuine pre-contract fallback, unavailable/broken capability consumer negatives, installed legacy coverage pending its complete CI lanes; no replacement implementation. |
| F4 | PASS — local | F repair and [G1a](slice_g1a_integrated_validation.md): workspace pinned at handoff, save-boundary switch, typed outcomes, token mismatch, storage-read failure, context/actor invalidation. Consumer doubles limited to callable boundary. No cross-process or filesystem-locking guarantee. |
| G1 | PARTIAL — local complete; CI and independent review outstanding | Exact qualified commit/tree above, dual-release preflight, [repair](slice_g1a_repair1.md), full Windows canonical validator. Required 16-cell CI and independent review on final PR still outstanding. |

## Representative before/after journeys

These are source-derived or synthetic regression-backed, not observed
classroom performance measurements.

- Root / Activity selection: legacy identity and task mixed in body or
  title -> released Core identity/title with safe existing Activity
  context; authentic 0.6.6 retains existing safe presentation.
- Repeated Help or invalid selection: recursive re-entry -> bounded
  iterative retry; Group list refreshed before a new selection.
- Attention detail: Help/guidance could disappear before next input ->
  feedback rendered at the next acknowledged input boundary on the
  same page. Select-all wording now specifies all pages.
- Nested task: broad error catch could swallow Main/Quit -> explicit
  navigation unwind, Back remains local, no mutation on navigation.
- Reviewed write conflict: blanket Activity Changed diagnosis ->
  canonical conflict, cause unverified, explicit read-only reload;
  no repeated write or cloud propagation assumption. Actor/target/
  reviewed write authorization remains separate and exact.
- Packet preview: raw review digest on ordinary confirmation -> opt-in
  Technical Details on the same reviewed object, no new preparation or
  authorization implied. Render output location remains visible.
- Evening preparation: default UTC date could show tomorrow ->
  host-local calendar date frozen in reviewed generation plan; UTC
  provenance retained.
- Notes: unavailable on genuine pre-contract Core -> exact shared
  command at two audited boundaries on released 0.6.7; public Core menu
  invoked with bounded context, then safe return and revalidation.

## Open gates and scope exclusions

Final A1 reconciliation, final documentation reconciliation/CI and
independent review remain open. Verify frozen manifest direct input
locations against the original source and generate a deterministic
current census without altering the checkout. Do not describe the
syntactic census as an exhaustive semantic classification.
The physical cross-device Notes trial was owner-waived earlier; no
sync guarantee or physical classroom acceptance is inferred. #155
end-to-end acceptance, #159 physical acceptance and #162 independent
semantic inventory remain independently tracked. Do not merge, close
#153, bump version/dependencies or release without owner authorization.
