# R1-I-C — teacher-facing recovery routing

Parent: accepted R1-I-B2b1-R1 5aef61b30eb24ebec4e283ec9e83d7daff6cf3f7.
Findings: R8-5 and R8-15.

Ordinary canonical writes now distinguish unresolved transaction, recovery
journal, archive-namespace and existing write-fence refusals via
ConcordStorageRecoveryRequiredError (a storage conflict subclass). Existing
guard busy/unavailable and partial-save exceptions remain distinct. No
storage transaction, packet format or recovery authorization change.

Teacher menus follow explicitly chained typed causes rather than arbitrary
exception text. A competing or inaccessible guard does not establish a
dead writer, and an incomplete write does not establish that a save failed
or that earlier work was lost. Publication reported by a partial-save
exception is distinguished from final verification. Completed PDFs and
previous route-preparation progress are reported independently of academic
save status. The generation, complete render, single render and resume
entry points direct canonical failures to Storage Recovery rather than
blind generation or rendering retries. Ordinary route reconciliation and
render failures retain their existing same-generation paths; an unknown
lifecycle failure requires inspection before another attempt. General
write menus retain the stale-revision prompt for ordinary storage conflicts.

Read-only Storage Recovery can propose a plan even while another process
is saving. The teacher summary no longer declares that a writer died;
close competing apps, pause sync, check again and use existing guarded
approval before writes. Guard refusal at the recovery menu receives the
same specific guidance.

Qualification: native synthetic guard and retained-fence/intent/journal
refusal, four packet entry-point boundaries, real single/complete packet
render with PDF output and guard, pending evidence, pre/post-publication
faults, ordinary render failure; actual resume of interrupted route
preparation, partial-save precedence and no message/context inference;
read-only recovery summary while guard held. No real student data.
This batch changes guidance, not earlier recovery procedures or the
external route-reconciliation protocol. Native qualification and independent
corrective review remain required.
