# #155 G3 — Guided preparation EOF repair

## Failing-before receipt

Candidate `15ed287c2d7d26e17f09cfa122e469da9231a9af`, tree `ec3c57de97ed7734e38cecfc47a96166adee61e8`.
Owner Windows qualification: Ruff PASS; 1 failed, 6 passed in 9.59 s.
The fresh-process preparation test reached the reviewed lesson reuse
confirmation; EOF produced "EOF when reading a line" and a second
"Press Enter to continue..." prompt. Exit code zero alone was insufficient.
The test stopped before its workspace byte-equality assertion or subsequent
process invocations, so no unauthorized write is asserted or ruled out.

[Hosted CI 47708975413](https://github.com/Paper-Data-Suite/pds-concord/actions/runs/47708975413)
failed 16/16 jobs. The inspected Ubuntu Python 3.11/Core 0.6.7 full job
reproduced the same failing assertion (1 failed, 4312 passed, 1 skipped).
Other job logs were not individually inspected.

## Scoped repair

The root menu already handles EOFError as normal exit. Both guided creation
and guided continuation entry points instead catch EOFError as an application
exception. Include EOFError in their existing navigation pass-through guards.
Preserve CancelMenuAction, partial-success handling, explicit confirmation,
real errors, storage logic and existing post-copy interruption notice.
Do not weaken the original five-process witness or its exact state assertions.
The continuation guard is a source-inspected parallel boundary, not a
separately executed failing-before case.

No new feature, schema change, or generalized exception-handling rewrite.
Other nested material/assessment/GroupPlan catches remain for targeted
independent adversarial review. Fixed-after execution and final qualification
are pending; the installed matrix still requires all 116 cases.
