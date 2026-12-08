# #180 R1-A — deterministic baseline crash characterization

## Frozen target and scope

Production baseline `db0e6f1e7ed467e58818133780e3a358c74373b7`, tree
`a3f831c170aa63420c9c2349d939e6c13f50bf0e` (#155 merged main). Corbeau A156-01, A156-05,
A156-06 and A156-18 are tracked by #180. The original crash workspace
was lost; this is a **new experiment**, not a recovery or replacement of
that evidence. No production change in R1-A. Execution pending owner
receipt; do not claim reproduction until the witness actually completes.

The opt-in `tests/issue180_crash_witness.py` uses the existing checked-in
evidence-only Activity/Session fixture and real Core class metadata and
canonical storage. It creates new synthetic workspaces only, stops a real
child process at specific boundaries using test-only wrappers (no exception
simulation), then the parent kills it, preserving the original workspace.
A second live writer attempts a commit while the child is paused. The
unlocked diagnostic attempt uses a *copy* of the crash workspace after
the known child has exited; this is not a product repair or general
instruction to remove locks. The original crash bytes remain untouched.

| Boundary | Expected frozen-baseline observation |
|---|---|
| Lock acquired, before history validation | Valid current graph, stale lock; retry blocked until diagnostic copy unlock |
| Session revision 2 durable | Current revision 1; orphan record and lock; even unlocked retry refuses |
| Snapshot 2 durable, before pointer publish | Current revision 1; orphan snapshot and record and lock; even unlocked retry refuses |
| Pointer atomically published, before final verification | Current revision 2, durable committed graph; stale lock blocks until diagnostic copy unlock |
| Planted malformed future snapshot | Current graph read succeeds if pointer chain valid; full history enumeration fails; write fails closed |

A156-06 requires this precise read/history/write distinction: the exact
current reader follows only the committed pointer chain, while full
history enumeration parses future files. Do not infer unreadability of
all teacher menus solely from a write failure.

Test-only stop points deliberately do not kill in the middle of a partial
file write, inside temporary-pointer creation, initial work creation,
packet rendering, or during recovery. These are next slices, not passed
cases. This slice proves the smaller canonical boundary, not yet the
full render recovery. It is an explicit source execution, not a wheel
or physical power-loss witness. Windows and Linux receipt evidence must
be recorded separately. The script is not auto-collected by pytest, so
baseline defect assertions will not become a permanent requirement for
fixed production behavior.

## Execution

From an exact clean checkout with admitted Core installed and Python
assertions enabled, run Ruff and then:

```powershell
$env:PYTHONPATH = (Get-Location).Path
& .\.venv\Scripts\python.exe tests/issue180_crash_witness.py --output (
    Join-Path $env:LOCALAPPDATA (
        "PDS-Acceptance\Issue180\R1A-" + (Get-Date -Format "yyyyMMdd-HHmmss")
    )
)
```

Output must be a new external directory. Retain receipt.json, each
boundary marker, child log, before/after SHA-256 inventories, original
synthetic workspace, and separate diagnostic copy. A completed
BASELINE_CHARACTERIZED receipt indicates the expected *failure* was
witnessed, not that recovery is working. No new hosted CI required for
this initial experiment.

## Recovery design constraints for R1-B onward

1. The current pointer is the sole authority. Validate committed bytes
   and predecessor chain; no guessing at malformed committed state and
   no automatic selection of an unpublished snapshot.
2. Separate live writer, provably inactive local writer, ambiguous or
   legacy owner, committed state, unpublished bytes, and derived state.
   Age/PID alone cannot prove liveness (PID reuse, host identity,
   remote/cloud/unknown owners). Design shared race-safe exclusion for
   recovery and ordinary writers; never unlink an active lock.
3. Read-only diagnosis must remain read-only. Any repair requires an
   explicit plan, identity/digest recheck under exclusion, authorization,
   durable preservation of uncertain bytes and a receipt. No rewriting
   immutable committed records; no unverified roll-forward. Recovery
   itself must tolerate interruption and retry.
4. Only after explicit design review and failing-before receipt, add a
   supported recovery service and user-facing diagnostics. Reproduce
   controlled termination at additional boundaries, including first
   commit and partial writes, before fixed-after acceptance. Check
   actual packet generation and independent competing processes; preserve
   exact historical graph and allowed deltas. Do not silently repair
   corrupt committed state or touch Core-owned paths.
5. Scope sibling library and publication locks independently; do not
   assume all lock protocols are identical. Coordinate R5 teacher-facing
   progress and resume behavior. Both auditors reverify under #187.

Open questions: durable recovery plan/journal location and compatibility,
cross-platform exclusion and legacy lock authorization, classification
of incomplete files and committed-vs-uncommitted history, exact scope
of diagnostics and UI. No product design has yet been accepted.

## R1-A1 — Windows interpreter identity correction

The first Windows execution stopped at the marker PID assertion before any
stage completed. A Windows venv redirector may have a different PID from
the actual Python interpreter. The revised witness records both writer
PID and parent PID, verifies direct process ancestry, pins a Windows
process handle with termination/query/synchronization rights, terminates
the actual writer with exit code 137, waits for it and verifies that code.
POSIX continues to require the direct child PID and SIGKILL exit -9. A
bounded child watchdog exits 124 if a harness is abandoned; that code
cannot constitute a successful witness. No production change or crash
qualification claim. Preserve the first failed attempt separately; a
previous unbounded child may still be paused in its disposable workspace.
