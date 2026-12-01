# #153 G1a Repair 1 — full-suite reconciliation

At `2be0f12f54d14e7d77ec10a169de9909ac4f4856` the owner ran the
canonical validator with Core 0.6.7 and the authenticated historical
0.6.6 artifact. Source copy, build, Core/fixture verification and pip
check passed. Pytest: 4225 passed, 18 failed, 19 platform skips in
626.53s; validator stopped before subsequent static/installed checks.

| Failures | Root cause | Repair |
| --- | --- | --- |
| 8 | Obsolete positional-only header mocks | Remove the mocks; run actual header path while retaining dispatch assertions |
| 2 | Eight-row CI expectation | Assert exact unique 16-cell OS/Python/Core cross-product and four complete cells, plus historical wheel argument |
| 1 | Session chooser multiline heading rejected by Core | Move all exact context lines into existing select_one intro_lines; retain status choices, revision and identity, including Help |
| 3 | #148 menu census set changed from 43 to 44 | Explicitly disposition NotesBoundary.handle outside historical top-level actor census; validate actual parser/menu/actor invalidation and two opt-ins |
| 2 | Packet fixture lacks reviewed digest | Supply synthetic digest and assert exact details passed into approval/decline; assert reviewed commit or no commit |
| 2 | Historical conflict title | Retain one-write/one-read assertions and require truthful unverified-cause and no-repeat guidance |

The Session chooser is a production defect. Keep existing explicit
Session, Activity, class identity and snapshot revision in the body;
do not weaken the subsequent reviewed write or currentness checks.
Add a real Help round-trip witness. The #148 gate remains fail-closed
on unknown/reclassified actor candidates; the new Core delegate
does not imply actor review, permission or authentication. This is
not the separate #162 comprehensive operation-level audit.

No production workflow, Core implementation, release version or
dependency range changes. Focused qualification must rerun all affected
historical files and the qualified #153 regressions on both releases
before another full canonical validation. Exact local formatting
reconciliation remains mandatory. Full validator, CI and final issue
acceptance are still outstanding.
