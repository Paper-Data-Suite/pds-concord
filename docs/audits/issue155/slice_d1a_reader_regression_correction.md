# #155 D1a — empty canonical library regression correction

Candidate `d0372cbf710f3c564b3fc9ceabdd89034825b739` (tree `8ac1cda7ae2b9fda3f9349e230056b5bc2bf1f44`): owner focused
run 25 passed, 2 failed in 14.75 s. The script stopped before local
connected qualification. Both failures were in the newly introduced
negative mixed/standards-based fixture. The production reader now
loads the real canonical Core Standards library; when the persisted
library is absent, both admitted Core releases (0.6.6 and 0.6.7)
return an empty StandardsLibrary rather than None. Concord rejects the
missing required profile through ConcordStorageGraphIntegrityError.
The test incorrectly expected ConcordStorageValidationError.

The correction asserts the empty library and the exact structured
standards.profile.missing diagnostic for the same Activity and
standards_profile_id field, on every reader. Existing read-only delta
and populated-library positive checks are retained. No production
changes beyond the prior seven-reader repair; no lowered validation
or broadened exception acceptance.

Hosted run 47541488264 completed unsuccessfully (16 failed jobs).
The inspected Ubuntu 3.13/Core 0.6.7 compatibility job 145740515549
reports exactly the same two test failures, 4275 passed and one
platform-specific skip; the complete connected journey passed in
that lane. Other job logs not individually inspected at authoring.
Exact corrected-head focused, connected and hosted qualification
remain required. D1a is not yet closed.
