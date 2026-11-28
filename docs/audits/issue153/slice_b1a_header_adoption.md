# #153 B1a — shared header renderer adoption

Core 0.6.7 admission passed at `9343e85c1fecc42926bc36fa7d3e751fff775d6c`:
official wheel SHA-256 verified, 109 installed package files matched
wheel bytes, pip check passed, all seven declared v1 capabilities and
public header/parser/noninteractive Notes probes passed. 114 Concord
regressions passed in 2.92 s and the working tree remained clean.

All existing menu_ui.print_menu_header callers now delegate to the
public Core header when its v1 header capability is declared. No local
ANSI, stream/VT or header-validation implementation. The adapter checks
contract version and token before loading the public renderer. Only a
missing exact contract module on Core 0.6.6 is treated as pre-contract;
import failures in conformant Core, unsupported contracts, missing
tokens or malformed interfaces are explicitly labeled unavailable.
The legacy plain display remains usable. Renderer validation rejects
invalid titles/context without echoing the rejected label. Unexpected
execution failures in the capability function/renderer are not
silently caught as missing capabilities.

The no-title root gets Main Menu. Existing legacy title callers are
retained except the identified multiline status picker; its exact
identity/status lines move into explicit local body text, also visible
on Help. No selection, confirmation, currentness or storage change.
Existing dynamic Activity title and task/context callers remain for
B1b caller audit; the adapter alone is not the full B1 context gate.
No Notes capability enabled. No dependency range change.

12 new cases: real installed Core plain/captured output and label
validation (four real-Core cases skip only on genuine 0.6.6), root,
legacy fallback, broken/unsupported capability, result acknowledgment
and picker body/help. Synthetic negative capability cases are consumer
witnesses only; real renderer tests use actual installed Core, not a
stub. B1b must qualify caller-owned context and B2 actual NO_COLOR/TTY
Windows/0.6.6 compatibility before B closure.
