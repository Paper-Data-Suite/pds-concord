"""Finish a freshly preserved recovery under the existing local guard.

The active namespace remains a write gate until its entire verified journal
is archived without replacement. Interrupted finalization is not replayed here.
"""

from __future__ import annotations

import ctypes
import hashlib
import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from concord.storage import _fsync_directory_if_supported, _write_exclusive
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import (
    _POINTER_TEMP,
    _expected,
    _safe_ancestors,
    _unsafe,
)
from concord.storage_recovery_execution import (
    PreservationReceipt,
    _regular_bytes,
    _source_bytes,
    _verified_copy,
    _verify_reconciled,
)
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_journal import (
    JournalAdmission,
    RecoveryApproval,
    _check_approval,
    _journal_bytes,
)
from concord.storage_recovery_plan import RecoveryPlan, RecoveryPlanBlocked
from concord.storage_serialization import canonical_json_bytes

_FENCES = (
    ".locks/transaction.prepared.json",
    ".locks/transaction.publication.json",
    ".locks/write.lock",
)


@dataclass(frozen=True, slots=True)
class RecoveryCompletion:
    plan_sha256: str
    completion_sha256: str
    finalization_sha256: str
    archive_relative_path: str


class RecoveryFinalizationUncertain(ConcordStorageError):
    """Inspect active and archived evidence before any further action."""


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _present(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _rename_no_clobber(source: Path, destination: Path) -> None:
    """Atomic directory rename without replacement; no copy/delete fallback."""
    if sys.platform == "win32":
        # Windows os.rename raises if the destination already exists.
        os.rename(source, destination)
        return
    if sys.platform != "linux":
        raise RecoveryPlanBlocked("recovery.finalize.platform_unsupported")
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as error:
        raise RecoveryPlanBlocked("recovery.finalize.noreplace_unavailable") from error
    rename.argtypes = [
        ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    # AT_FDCWD=-100, RENAME_NOREPLACE=1 on Linux.
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def _check_action_scope(plan: RecoveryPlan) -> None:
    _require(
        re.fullmatch(r"[0-9a-f]{32}", plan.transaction_token) is not None,
        "recovery.finalize.token_invalid",
    )
    entries = {e.relative_path: e for e in plan.entries}
    _require(
        len(entries) == len(plan.entries)
        and len({a.source for a in plan.actions}) == len(plan.actions),
        "recovery.finalize.duplicate_action",
    )
    fences = tuple(a.source for a in plan.actions if a.kind == "finalize_fence")
    temporary_actions = tuple(
        action for action in plan.actions
        if _POINTER_TEMP.fullmatch(action.source)
    )
    ordinary_count = len(plan.actions) - len(temporary_actions)
    _require(
        fences == tuple(name for name in _FENCES if name in entries),
        "recovery.finalize.fence_scope",
    )
    if plan.mode == "pointer_cleanup":
        _require(
            not fences and ordinary_count == 0 and bool(temporary_actions)
            and plan.current_revision is not None
            and plan.current_snapshot_sha256 is not None,
            "recovery.finalize.pointer_cleanup_scope",
        )
    else:
        _require(_FENCES[-1] in fences, "recovery.finalize.fence_scope")
        if plan.mode == "owner_only":
            _require(
                fences == (_FENCES[-1],) and ordinary_count == 1,
                "recovery.finalize.owner_only_scope",
            )
        elif plan.mode == "publication_only":
            _require(
                fences == _FENCES[1:] and ordinary_count == 2
                and plan.current_revision is not None,
                "recovery.finalize.publication_only_scope",
            )
        else:
            _require(_FENCES[0] in fences, "recovery.finalize.prepared_required")
    prefix = f"recovery/{plan.transaction_token}/preserved/"
    for action in plan.actions:
        path = PurePosixPath(action.source)
        _require(
            not path.is_absolute() and path.as_posix() == action.source
            and ".." not in path.parts and "\\" not in action.source
            and ":" not in action.source and action.source in entries,
            "recovery.finalize.unsafe_source",
        )
        entry = entries[action.source]
        _require(entry.classification != "committed", "recovery.finalize.committed")
        if _POINTER_TEMP.fullmatch(action.source):
            _require(
                action.kind == "preserve_file"
                and entry.classification == "pointer_temp"
                and plan.current_revision is not None
                and plan.current_snapshot_sha256 is not None,
                "recovery.finalize.pointer_temp_scope",
            )
        if action.kind == "remove_empty_directory":
            _require(
                action.source.startswith("records/")
                and _expected(path.parts) == "directory"
                and action.destination is None,
                "recovery.finalize.directory_scope",
            )
        else:
            _require(
                action.kind in {"preserve_file", "finalize_fence"}
                and _expected(path.parts) == "file"
                and action.destination == prefix + action.source
                and action.sha256 == entry.sha256
                and action.byte_size == entry.byte_size
                and entry.sha256 is not None and entry.byte_size is not None,
                "recovery.finalize.file_scope",
            )
            if action.kind == "preserve_file":
                _require(
                    action.source == "work.json"
                    or action.source.startswith(("records/", "snapshots/"))
                    or _POINTER_TEMP.fullmatch(action.source) is not None,
                    "recovery.finalize.academic_scope",
                )


def _verify_tree(root: Path, files: set[str]) -> None:
    """Check exact known children without descending into unknown objects."""
    directories = {
        parent.as_posix()
        for filename in files for parent in PurePosixPath(filename).parents
    }
    for name in sorted(directories):
        directory = root / name
        _safe_ancestors(directory)
        _require(directory.is_dir(), "recovery.finalize.directory_missing")
        expected = {
            PurePosixPath(child).name for child in files | directories
            if child != "." and PurePosixPath(child).parent.as_posix() == name
        }
        _require(
            {p.name for p in directory.iterdir()} == expected,
            "recovery.finalize.unexpected_journal_content",
        )


def _verify_preservation(
    state: Path, plan: RecoveryPlan, approval: RecoveryApproval,
    admission: JournalAdmission, preservation: PreservationReceipt,
) -> tuple[Path, set[str]]:
    transaction = state / "recovery" / plan.transaction_token
    _safe_ancestors(transaction)
    _require(
        {p.name for p in transaction.parent.iterdir()} == {plan.transaction_token},
        "recovery.finalize.unexpected_transaction",
    )
    files = {"admission.json", "execution.started.json", "preservation.json"}
    entries = {entry.relative_path: entry for entry in plan.entries}
    preserved = []
    for action in plan.actions:
        if action.destination is not None:
            path = state / action.destination
            files.add(path.relative_to(transaction).as_posix())
            preserved.append({
                "source": action.source,
                "destination": action.destination,
                "sha256": action.sha256,
                "byte_size": action.byte_size,
            })
    _verify_tree(transaction, files)
    admission_data = _journal_bytes(plan, approval)
    _require(
        _regular_bytes(transaction / "admission.json")[0] == admission_data
        and admission.plan_sha256 == plan.sha256
        and admission.journal_sha256 == _digest(admission_data)
        and admission.relative_path
        == (transaction / "admission.json").relative_to(state).as_posix(),
        "recovery.finalize.admission_mismatch",
    )
    start_data = canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_execution_started",
        "plan_sha256": plan.sha256,
        "admission_sha256": admission.journal_sha256,
    })
    _require(
        _regular_bytes(transaction / "execution.started.json")[0] == start_data,
        "recovery.finalize.start_mismatch",
    )
    expected = canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_preservation",
        "status": "preserved_pending_finalization",
        "plan_sha256": plan.sha256,
        "admission_sha256": admission.journal_sha256,
        "execution_sha256": _digest(start_data),
        "current_revision": plan.current_revision,
        "current_snapshot_sha256": plan.current_snapshot_sha256,
        "original_fences_retained": True,
        "preserved": preserved,
    })
    _require(
        _regular_bytes(transaction / "preservation.json")[0] == expected
        and preservation.plan_sha256 == plan.sha256
        and preservation.admission_sha256 == admission.journal_sha256
        and preservation.receipt_sha256 == _digest(expected)
        and preservation.relative_path
        == (transaction / "preservation.json").relative_to(state).as_posix(),
        "recovery.finalize.preservation_mismatch",
    )
    for action in plan.actions:
        if action.destination is not None:
            _verified_copy(state / action.destination, entries[action.source])
    return transaction, files


def finalize_recovery(
    workspace_root: str | Path,
    plan: RecoveryPlan,
    approval: RecoveryApproval,
    admission: JournalAdmission,
    preservation: PreservationReceipt,
    *,
    standards_library: object | None = None,
) -> RecoveryCompletion:
    """Finalize fresh preservation only; retain all evidence in an archive.

    Exclusive custody must continue throughout. The archive rename, not a
    receipt in the active namespace, releases the independent write gate.
    """
    _check_approval(plan, approval)
    _check_action_scope(plan)
    state = work_root(workspace_root, plan.work) / "state"
    _require(
        _digest(str(state).encode("utf-8")) == plan.state_binding,
        "recovery.finalize.state_binding_mismatch",
    )
    archive_root = state / "recovery-history"
    archive = archive_root / plan.transaction_token
    active = state / "recovery"
    started = False
    try:
        with exclusive_local_guard(state / ".locks" / "canonical.guard", create=False):
            transaction, files = _verify_preservation(
                state, plan, approval, admission, preservation,
            )
            _verify_reconciled(workspace_root, state, plan, standards_library)
            if _present(archive_root):
                _safe_ancestors(archive_root)
                info = archive_root.lstat()
                _require(
                    stat.S_ISDIR(info.st_mode) and not _unsafe(info)
                    and info.st_dev == active.lstat().st_dev,
                    "recovery.finalize.archive_unsafe",
                )
            _require(not _present(archive), "recovery.finalize.archive_exists")
            completion = canonical_json_bytes({
                "schema_version": "1",
                "record_type": "concord_recovery_completion",
                "status": "verified_pending_fence_cleanup",
                "plan_sha256": plan.sha256,
                "admission_sha256": admission.journal_sha256,
                "preservation_sha256": preservation.receipt_sha256,
                "actor": approval.actor,
                "current_revision": plan.current_revision,
                "current_snapshot_sha256": plan.current_snapshot_sha256,
                "archive_relative_path": archive.relative_to(state).as_posix(),
                "derived_catalog": "not_modified_rebuild_if_stale",
            })
            started = True
            _write_exclusive(transaction / "completion.json", completion)
            _require(
                _regular_bytes(transaction / "completion.json")[0] == completion,
                "recovery.finalize.completion_mismatch",
            )
            entries = {entry.relative_path: entry for entry in plan.entries}
            for action in plan.actions:
                if action.kind == "finalize_fence":
                    entry = entries[action.source]
                    assert action.destination is not None
                    _verified_copy(state / action.destination, entry)
                    _source_bytes(state, entry)
                    source = state / action.source
                    source.unlink()
                    _fsync_directory_if_supported(source.parent)
            _verify_reconciled(
                workspace_root, state, plan, standards_library, finalized=True,
            )
            for action in plan.actions:
                if action.destination is not None:
                    _verified_copy(state / action.destination, entries[action.source])
            _require(
                _regular_bytes(transaction / "admission.json")[0]
                == _journal_bytes(plan, approval)
                and _digest(_regular_bytes(transaction / "preservation.json")[0])
                == preservation.receipt_sha256
                and _regular_bytes(transaction / "completion.json")[0] == completion,
                "recovery.finalize.journal_changed",
            )
            finalization = canonical_json_bytes({
                "schema_version": "1",
                "record_type": "concord_recovery_finalization",
                "status": "verified_ready_for_archive",
                "completion_sha256": _digest(completion),
                "plan_sha256": plan.sha256,
                "original_fences_removed": True,
            })
            _write_exclusive(transaction / "finalization.json", finalization)
            _require(
                _regular_bytes(transaction / "finalization.json")[0] == finalization,
                "recovery.finalize.finalization_mismatch",
            )
            _verify_tree(transaction, files | {"completion.json", "finalization.json"})
            if not _present(archive_root):
                archive_root.mkdir(mode=0o700)
                _fsync_directory_if_supported(state)
            _safe_ancestors(archive_root)
            _rename_no_clobber(active, archive)
            # Rename publishes the archive and releases the active gate.
            # A subsequent sync/guard-close failure is uncertain completion,
            # not authorization to rerun finalization or delete any evidence.
            _fsync_directory_if_supported(archive_root)
            _fsync_directory_if_supported(state)
            return RecoveryCompletion(
                plan.sha256, _digest(completion), _digest(finalization),
                archive.relative_to(state).as_posix(),
            )
    except (ConcordStorageError, OSError, ValueError) as error:
        if started:
            raise RecoveryFinalizationUncertain(
                "recovery.finalize.uncertain; inspect active and archived evidence"
            ) from error
        raise
