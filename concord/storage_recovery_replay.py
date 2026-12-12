"""Guarded replay of a fully admitted, verified recovery (#180 R1-F2).

No overwrite or inferred authorization. Partial admission and damaged copies
remain blocked; replay requires the original exact plan and approval.
"""

from __future__ import annotations

import os
from pathlib import Path

from concord.storage import (
    _fsync_directory_if_supported,
    _validate_canonical_write_history,
    _write_exclusive,
    load_work_snapshot,
)
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import (
    _identity,
    _inventory_without_recovery,
    _safe_ancestors,
)
from concord.storage_recovery_execution import (
    _directory_identity,
    _regular_bytes,
    _source_bytes,
    _verified_copy,
)
from concord.storage_recovery_finalization import (
    RecoveryCompletion,
    RecoveryFinalizationUncertain,
    _digest,
    _rename_no_clobber,
)
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_journal import RecoveryApproval, _check_approval
from concord.storage_recovery_plan import RecoveryPlan, RecoveryPlanBlocked
from concord.storage_recovery_restart import (
    RestartAssessment,
    _assess,
    _exists,
    _expected_journal,
    _journal_inventory,
)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _sync_verified(path: Path, data: bytes) -> None:
    # A complete byte sequence after process death need not have reached fsync.
    # Open existing bytes without truncation, verify the descriptor identity,
    # synchronize, and verify again. Never write through this descriptor.
    raw, identity = _regular_bytes(path)
    _require(raw == data, "recovery.replay.sync_bytes_changed")
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        opened = os.fstat(fd)
        current = path.lstat()
        _require(
            os.path.samestat(current, opened)
            and _identity(current) == identity
            and opened.st_size == len(data)
            and opened.st_nlink == 1,
            "recovery.replay.sync_identity_changed",
        )
        os.fsync(fd)
    finally:
        os.close(fd)
    _require(_regular_bytes(path) == (data, identity),
             "recovery.replay.sync_bytes_changed")
    _fsync_directory_if_supported(path.parent)


def _record(path: Path, data: bytes) -> None:
    if not _exists(path):
        _write_exclusive(path, data)
    _sync_verified(path, data)


def _parents(transaction: Path, destination: Path) -> None:
    for parent in reversed(destination.parents):
        if parent == transaction or transaction not in parent.parents:
            continue
        _safe_ancestors(parent.parent)
        if not _exists(parent):
            parent.mkdir(mode=0o700)
        _safe_ancestors(parent)
        _require(parent.is_dir(), "recovery.replay.destination_parent")
        _fsync_directory_if_supported(parent.parent)


def _strict_history(
    root: str | Path, state: Path, plan: RecoveryPlan
) -> None:
    if plan.current_revision is None:
        _require(
            not _exists(state / "current.json") and not _exists(state / "work.json"),
            "recovery.replay.initial_not_empty",
        )
        _validate_canonical_write_history(root, plan.work, None)
    else:
        snapshot, digest = load_work_snapshot(root, plan.work, plan.current_revision)
        _require(
            digest == plan.current_snapshot_sha256,
            "recovery.replay.snapshot_changed",
        )
        _validate_canonical_write_history(root, plan.work, snapshot)
    # Re-sync retained directories, including parents of earlier unlinks.
    for name, item in _inventory_without_recovery(state).items():
        if item.kind == "directory":
            _fsync_directory_if_supported(state / name)


def resume_recovery(
    workspace_root: str | Path,
    plan: RecoveryPlan,
    approval: RecoveryApproval,
    *,
    standards_library: object | None = None,
) -> RecoveryCompletion:
    """Resume exact, verified admitted state under one existing kernel guard.

    No fresh admission, no partial-byte repair, and no historical replay
    after later canonical changes. A matching archived state is a no-op.
    Caller must re-attest exclusive local custody via the original approval.
    """
    _check_approval(plan, approval)
    state = work_root(workspace_root, plan.work) / "state"
    started = False

    def assess() -> RestartAssessment:
        return _assess(workspace_root, plan, approval, standards_library)

    try:
        with exclusive_local_guard(state / ".locks" / "canonical.guard", create=False):
            assessment = assess()
            records, copies = _expected_journal(plan, approval)
            archive_root = state / "recovery-history"
            archive = archive_root / plan.transaction_token
            result = RecoveryCompletion(
                plan.sha256, _digest(records["completion.json"]),
                _digest(records["finalization.json"]),
                archive.relative_to(state).as_posix(),
            )
            if assessment.phase == "archived":
                return result
            _require(
                assessment.phase != "blocked", "recovery.replay.blocked",
            )
            active = state / "recovery"
            transaction = active / plan.transaction_token
            entries = {entry.relative_path: entry for entry in plan.entries}
            started = True
            _record(transaction / "admission.json", records["admission.json"])
            _fsync_directory_if_supported(active)
            _fsync_directory_if_supported(state)
            _record(
                transaction / "execution.started.json",
                records["execution.started.json"],
            )
            # Phase 1: complete all planned copies, including original fences.
            # Existing copies must match and are re-synchronized, never replaced.
            for action in plan.actions:
                if action.destination is None:
                    continue
                entry = entries[action.source]
                destination = state / action.destination
                _parents(transaction, destination)
                if not _exists(destination):
                    raw = _source_bytes(state, entry)
                    _write_exclusive(destination, raw)
                _verified_copy(destination, entry)
                _sync_verified(destination, _regular_bytes(destination)[0])
            assessment = assess()
            statuses = {item.source: item.status for item in assessment.actions}
            _require(
                all(
                    statuses[a.source] in {"copied", "removed"}
                    for a in plan.actions if a.destination is not None
                ),
                "recovery.replay.copies_incomplete",
            )
            # Phase 2: remove only outstanding academic files and empty dirs.
            for action in plan.actions:
                if (
                    action.kind == "finalize_fence"
                    or statuses[action.source] == "removed"
                ):
                    continue
                entry = entries[action.source]
                source = state / action.source
                if action.kind == "preserve_file":
                    assert action.destination is not None
                    _verified_copy(state / action.destination, entry)
                    _source_bytes(state, entry)
                    source.unlink()
                else:
                    _safe_ancestors(source)
                    _require(
                        _directory_identity(_identity(source.lstat()))
                        == _directory_identity(entry.identity),
                        "recovery.replay.directory_changed",
                    )
                    source.rmdir()
                _fsync_directory_if_supported(source.parent)
            assessment = assess()
            statuses = {item.source: item.status for item in assessment.actions}
            _require(
                all(
                    statuses[a.source] == "removed"
                    for a in plan.actions if a.kind != "finalize_fence"
                ),
                "recovery.replay.academic_removal_incomplete",
            )
            _strict_history(workspace_root, state, plan)
            _record(transaction / "preservation.json", records["preservation.json"])
            assess()
            # Phase 3: persist completion before any remaining fence removal.
            _record(transaction / "completion.json", records["completion.json"])
            assessment = assess()
            statuses = {item.source: item.status for item in assessment.actions}
            for action in plan.actions:
                if (
                    action.kind != "finalize_fence"
                    or statuses[action.source] == "removed"
                ):
                    continue
                entry = entries[action.source]
                assert action.destination is not None
                _verified_copy(state / action.destination, entry)
                _source_bytes(state, entry)
                source = state / action.source
                source.unlink()
                _fsync_directory_if_supported(source.parent)
            assessment = assess()
            _require(
                all(item.status == "removed" for item in assessment.actions),
                "recovery.replay.fence_removal_incomplete",
            )
            _strict_history(workspace_root, state, plan)
            _record(transaction / "finalization.json", records["finalization.json"])
            assessment = assess()
            _require(
                assessment.phase == "ready_to_archive", "recovery.replay.not_ready",
            )
            if not _exists(archive_root):
                archive_root.mkdir(mode=0o700)
            _safe_ancestors(archive_root)
            _require(
                archive_root.is_dir()
                and archive_root.lstat().st_dev == active.lstat().st_dev
                and not _exists(archive),
                "recovery.replay.archive_unsafe",
            )
            _fsync_directory_if_supported(state)
            _fsync_directory_if_supported(active)
            # Ensure no missing journal record or preservation copy before rename.
            inventory = _journal_inventory(transaction, records, copies)
            _require(
                set(records) | set(copies) <= set(inventory),
                "recovery.replay.archive_incomplete",
            )
            _rename_no_clobber(active, archive)
            _fsync_directory_if_supported(archive_root)
            _fsync_directory_if_supported(state)
            _require(
                assess().phase == "archived", "recovery.replay.archive_unverified",
            )
            return result
    except (ConcordStorageError, OSError, ValueError) as error:
        if started:
            raise RecoveryFinalizationUncertain(
                "recovery.replay.uncertain; retain active and archived evidence"
            ) from error
        raise
