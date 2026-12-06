# #155 G1 — noneditable installed journey qualification

F2 candidate `05c4de2863d5d1297a26fa120b0c9c65c23959f9`, tree `d060a2169ac56d3b19072482df3639fdb88608e2`: owner Ruff PASS,
84/84 focused tests PASS (7.50 s), clean tree; F2 exact-head CI
47697672090 still in progress at authoring. F1a/F1b hosted passes
recorded in F2 evidence. No production changes.

Run the same connected B–E witness and focused A/D/F guards against
a fresh noneditable candidate wheel and authenticated Core wheel.
Exactly 28 cases required, zero failures, skips, or duplicate IDs.
Only the explicit witness/helper files are copied outside checkout;
no production source or editable installation is permitted. Isolated
Python verifies package origin, distribution versions, all wheel
package bytes, dependency integrity, and module origins after pytest.
Separate fresh CLI processes in the F1a witness now use installed
Concord. Actual Core 0.6.7 Notes vs 0.6.6 fallback is witnessed by F2.
All classroom records are synthetic.

The existing full validator supplies its already-built Concord wheel
and exact Core release. Add this gate in all four complete lanes
(Windows Python 3.14 and Ubuntu Python 3.11, each admitted Core).
Keep all sixteen source lanes and all historical installed smokes.
Upload only logs, JUnit and receipt JSON, not synthetic workspace
trees or wheels. Receipt includes actual checkout commit/tree and
PR head separately (GitHub pull-request merge ref may differ).
One hour timeout per child phase. Retention 30 days in CI.
No claim of native ARM64, physical TTY, print/scan, deployed Suite
composition, or final release. Published Concord reference remains
a separate historical lane, not a candidate feature equivalence gate.

Standalone operator command from a clean checkout (development
environment with build installed), with an authenticated local Core
wheel and a new output directory outside the repo:

    python scripts/run_issue155_installed.py --core-wheel PATH --output PATH

Optional --concord-wheel reuses an already built exact candidate
wheel (caller owns its source-to-wheel provenance, as in full
validator). Otherwise build from git archive HEAD. Keep external
output for review; delete only the explicitly chosen output directory
after acceptance. No need to rerun the 19-minute local source chain.
Pending actual installed executions and G2 evidence reconciliation.
