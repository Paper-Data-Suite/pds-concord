# #153 F — Core Notes consumer integration

B2 accepted at ce7b0d42141af92f1762fd6644bb603268594847:
Core 0.6.7 126/126 in 3.12s; Core 0.6.6 122/126 in 3.20s,
four expected renderer-only skips. Exact tree, Ruff, Mypy and both
authenticated wheels verified. Windows live console mode readable,
VT enabled, exact automatic green identity, NO_COLOR and TERM=dumb
all passed. Primary 0.6.7 preserved.

## F1 prompt scope

Only two explicit menu-choice opt-ins:
- menu.py::_main_menu_once (1–8/H/Q).
- menu_activity.py::launch_activity_context_menu (1–7/R/D/A/H/B/M/Q);
  only when the Activity read succeeded.

No collision with existing choices. Prior A2a inventory remains the
baseline; all other direct or indirect prompts remain disabled,
including deeper task menus, selectors, data fields, paths, searches,
confirmation/review, acknowledgement, direct CLI. Return via B/M to
one of these two safe boundaries; do not intercept input globally.
The AST witness asserts the only two callsites. Recognition is solely
the released public Core parser. No local string comparison for Notes.
The injected interactive flag in tests qualifies only the synthetic
caller, not a substitute Core.

## F2–F4

Require all three published v1 capability tokens and actual public
interfaces; genuine pre-contract 0.6.6 silently retains existing menu.
Broken capability reports unavailable, no command offer. Resolve current
workspace only when invoked; use no explicit workspace override, so
Core detects active selection changes during the call. The request
contains a random process-local return token, constant caller label
and (only at the verified Activity boundary) exact class/work IDs,
never student selections, record contents or dynamic title. Core owns
context attachment approval, menu, Notes records, persistence and
conflict handling. No local Notes storage or services.

Always invalidate cached attribution after a call. Compare active
workspace before/after; verify typed result/token; interpret durability
separately from navigation. Show confirmed/partial/unknown outcome,
never retry automatically. On partial/indeterminate, mismatched scope,
workspace or token, discard selected context and return to Main Menu.
On normal Activity return, reload exact work and Core class; on failure
discard selection. All downstream roster, Standards, revision and write
reviews are reacquired by existing guards, with no pending draft at
either opt-in boundary. No promise of cross-process restoration.

Tests include actual Core save/cancel/back/main/quit, attached Activity
context, workspace switch and unavailable workspace, plus prompt scope,
literal data and nonapproval, parser vectors and consumer negative
capability witnesses. Local execution pending. G1 still requires
installed Concord wheel and full dual-release validation.
