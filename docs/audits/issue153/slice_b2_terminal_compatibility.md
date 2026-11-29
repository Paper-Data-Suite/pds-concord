# #153 B2 — terminal compatibility qualification

B1c passed 339/339 tests in 4.58 s (34 new), strict Mypy and Ruff
unchanged, clean exact commit `d389c0cece0e56c1f55c3daf05bfc988eccffca6`,
tree `5e27010463848d0a1901afef1fa066bd95b1dd6c`.

No production renderer changes in B2. Seven new tests use the installed
Core release, not a replacement or simulated Core implementation:
release-boundary identification, three real redirected subprocesses,
NO_COLOR and TERM=dumb with a TTY-like output stream, and a failed
isatty probe. The latter three use controlled stream fixtures and are
not evidence of actual console capability. Existing B1 tests remain
preservation gates; four explicitly skip on authentic 0.6.6, where
the contract does not exist. B1b/B1c run without skipping.

Local qualification must additionally exercise the actual Windows
console, with a live header under automatic color, NO_COLOR and
TERM=dumb. A read-only console-mode observation and recording-forwarding
stream can compare actual emitted sequences without changing console
mode. If the terminal is not a TTY, do not claim live ANSI acceptance.
The separately installed official 0.6.6 wheel in a disposable venv
qualifies actual pre-contract behavior; never downgrade the primary
0.6.7 environment or inject source into an installed Core package.
Verify wheel identity and pip check. Existing 0.6.6 verifier is unchanged.
The supported dependency range remains unchanged; full dual-release
validator and cross-platform CI are G1. Actual qualification pending.
