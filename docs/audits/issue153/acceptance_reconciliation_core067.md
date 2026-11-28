# #153 — Concord-local qualification and Core 0.6.7 admission checkpoint

## Qualified baseline

Owner reports exact local/remote reconciliation at
`925485f6fabf745a88c7beba3cbf4abd9c33ed05`. E2c: 114/114 passed in
3.18 s, including 14 new cases; strict Mypy on three production modules,
Ruff and exact-tree reconciliation passed. E2a: 29/29; E2b: 76/76
with reconciled HEAD and clean tree. E1: 53/53 including 15 new cases.
These are scoped qualification results, not a full validator or
installed Concord release acceptance. Counts overlap across runs.

## Acceptance reconciliation (before shared-feature adoption)

| Gate | Disposition | Evidence / outstanding |
| --- | --- | --- |
| A1 | Targeted baseline qualified; final reconciliation outstanding | A1/A2a/A2b inventories and witnesses, Core 0.6.6 wheel identity; refresh for new release and new prompt routes; not #162 semantic census |
| B1 | Outstanding; release blocker removed | Actual released renderer integration, safe caller title/context inventory, root/nested/result/error evidence |
| B2 | Outstanding | Actual Core ANSI/plain/NO_COLOR/non-TTY/Windows and pre-contract compatibility |
| C1 | Targeted qualified | C1/C2 plus D2/D3a/D3b1–3; 59 corrected unwind boundaries qualified; integrated return/currentness/pagination remains |
| C2 | Targeted qualified | C2 and E2 screens; integrated lifecycle and noninteractive checks remain |
| C3 | Outstanding integrated preservation evidence | Existing guarded cancellation/no-op behavior; test deferral/history with complete regression set |
| D1 | Targeted preservation qualified | D1 and actor/Packet/status regression runs; no demonstrated redundant substantive approval removed; document before/after journeys and retain approvals |
| D2 | Targeted qualified; integrated evidence outstanding | D1 conflict classification and guarded canonical inspection; full workspace/roster/Standards/permission and concurrency regression remains |
| D3 | Targeted qualified; integrated evidence outstanding | Partial receipts, navigation and existing authoritative scoring/collect paths; full durability/history regression remains |
| E1 | Scoped pass | 53/53, `8a2da5344fb216d6a5421484933290ebb5a1644e`; local default date and frozen review; deterministic offset cases not OS timezone database validation |
| E2 | Scoped pass; final reconciliation outstanding | E2a/b/c; preserve exact identity cues and output location where necessary; no exhaustive diagnostics claim |
| F1–F4 | Outstanding; release blocker removed | Actual installed Core parser/menu, opted-in prompt audit, safe context/result handling, unavailable/broken cases, actual consumer round trips |
| G1 | Outstanding | Exact candidate full validator, official wheel authentication, installed Concord smoke, supported OS/Python CI, independent review |

No acceptance row is silently waived. The existing A–E slice audits
remain evidence; no claim of exhaustive operation classification,
physical classroom acceptance or installed new-feature adoption.

## Official release verified on 2026-11-28

Core #244 closed; official GitHub release v0.6.7 published at
2026-11-28T20:29:05Z. Source commit
`0431ecb992898772f150dbda761c411f00a7ec21`, tree
`f97b9d07f543953509e423431084060454013bc5`, PR #254 and post-merge
CI run 46186021142. Release reports compatibility qualification of
released Concord 0.3.4, not adoption by this development branch.

- Release: https://github.com/Paper-Data-Suite/pds-core/releases/tag/v0.6.7
- Official wheel: `pds_core-0.6.7-py3-none-any.whl`
- SHA-256: `f2e6cc3ce38683a9eb574782a6f61369be0f237ed4d19dd3e6a3fd55596dd0dd`
- Contract: `pds_core.teacher_experience/1`.
- Required for B: `terminal.header.v1`.
- Required for F: `terminal.notes_command.v1`, `notes.records.v1`,
  `notes.menu.v1`. Other advertised tokens: `notes.cli.v1`,
  `classroom.roster_edits.v1`, `classroom.menu.v1`.
- Verified public source at the release tag: `teacher_experience`,
  `teacher_ui`, `teacher_commands`, `teacher_context`,
  `teacher_menus.run_notes_tasks_menu`. Do not use private menu
  controllers or private terminal helpers.

The supported Concord dependency range remains
`pds-core>=0.6.6,<0.7`; no metadata/version change. The existing
`scripts/verify_core_wheel.py` and canonical validator still require the
exact 0.6.6 wheel. Retain that pre-contract baseline, and explicitly
qualify a release-aware validator/CI path before G1. Do not silently
replace the historical verifier or claim the current validator accepts
0.6.7.

## Next gate

Authenticate and install the official 0.6.7 wheel in the Concord
development virtual environment, verify installed package bytes against
that wheel and actual public contract, run pip check and scoped
preservation regressions. A noninteractive Core Notes menu probe checks
UNAVAILABLE/NO_CHANGE without reading input or touching a workspace.
This is admission, not F2/F4 round-trip qualification. B/F adoption
remains outstanding until actual consumer code and installed tests pass.
Do not change any other PDS environment, Suite composition or release
metadata. The owner-waived physical cross-device Notes trial is not
claimed as performed; no cross-device synchronization guarantees.

Next after admission: B1/B2 public header adapter and title/context
audit; F1 prompt opt-in matrix, followed by F2–F4 actual Core handoff
and revalidation; G1 integrated validator and independent review.
