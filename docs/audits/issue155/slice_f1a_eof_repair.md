# #155 F1a — assessment and Score EOF unwind repair

Owner exact candidate `8623570ce70221308248eac764a8a3075f198a1b` (tree `b4269353abff3f124bb96250e3ec62a640999d4d`):
Ruff PASS; 81 passed, one failed in 16.71 s. The new subprocess
reached the final Score confirmation, then the general exception
handler displayed Scoring Error / EOF when reading a line / Press
Enter to continue. The process returned zero, but the strict terminal
assertion failed before workspace equality or subsequent process
checks. No observed unauthorized write is claimed; those assertions
remain required. E2 hosted CI 47610550054 succeeded. F1a hosted
CI 47611496387 failed; individual job logs not inspected here.

The existing root launch_menu handler already handles EOFError with
a clean return. The assessment/Score module had 19 explicit
navigation pass-through guards preceding broad exception handling.
Include EOFError in those guards, preserving all other error
handling and cancellation semantics. No storage or authorization
logic changes. Extend the existing D3b1 navigation parameterization
to real EOF at each of its 17 prompt boundaries; no error or
confirmation handler may run. Original full process witness remains
unchanged, including exact final prompt, restart, single committed
Score, read-only navigation and workspace checks.

This is scoped to the assessment/Score menu guards. Other menu
modules and internal partial-success/inspection exception handling
are not claimed repaired or exhaustively audited. Pending execution.
