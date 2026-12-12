# R1-E3B — guarded finalization and archive publication

R1-E3A qualified at 33ba1d3d6cb18a345336005c99390366f3968020 /
96e2a21b789ad9e67380e4fe60405d1b43f50127, Windows 141/147, six
environmental symlink skips, Debian ext4 147/147. #180 comment 7659221194.

Fresh finalization reacquires the existing common guard, verifies exact
approved admission, execution start, preservation receipt and complete
journal tree, source/destination fingerprints, action scope and committed
closure/strict history. Persist completion.json before any original fence
removal. Remove only the exact reviewed prepared/publication/write fence
in that order, checking the corresponding preservation copy and original
identity/hash immediately before unlink. Verify closure/strict history
again and persist finalization.json with verified_ready_for_archive.
No active journal receipt by itself unlocks ordinary writes.

Publish the entire active state/recovery directory by atomic no-replacement
rename to state/recovery-history/<transaction-token>/ (retains the original
token child so journal bytes and original relative references remain intact).
This rename is the active-gate release boundary. Linux uses
renameat2(RENAME_NOREPLACE), Windows os.rename (refuses existing targets),
no cross-device copy/delete fallback. Synchronize both parent directories
where supported. A failure after rename may mean logically completed
recovery with uncertain durability; inspect both paths, never blindly retry.
Completion/finalization records and all preserved bytes remain in the archive.
Archive history is opaque to canonical inventory; unsafe archive root
blocks ordinary writes. No archive deletion or automatic catalog rewrite.

Initial restart, advancing and published-state recovery followed by a
subsequent commit/catalog rebuild, and a second advancing recovery are
qualification targets. Initial pristine evidence remains conservative when
prior recovery history exists; repeated interrupted initial creation after
archival, owner-only/legacy fences, partial admission/execution/finalization
replay and archive discovery/retention/backup compatibility remain later
work. No hostile writer/remote/sync or power-loss guarantee; Windows
directory durability is not established. All witnesses use synthetic data.

No hosted CI or release dispatch. R1-F must qualify actual forced process
termination at every durable boundary and safe resume/idempotent replay.
