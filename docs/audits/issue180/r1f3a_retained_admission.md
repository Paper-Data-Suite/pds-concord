# R1-F3A — durable plan reconstruction and historical receipts

R1-F2 accepted at 388ea809eb079c3e983efac3ad16edf381e15d28 /
6049ee7ad9cabdd4a462a42a3f263b4544f29774; Windows 205/211,
six environmental symlink skips; Debian ext4 211/211; no restart
deprecation warnings. Issue comment 7662397589.

Load the single active admission, or an explicitly named historical
transaction, without creating any files. Strict JSON, typed field
validation, recognized path/entry classes, action scope, work/token/path
binding, canonical round-trip equality and exact plan digest are
required. Unknown, malformed, partial, ambiguous or copied-workspace
admissions are refused. Retained admission is evidence, not authentication
or new authority. The operator must explicitly renew the reviewed digest,
same attributed actor and exclusive local custody for live replay;
the existing replay executor revalidates under the kernel guard.

Historical receipt lookup is independently read-only. It verifies the
named archive's full deterministic journal chain and all preservation
copies, without applying historical removal actions to the live
namespace. A later committed revision or separate active recovery
does not invalidate a previous receipt. This verifies retained evidence,
not the current academic graph or externally authenticated provenance.

Five actual second-death witnesses reuse the pinned interpreter helper:
first terminate the initial recovery at complete admission, then start
a separate process which reconstructs the plan and terminates during
replay at start, copy, academic unlink, fence unlink or archive rename.
Reconstruct and finish or verify completed archive; verify subsequent
commit and catalog rebuild. Additional witnesses cover exact admission
round trip, renewed approval, malformed admissions, copied workspace,
historical lookup after later commit and concurrent active recovery,
and damaged archives. Expected 26 new cases, 237 focused total.

This slice does not automatically repair partial admission or copy
bytes, legacy fences, unrelated orphans or ambiguous initial creation.
Those cases remain blocked, with their evidence retained. Additional
reviewed resolution paths, actual Python 3.14, physical/installed and
broader integration qualification remain outstanding. No power-loss,
hostile namespace or remote/sync guarantees. No hosted CI or release.
