# #155 E1b — historical snapshot reader invocation correction

Owner's local run of `c565e4384ba8306909a27d00399b7789aca52782` (tree `d733f351c8f516454f56fccefb3422ae7169527c`) passed
Ruff, then failed the connected witness after 293.21 s call and
295.76 s total. Native Cluster Score successor, explicit second
publication, retained individual Score, both revision projections
and the original immutable publication/manifest bytes passed before
the historical graph read raised TypeError. Withdrawal and subsequent
assertions were not reached.

The public historical load_record_graph_at_snapshot(root, work,
snapshot_revision) does not accept standards_library. Its implementation
materializes the requested immutable snapshot, verifies its chain and
record digests and structurally validates the graph independently of
current.json and the current Standards library. The current-graph
reader separately enforces live Standards context. Remove only the
unsupported keyword; retain exact loaded graph, revision and digest
equality with the originally captured graph. No production change,
weakened assertion or change in academic state.

Hosted CI 47587076922 completed with 16 failed jobs. Inspected full
Ubuntu/Python 3.11/Core 0.6.7 job 145884511034 reported the same
TypeError, 4290 passed, 1 skipped and 1 failed. Other logs not
individually inspected. Remaining sharing-history and Stop Sharing
menu anchors were checked against source. Exact corrected-head
connected execution and hosted CI remain required. E1b is open.
