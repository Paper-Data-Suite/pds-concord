"""Reviewed completion of interrupted admission, copies or phase receipts.

No truncation, replacement, source removal or gate release. A fresh review
is required for every observed incomplete state, including a second death.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from concord.storage import _fsync_directory_if_supported, _write_exclusive
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import _identity, _safe_ancestors
from concord.storage_recovery_execution import (
    _regular_bytes,
    _revalidate_admitted,
    _source_bytes,
    _verify_reconciled,
)
from concord.storage_recovery_finalization import _check_action_scope, _digest
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_journal import (
    RecoveryApproval,
    RecoveryJournalPending,
    _check_approval,
    _journal_bytes,
)
from concord.storage_recovery_plan import RecoveryPlan, RecoveryPlanBlocked
from concord.storage_recovery_restart import (
    RestartAssessment,
    _assess,
    _exists,
    _expected_journal,
)
from concord.storage_recovery_retained import load_retained_admission
from concord.storage_serialization import canonical_json_bytes

RepairKind = Literal[
    "missing_admission", "admission_prefix", "copy_prefix", "phase_prefix",
]


@dataclass(frozen=True, slots=True)
class PrefixRepair:
    plan_sha256: str
    admission_sha256: str
    kind: RepairKind
    relative_path: str
    prefix_size: int
    prefix_sha256: str
    expected_size: int
    expected_sha256: str
    file_identity: tuple[int, ...] | None
    directory_identities: tuple[tuple[str, tuple[int, ...]], ...]

    @property
    def sha256(self) -> str:
        return _digest(canonical_json_bytes({
            "schema_version": "1",
            "record_type": "concord_recovery_prefix_repair",
            **asdict(self),
        }))


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _propose(
    root: str | Path, plan: RecoveryPlan, approval: RecoveryApproval,
    standards_library: object | None,
) -> tuple[PrefixRepair, bytes, bytes]:
    _check_approval(plan, approval)
    _check_action_scope(plan)
    state = work_root(root, plan.work) / "state"
    active = state / "recovery"
    transaction = active / plan.transaction_token
    _safe_ancestors(active)
    _require(active.is_dir(), "recovery.prefix.active_required")
    _require(
        not _exists(state / "recovery-history" / plan.transaction_token),
        "recovery.prefix.archive_collision",
    )
    children = {p.name for p in active.iterdir()}
    _require(
        children in (set(), {plan.transaction_token}),
        "recovery.prefix.active_namespace",
    )
    parents = [active]
    contents: set[str] = set()
    if children:
        _safe_ancestors(transaction)
        _require(transaction.is_dir(), "recovery.prefix.transaction_directory")
        parents.append(transaction)
        contents = {p.name for p in transaction.iterdir()}
    admission = _journal_bytes(plan, approval)
    journal = transaction / "admission.json"
    admission_raw = b""
    admission_identity: tuple[int, ...] | None = None
    if "admission.json" in contents:
        admission_raw, admission_identity = _regular_bytes(journal)
    if admission_raw != admission:
        # A missing or prefix-only admission may be completed only if the
        # complete original canonical plan still rederives and no execution
        # content exists. All original fences must still be in place.
        _require(
            contents <= {"admission.json"}
            and admission.startswith(admission_raw),
            "recovery.prefix.admission_not_prefix",
        )
        _revalidate_admitted(root, plan, standards_library)
        kind: RepairKind = (
            "missing_admission" if admission_identity is None else "admission_prefix"
        )
        target, prefix, identity, expected = (
            journal, admission_raw, admission_identity, admission,
        )
    else:
        retained = load_retained_admission(root, plan.work)
        _require(
            retained.plan == plan and retained.approval == approval,
            "recovery.prefix.admission_mismatch",
        )
        records, copies = _expected_journal(plan, approval)
        entries = {entry.relative_path: entry for entry in plan.entries}
        candidates: list[tuple[Path, bytes, tuple[int, ...], bytes]] = []
        for action in plan.actions:
            if action.destination is None:
                continue
            path = state / action.destination
            if not _exists(path):
                continue
            raw, observed = _regular_bytes(path)
            name = path.relative_to(transaction).as_posix()
            if (len(raw), _digest(raw)) == copies[name]:
                continue
            full = _source_bytes(state, entries[action.source])
            _require(
                len(raw) < len(full) and full.startswith(raw),
                "recovery.prefix.copy_not_prefix",
            )
            candidates.append((path, raw, observed, full))
        phase_candidates: list[tuple[Path, bytes, tuple[int, ...], bytes]] = []
        for name, full in records.items():
            if name == "admission.json" or name not in contents:
                continue
            path = transaction / name
            raw, observed = _regular_bytes(path)
            if raw == full:
                continue
            _require(
                len(raw) < len(full) and full.startswith(raw),
                "recovery.prefix.phase_not_prefix",
            )
            phase_candidates.append((path, raw, observed, full))
        _require(
            len(candidates) + len(phase_candidates) == 1,
            "recovery.prefix.single_partial_artifact_required",
        )
        if phase_candidates:
            target, prefix, identity, expected = phase_candidates[0]
            _assess(
                root, plan, approval, standards_library,
                partial_record=(target.name, prefix, identity),
            )
            if target.name != "execution.started.json":
                _verify_reconciled(
                    root, state, plan, standards_library,
                    finalized=target.name == "finalization.json",
                )
            kind = "phase_prefix"
        else:
            target, prefix, copy_identity, expected = candidates[0]
            identity = copy_identity
            assessment = _assess(
                root, plan, approval, standards_library,
                partial_copy=(
                    target.relative_to(transaction).as_posix(), prefix, copy_identity,
                ),
            )
            _require(
                assessment.phase == "preserving"
                and all(action.status != "removed" for action in assessment.actions),
                "recovery.prefix.source_removal_started",
            )
            kind = "copy_prefix"
    directory_identities = tuple(
        (path.relative_to(state).as_posix(), _identity(path.lstat()))
        for path in parents
    )
    if identity is None:
        _require(not _exists(target), "recovery.prefix.target_appeared")
    else:
        _require(
            _regular_bytes(target) == (prefix, identity),
            "recovery.prefix.target_changed",
        )
    return PrefixRepair(
        plan.sha256, _digest(admission), kind, target.relative_to(state).as_posix(),
        len(prefix), _digest(prefix), len(expected), _digest(expected), identity,
        directory_identities,
    ), prefix, expected


def prepare_prefix_repair(
    root: str | Path, plan: RecoveryPlan, approval: RecoveryApproval,
    *, standards_library: object | None = None,
) -> PrefixRepair:
    """Review one exact incomplete artifact without taking a lock or writing."""
    try:
        first = _propose(root, plan, approval, standards_library)[0]
        second = _propose(root, plan, approval, standards_library)[0]
        _require(first == second, "recovery.prefix.observation_changed")
        return first
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, OSError, ValueError, KeyError) as error:
        raise RecoveryPlanBlocked("recovery.prefix.invalid_evidence") from error


def _append(
    path: Path, prefix: bytes, expected: bytes, identity: tuple[int, ...],
) -> None:
    _require(
        _regular_bytes(path) == (prefix, identity)
        and len(prefix) < len(expected) and expected.startswith(prefix),
        "recovery.prefix.append_preconditions",
    )
    flags = os.O_WRONLY | os.O_APPEND
    flags |= getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        current, opened = path.lstat(), os.fstat(fd)
        _require(
            os.path.samestat(current, opened) and _identity(current) == identity
            and opened.st_nlink == 1 and opened.st_size == len(prefix),
            "recovery.prefix.descriptor_changed",
        )
        remaining = memoryview(expected)[len(prefix):]
        while remaining:
            count = os.write(fd, remaining)
            if count <= 0:
                raise OSError("Incomplete suffix write.")
            remaining = remaining[count:]
        os.fsync(fd)
    finally:
        os.close(fd)
    _require(_regular_bytes(path)[0] == expected, "recovery.prefix.append_failed")
    _fsync_directory_if_supported(path.parent)


def complete_prefix_repair(
    root: str | Path, plan: RecoveryPlan, approval: RecoveryApproval,
    reviewed: PrefixRepair, *, reviewed_repair_sha256: str,
    standards_library: object | None = None,
) -> RestartAssessment:
    """Complete exact reviewed bytes only; normal guarded replay is separate."""
    _check_approval(plan, approval)
    _require(
        reviewed.sha256 == reviewed_repair_sha256,
        "recovery.prefix.review_digest_mismatch",
    )
    state = work_root(root, plan.work) / "state"
    started = False
    try:
        with exclusive_local_guard(state / ".locks" / "canonical.guard", create=False):
            try:
                actual, prefix, expected = _propose(
                    root, plan, approval, standards_library,
                )
            except RecoveryPlanBlocked:
                raise
            except (ConcordStorageError, OSError, ValueError, KeyError) as error:
                raise RecoveryPlanBlocked(
                    "recovery.prefix.invalid_evidence"
                ) from error
            _require(actual == reviewed, "recovery.prefix.preconditions_changed")
            target = state / actual.relative_path
            started = True
            if actual.file_identity is None:
                if not _exists(target.parent):
                    target.parent.mkdir(mode=0o700)
                    _fsync_directory_if_supported(target.parent.parent)
                _safe_ancestors(target.parent)
                _write_exclusive(target, expected)
            else:
                _append(target, prefix, expected, actual.file_identity)
            _require(
                _regular_bytes(target)[0] == expected,
                "recovery.prefix.final_bytes_mismatch",
            )
            _fsync_directory_if_supported(target.parent)
            _fsync_directory_if_supported(state / "recovery")
            _fsync_directory_if_supported(state)
            result = _assess(root, plan, approval, standards_library)
            _require(
                result.phase in {"admitted", "preserving", "preserved",
                                 "finalizing", "ready_to_archive"},
                "recovery.prefix.unexpected_phase",
            )
            return result
    except (ConcordStorageError, OSError, ValueError, KeyError) as error:
        if started:
            raise RecoveryJournalPending(
                "recovery.prefix.uncertain; review retained evidence again"
            ) from error
        raise
