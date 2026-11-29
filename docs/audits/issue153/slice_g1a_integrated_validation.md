# #153 G1a — integrated validation candidate

## F scoped acceptance

Repair 1 `401f9d450c1f82cbd57f2f2f046740d907e4499d`,
tree `1f3dcceeef90329389b5fd3418a6e916b5dfc42e`:
Core 0.6.7 218/218 passed in 4.36 s, all 22 F cases;
Core 0.6.6 199 passed, 19 intentional capability-only skips in 3.65 s.
Ruff and strict Mypy passed unchanged, exact tree clean. Actual
Core Notes save/cancel, Activity association and workspace-change
return passed in synthetic workspaces. This is scoped source-tree
consumer acceptance using released Core; not final wheel acceptance.
No physical cross-device synchronization claim.

## G1a validation design

The historical Core 0.6.6 constants and every existing installed smoke
contract are retained. The verifier admits only the two independently
authenticated official release filenames, SHA-256 pins, metadata and
ZIP integrity; when a wheel and --installed are supplied it also
checks the exact imported version/location and installed package bytes.
The source development dependency range and distribution version
remain unchanged.

The canonical validator accepts the selected Core wheel, verifies the
actual installed package against it, and runs all existing source/static/
build/docs/package checks. On Core 0.6.7 the caller must additionally
supply --legacy-core-wheel (exact 0.6.6) for every previously pinned
installed smoke, including #136. The original single-wheel invocation
continues to work with 0.6.6. No historical smoke is removed or silently
repurposed. The new #153 smoke builds on the existing candidate wheel,
installs both actual wheels in a clean temporary environment, executes
outside the checkout using -I and synthetic injected input, verifies
legacy fallback or actual Core 0.6.7 attached Notes save/cancel and
preservation of Activity state. It never replaces a Core service.

CI expands the existing eight OS/Python lanes to both official releases
(16 total). Each retains source compatibility coverage; the prior
complete lanes remain complete on both releases. Legacy assets remain
authenticated; modern complete lanes use the legacy artifact for the
historically pinned installed gates.

## Dispositions

A–E targeted acceptance is preserved; B1/B2 includes actual released
Core renderer and live Windows VT/NO_COLOR/TERM=dumb evidence.
F1–F3 scoped tests and actual source-tree consumer round trips passed;
F4 workspace switch and failure return passed, but adversarial
return/durability and changed-class/work cases warrant final review.
A1 final prompt inventory, remaining C/D/E matrix reconciliation,
independent review, full local canonical validation and 16 CI jobs
are outstanding. G1a is a candidate, not final issue acceptance.
No merge, tag, dependency change, or release authorization.


## G1a return-handling review

The initial F gate established actual Core round trips, not every typed
return permutation. The follow-up G1a candidate pins exactly the caller's
resolved active workspace in the public request and revalidates active
selection around input. This closes a startup window in which Core could
otherwise resolve a different workspace after the caller supplied its
Activity context. Core still owns cancellation and Notes writes; no
locking, synchronization, replacement parser or Notes store is added.
This is not a guarantee against arbitrary external filesystem races.
A committed non-Notes scope is reported as such (not as a Notes save);
storage-read failure after Notes discards the Activity instead of leaking
a raw error or restoring a stale selection.

Eleven additional tests: seven actual public typed-result consumer
witnesses, two unverified-return consumer witnesses, an actual Core
workspace switch at the save boundary, and an actual Notes return with
injected caller storage-read failure. Consumer witnesses inject only
the callable boundary, not Core's records or services. These are
pending qualification; the original 22 F cases remain required.
