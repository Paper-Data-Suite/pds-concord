# #153 B1b — Activity task entry context

B1a qualified at `d1d90d334c5cdedd7a7c23e4081172e36a6c540e`:
126/126 cases passed in 3.76 s, strict Mypy and Ruff passed,
exact reconciled tree `4d55c6fa28f46f7afd140da9584f7c8b1c97799e`
and final static checks passed unchanged.

Activity Tasks now uses a literal task title and the selected Activity
title as an optional caller-owned display hint. Plan, Prepare, Collect,
Review, Score and Share move their existing Activity title into the
Core-rendered context line. Plan/Prepare/Roles and Responsibilities,
Collect/Review/Score Help retain context; Share Help remains the existing
generic result receipt. The root and Score already attempt an authoritative
refresh; failed refreshes now explicitly mark the selection unverified,
without disclosing exception contents. No extra reads or altered authority
or navigation. A selected label is not proof of currentness; existing
guarded services remain authoritative. Reject blank, nonprinting or
overlong Activity title content for these headers even in legacy mode;
no invented class label or raw class/student/Activity ID, no Core
renderer clone. Existing body text and exact IDs in review/identity
screens outside this slice remain unchanged.

19 new cases cover six task entry screens, root currentness, unusable
labels, five contextual Help screens and Score refresh failure.
These are menu-controller witnesses using the actual installed Core
renderer in the 0.6.7 environment, not proof of every nested screen.
B1b is scoped to the main task family; additional existing contextual
entry screens and B2 terminal/legacy qualification remain outstanding.
Local execution pending; no Notes enablement or dependency changes.
