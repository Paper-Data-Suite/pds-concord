# Concord v0.3.4 — standards-backed grouping and saved classroom arrangements

**Release status: published 2026-10-19 UTC.** The immutable
[v0.3.4 release](https://github.com/Paper-Data-Suite/pds-concord/releases/tag/v0.3.4)
was built from `68ddd804d2733fa900ee396ac7a2ba6bd98aa819` (PR #137).
This main-branch reconciliation does not change the original tag or assets.

## Fixed — teacher workflows (#136)

- Corrected standards-context propagation through teacher-driven GroupPlan, Group/Membership, Session, Role/Responsibility and related setup workflows. Standards-backed and mixed Activities continue using the canonical Core Standards Library; standards validation is not relaxed.
- The pre-existing Activity can be resumed after updating Concord; existing GroupPlans and prior recorded evidence are not silently changed or recreated.

- Normalized student-feedback combined-PDF metadata for deterministic output.

## Added — class-scoped saved groupings (#136)

- Save a six-table (or other) arrangement from an editable Activity GroupPlan or from actual current Groups/Memberships for an explicitly selected Session.
- Browse, review, rename, replace with a reviewed plan, retire and inspect immutable revisions of teacher-owned, class/year-scoped arrangements.
- Reuse a saved grouping in another Activity as a **fresh editable GroupPlan**, with exact Core-student identity, roster reconciliation, explicit teacher placement decisions and normal preview → approve → apply lifecycle.
- Optional direct CLI and `student_id,group` CSV interchange with privacy-sensitive previews, restricted export and no-overwrite enforcement.
- No Activity Groups, Memberships, Scores, evidence, grades or publication state are copied by saving or reusing an arrangement.

## Compatibility and grading integrity

- Maintains `pds-core>=0.6.6,<0.7`, including Core v0.6.6 Windows viewer-safe local-opening support and Concord's existing byte-integrity checks.
- Preserves independent student standard-backed Score targets and Group local-criterion Score targets, with no automatic proficiency fan-out.
- Preserves `concord_academic_result_manifest_v1`, Core academic-work publication and the neutral manifest-reader boundary.

## Published qualification and limitations

[Exact-main CI](https://github.com/Paper-Data-Suite/pds-concord/actions/runs/39179663288)
passed. The [#136 closeout](https://github.com/Paper-Data-Suite/pds-concord/issues/136#issuecomment-6257124699)
records independent verification of the wheel, sdist and checksums.
Authenticate fresh downloads using the published release's SHA256SUMS.txt.
The historical [release checklist](docs/v0.3.4-release-checklist.md)
retains its prepublication evidence and distinguishes unresolved human
witnesses; publication alone does not prove those witnesses occurred.
Later development acceptance, including #153, is not part of this release.
