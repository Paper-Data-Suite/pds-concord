# R1-E3A — verified preservation and canonical reconciliation

R1-E2 qualified at b041eb2d782889b15b98a954d82db497c1d02459 /
9f6e1c3e72d432468865fd71f517bffad174294d, Windows 130/136,
six host symlink skips; Debian ext4 136/136. See #180 comment 7574638232.

Fresh execution only. Require exact approved plan and admission bytes,
reacquire existing guard, reject nonfresh or unsafe recovery namespace,
rederive the entire plan with only the independently checked journal
namespace excluded. Compare state directory stable identity and normalize
only its admission-induced metadata changes; all other entries exact.
Persist immutable execution.started.json before any copies. Exclusive
create exact destination directories and files, synchronize as supported,
verify destination size/hash and original source identity/hash. Verify
all copies before any removal, including copies of original fence and
phase files. Remove only plan-listed unpublished files and exact empty
orphan directories, never recursively. Recheck destination and source
immediately before each unlink. Keep all original phase/fence files.

Reinventory retained canonical namespace, compare identities and hashes,
validate full committed closure and strict write history (or empty
initial state without pointer/marker), verify preservation copies and
journal bytes. Persist and verify preservation.json with status
preserved_pending_finalization. This is NOT a completion receipt; ordinary
writers/catalog remain blocked by the recovery namespace and old fences.
No restart/resume, completion interpretation, fence release, or legacy
recovery yet. Failed execution remains pending, never blindly retried.
Assumes exclusive local custody throughout; no hostile namespace race,
remote/sync filesystem or power-loss guarantee. Derived contents remain
opaque. No external production data is used by qualification.
