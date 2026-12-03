# #154 — release and active-documentation reconciliation candidate

Baseline: #153 merged commit `2c9030bb7f74798c54bc090af30bd92c8511eee7`, tree
`bea6a75e0fbddf898f915264834a58e03b798bba`. Local reconciliation 94/94 and post-merge CI
[46782499277](https://github.com/Paper-Data-Suite/pds-concord/actions/runs/46782499277)
16/16 passed.

## Published identity (GitHub release metadata and annotated tag targets)

| Release | Published UTC | Exact source commit |
| --- | --- | --- |
| v0.3.3 | 2026-10-17 20:37:57 | `6472215e43a740d195257ecbe6b099b2d0648df5` |
| v0.3.4 | 2026-10-19 00:27:41 | `68ddd804d2733fa900ee396ac7a2ba6bd98aa819` |

v0.3.4 release API reports wheel SHA-256
`35fbebf4338420c83047f0cb4a09d06b22bb493abf4d67e6082e59ae4fc35b23`
and sdist SHA-256
`337b62e9f284ec1a54ad86116aa654c18591318e55637128297a80135208b95f`.
#136 records independent artifact verification and exact-main CI.
This audit confirms published metadata, not a new fresh-download byte check.
Core 0.6.6 and 0.6.7 release API wheel digests match the current verifier.
No historical tags or published assets are changed.

## Dispositions

- README distinguishes current development from the published 0.3.4 artifact.
- CHANGELOG restores 0.3.3 from the published release and marks 0.3.4 published;
  an initial unreleased section does not purport to be the final release notes
  for the entire teacher-first reliability milestone.
- Release notes and checklist distinguish verified publication from unchecked
  physical witnesses. Original historical checkbox states remain intact.
- SECURITY carries forward the latest-published-release support policy without
  promising a backport period or broader dependency support.
- Keep Pre-Alpha classifier for now: the project remains pre-1.0 and #155,
  #159 and #162 are outstanding; published artifacts and green CI alone do
  not establish a broader maturity commitment. Reconsider during final release
  review rather than silently changing metadata here.
- Current verification guide and wrapper support both authentic Core releases;
  historical #93 measurements remain historical.
- #153 historical acceptance ledger links superseding review and closure.

## Remaining acceptance

Candidate documentation checks, exact examples in disposable clean
environments (including published artifact verification, both Core baselines,
wrapper forwarding and cross-platform instructions), broader active-doc
inventory and independent review remain pending. No runtime or dependency
changes, classifier/version bump, release or merge authorization.

## First Windows clean-environment execution

Candidate `990fd85e19d71f9318352d9966b3e5fd1bc9650c`: official Core wheel checks, legacy wheel check,
fixture verification, pip check, and package build completed. Full pytest:
4,243 passed, 19 platform skips, one failure in the #136 historical
release-documentation assertion (791.07 s). The old test required a
PRE-RELEASE checklist and candidate changelog heading, contrary to the
published-release reconciliation. Replace those assertions with published
identity, historical unchecked witness preservation, and retained release
history assertions; preserve all other #136 tests and runtime gates.
The wrapper correctly propagated the validator's nonzero exit.
Subsequent validator phases were not reached. Reuse the disposable
environment for targeted requalification; complete candidate CI remains
required.

## Targeted repair and active-document inventory

Repaired candidate `2aa48f71f4d4d99f82751c7d101b32cb645668de`: Windows targeted tests 12/12
passed in 2.67 s; Ruff lint and documentation validation passed; worktree
clean. [CI run 47009418568](https://github.com/Paper-Data-Suite/pds-concord/actions/runs/47009418568)
passed 16/16 jobs, including four complete lanes with fresh Core release
inputs. The previous local wrapper run exercised the documented setup and
propagated the correct failure status; final complete automated coverage
is supplied by CI rather than repeating the local full suite.
The extra repository-wide Ruff format check was not a canonical gate and
reported pre-existing formatting differences; no broad reformat was applied.

Additional inventory reviewed the active docs index, integration architecture,
CLI contract, installed lifecycle guide, release checklist and validation
performance guide. Corrected active dependency language, retained historical
0.6.0/0.6.3 baselines, and reconciled the documentation validator's outdated
assertion. The CLI contract had no stale Core version pins in the inspected
version/installation references. The published v0.3.4 guide now records all
three official artifact digests. Other versioned historical evidence remains
historical, not current executable guidance.

Remaining: final candidate targeted validation, fresh-download digest and
checksum-manifest verification, final CI, review and merge authorization.
