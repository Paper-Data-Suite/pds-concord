"""Fresh admitted recovery execution; interruption replay is not yet enabled."""

from __future__ import annotations

import hashlib
import re
import stat
from dataclasses import dataclass, replace
from pathlib import Path

from concord.storage import (
    _fsync_directory_if_supported,
    _validate_canonical_write_history,
    _write_exclusive,
    load_work_snapshot,
    read_canonical_bytes,
)
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import (
    _committed_closure,
    _identity,
    _inventory_without_recovery,
    _safe_ancestors,
    _unsafe,
)
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_journal import (
    JournalAdmission,
    RecoveryApproval,
    RecoveryJournalPending,
    _check_approval,
    _journal_bytes,
)
from concord.storage_recovery_plan import (
    PlanEntry,
    RecoveryPlan,
    RecoveryPlanBlocked,
    _construct,
)
from concord.storage_serialization import canonical_json_bytes


@dataclass(frozen=True, slots=True)
class PreservationReceipt:
    plan_sha256: str
    admission_sha256: str
    receipt_sha256: str
    relative_path: str


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _directory_identity(identity: tuple[int, ...]) -> tuple[int, ...]:
    # Directory size, link count and times can change on child creation/removal.
    return tuple(identity[i] for i in (0, 1, 2, 7))


def _regular_bytes(path: Path) -> tuple[bytes, tuple[int, ...]]:
    _safe_ancestors(path.parent)
    info = path.lstat()
    _require(
        stat.S_ISREG(info.st_mode) and not _unsafe(info) and info.st_nlink == 1,
        "recovery.execute.unsafe_file",
    )
    identity = _identity(info)
    data = read_canonical_bytes(path)
    _require(
        _identity(path.lstat()) == identity and len(data) == info.st_size,
        "recovery.execute.file_changed",
    )
    return data, identity


def _source_bytes(state: Path, entry: PlanEntry) -> bytes:
    raw, identity = _regular_bytes(state / entry.relative_path)
    _require(
        identity == entry.identity
        and len(raw) == entry.byte_size
        and hashlib.sha256(raw).hexdigest() == entry.sha256,
        "recovery.execute.source_changed",
    )
    return raw


def _verified_copy(path: Path, entry: PlanEntry) -> None:
    raw, _ = _regular_bytes(path)
    _require(
        len(raw) == entry.byte_size
        and hashlib.sha256(raw).hexdigest() == entry.sha256,
        "recovery.execute.copy_mismatch",
    )


def _fresh_journal(
    state: Path, plan: RecoveryPlan, approval: RecoveryApproval,
    admission: JournalAdmission,
) -> Path:
    _require(
        re.fullmatch(r"[0-9a-f]{32}", plan.transaction_token) is not None,
        "recovery.execute.token_invalid",
    )
    namespace = state / "recovery"
    transaction = namespace / plan.transaction_token
    _safe_ancestors(transaction)
    _require(
        {p.name for p in namespace.iterdir()} == {plan.transaction_token}
        and {p.name for p in transaction.iterdir()} == {"admission.json"},
        "recovery.execute.not_fresh",
    )
    journal = transaction / "admission.json"
    data, _ = _regular_bytes(journal)
    _require(
        data == _journal_bytes(plan, approval)
        and admission.plan_sha256 == plan.sha256
        and admission.journal_sha256 == hashlib.sha256(data).hexdigest()
        and admission.relative_path == journal.relative_to(state).as_posix(),
        "recovery.execute.admission_mismatch",
    )
    return transaction


def _revalidate_admitted(
    workspace_root: str | Path, plan: RecoveryPlan,
    standards_library: object | None,
) -> None:
    # Only the state root's metadata can change when admission creates recovery/.
    # Everything else, including the guard, is checked by full plan equality.
    fresh = _construct(
        workspace_root, plan.work, standards_library, admitted=True,
    )
    old_root = next(e for e in plan.entries if e.relative_path == ".")
    new_root = next(e for e in fresh.entries if e.relative_path == ".")
    _require(
        _directory_identity(old_root.identity)
        == _directory_identity(new_root.identity),
        "recovery.execute.state_identity_changed",
    )
    normalized = replace(
        fresh, entries=tuple(
            old_root if entry.relative_path == "." else entry
            for entry in fresh.entries
        ),
    )
    _require(normalized == plan, "recovery.execute.preconditions_changed")


def _verify_reconciled(
    workspace_root: str | Path, state: Path, plan: RecoveryPlan,
    standards_library: object | None,
    *,
    finalized: bool = False,
) -> None:
    after = _inventory_without_recovery(state)
    removed = {
        a.source for a in plan.actions
        if a.kind in {"preserve_file", "remove_empty_directory"}
        or (finalized and a.kind == "finalize_fence")
    }
    retained = {
        e.relative_path: e for e in plan.entries if e.relative_path not in removed
    }
    _require(set(after) == set(retained), "recovery.execute.namespace_mismatch")
    for name, entry in retained.items():
        item = after[name]
        identity_matches = (
            _directory_identity(item.identity) == _directory_identity(entry.identity)
            if item.kind == "directory" else item.identity == entry.identity
        )
        _require(
            identity_matches and item.size == entry.byte_size
            and item.digest == entry.sha256,
            "recovery.execute.retained_bytes_changed",
        )
    if plan.current_revision is None:
        if "recovery-history" in retained:
            from concord.storage_recovery_retained import verify_initial_archives

            verify_initial_archives(workspace_root, plan.work)
        _require(
            "current.json" not in after and "work.json" not in after,
            "recovery.execute.initial_pointer_or_marker",
        )
        _validate_canonical_write_history(workspace_root, plan.work, None)
    else:
        revision, digest, committed = _committed_closure(
            workspace_root, plan.work, state, after, standards_library,
        )
        _require(
            revision == plan.current_revision and digest == plan.current_snapshot_sha256
            and committed == {e.relative_path for e in plan.entries
                              if e.classification == "committed"},
            "recovery.execute.committed_closure_changed",
        )
        snapshot, _ = load_work_snapshot(workspace_root, plan.work, revision)
        _validate_canonical_write_history(workspace_root, plan.work, snapshot)
    _require(
        after == _inventory_without_recovery(state),
        "recovery.execute.verification_changed",
    )


def execute_preservation(
    workspace_root: str | Path,
    plan: RecoveryPlan,
    approval: RecoveryApproval,
    admission: JournalAdmission,
    *,
    standards_library: object | None = None,
) -> PreservationReceipt:
    """Execute a fresh admitted plan, leaving every original fence in place.

    The caller must maintain the attested exclusive local custody. This
    staged executor never resumes an interrupted execution or clears a
    pending namespace. No academic source is removed until every planned
    file (including phase/fence evidence) has a verified durable copy.
    """
    _check_approval(plan, approval)
    state = work_root(workspace_root, plan.work) / "state"
    started = False
    try:
        with exclusive_local_guard(state / ".locks" / "canonical.guard", create=False):
            transaction = _fresh_journal(state, plan, approval, admission)
            _revalidate_admitted(workspace_root, plan, standards_library)
            start = transaction / "execution.started.json"
            start_data = canonical_json_bytes({
                "schema_version": "1",
                "record_type": "concord_recovery_execution_started",
                "plan_sha256": plan.sha256,
                "admission_sha256": admission.journal_sha256,
            })
            started = True
            _write_exclusive(start, start_data)
            _require(_regular_bytes(start)[0] == start_data,
                     "recovery.execute.start_mismatch")
            entries = {entry.relative_path: entry for entry in plan.entries}
            copied: list[tuple[Path, PlanEntry]] = []
            created = {transaction}
            for action in plan.actions:
                if action.destination is None:
                    continue
                entry = entries[action.source]
                destination = state / action.destination
                raw = _source_bytes(state, entry)
                # Create only exact planned parents, exclusive/no-clobber.
                for parent in reversed(destination.parents):
                    if parent == transaction or transaction not in parent.parents:
                        continue
                    if parent not in created:
                        _safe_ancestors(parent.parent)
                        parent.mkdir(mode=0o700)
                        _fsync_directory_if_supported(parent.parent)
                        created.add(parent)
                _write_exclusive(destination, raw)
                _verified_copy(destination, entry)
                copied.append((destination, entry))
            # Verify all copies again before removing any academic source.
            for destination, entry in copied:
                _verified_copy(destination, entry)
                _source_bytes(state, entry)
            for action in plan.actions:
                if action.kind == "preserve_file":
                    entry = entries[action.source]
                    assert action.destination is not None
                    _verified_copy(state / action.destination, entry)
                    _source_bytes(state, entry)
                    source = state / action.source
                    source.unlink()
                    _fsync_directory_if_supported(source.parent)
                elif action.kind == "remove_empty_directory":
                    source = state / action.source
                    _safe_ancestors(source)
                    _require(
                        _directory_identity(_identity(source.lstat()))
                        == _directory_identity(entries[action.source].identity),
                        "recovery.execute.directory_changed",
                    )
                    source.rmdir()
                    _fsync_directory_if_supported(source.parent)
            _verify_reconciled(workspace_root, state, plan, standards_library)
            for destination, entry in copied:
                _verified_copy(destination, entry)
            _require(
                _regular_bytes(transaction / "admission.json")[0]
                == _journal_bytes(plan, approval)
                and _regular_bytes(start)[0] == start_data,
                "recovery.execute.journal_changed",
            )
            receipt = transaction / "preservation.json"
            data = canonical_json_bytes({
                "schema_version": "1",
                "record_type": "concord_recovery_preservation",
                "status": "preserved_pending_finalization",
                "plan_sha256": plan.sha256,
                "admission_sha256": admission.journal_sha256,
                "execution_sha256": hashlib.sha256(start_data).hexdigest(),
                "current_revision": plan.current_revision,
                "current_snapshot_sha256": plan.current_snapshot_sha256,
                "original_fences_retained": True,
                "preserved": [
                    {"source": entry.relative_path,
                     "destination": destination.relative_to(state).as_posix(),
                     "sha256": entry.sha256, "byte_size": entry.byte_size}
                    for destination, entry in copied
                ],
            })
            _write_exclusive(receipt, data)
            _require(_regular_bytes(receipt)[0] == data,
                     "recovery.execute.receipt_mismatch")
            return PreservationReceipt(
                plan.sha256, admission.journal_sha256,
                hashlib.sha256(data).hexdigest(),
                receipt.relative_to(state).as_posix(),
            )
    except (ConcordStorageError, OSError, ValueError) as error:
        if started:
            raise RecoveryJournalPending(
                "recovery.execute.interrupted; retain all recovery evidence"
            ) from error
        raise
