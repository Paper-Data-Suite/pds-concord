# #155 G3 — Exact summary revision expectation correction

Owner candidate `c9d64d0133a7f760f2d7bdf41c9404fd35572fdf`, tree `fbeaa09fb6e19d6bfde0a931255fa8a8fe1c03b9`:
Ruff PASS; 1 failed, 6 passed in 15.81 seconds. The fresh-process
preparation witness reached the final ActivitySummary equality assertion.
Both preauthorization EOF checks and exact workspace no-write checks,
copy, draft creation, canonical graph equality, revision sequence (1, 2),
and read-only plan reopening passed. The final source byte and profile
assertions after the failing line have not yet executed.

The saved pre-draft ActivitySummary necessarily has revision 1. The
authorized draft creates revision 2, so comparing the complete current
summary tuple against the unchanged pre-draft tuple was incorrect.
Use dataclasses.replace on the exact original target summary with
snapshot_revision=2. Require exact equality of the entire ordered
population, including all other target and source summary fields.
Do not normalize away revisions, compare only selected identifiers,
or derive the expected summary from the observed post-write state.
Retain all original graph, history, workspace delta, and actor checks.

No production change; the guided EOF repair is unchanged. Hosted
[CI 47713692665](https://github.com/Paper-Data-Suite/pds-concord/actions/runs/47713692665)
failed all sixteen jobs. The final full fixed-after witness and 116-case
installed matrix remain pending. No freeze, merge, or release approval.
