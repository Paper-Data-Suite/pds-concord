"""Read-only assessment of interrupted reviewed recovery (#180 R1-F1).

The original approved plan is required. No assessment authorizes mutation.
"""

from __future__ import annotations

import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Literal

from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import (
    _committed_closure,
    _identity,
    _inventory_without_recovery,
    _safe_ancestors,
    _unsafe,
)
from concord.storage_recovery_execution import _directory_identity, _regular_bytes
from concord.storage_recovery_finalization import _check_action_scope, _digest
from concord.storage_recovery_journal import (
    RecoveryApproval,
    _check_approval,
    _journal_bytes,
)
from concord.storage_recovery_plan import RecoveryPlan, RecoveryPlanBlocked
from concord.storage_serialization import canonical_json_bytes

RestartPhase = Literal[
    "blocked", "admitted", "preserving", "preserved", "finalizing",
    "ready_to_archive", "archived",
]
ActionState = Literal["pending", "copied", "removed", "directory_present"]


@dataclass(frozen=True, slots=True)
class RestartAction:
    source: str
    status: ActionState


@dataclass(frozen=True, slots=True)
class RestartAssessment:
    phase: RestartPhase
    plan_sha256: str
    actions: tuple[RestartAction, ...] = ()
    blocker: str | None = None


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _exists(path: Path) -> bool:
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def _expected_journal(
    plan: RecoveryPlan, approval: RecoveryApproval
) -> tuple[dict[str, bytes], dict[str, tuple[int, str]]]:
    token = plan.transaction_token
    admission = _journal_bytes(plan, approval)
    start = canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_execution_started",
        "plan_sha256": plan.sha256,
        "admission_sha256": _digest(admission),
    })
    copies: dict[str, tuple[int, str]] = {}
    preserved = []
    for action in plan.actions:
        if action.destination is not None:
            assert action.byte_size is not None and action.sha256 is not None
            name = PurePosixPath(action.destination).relative_to(
                PurePosixPath("recovery") / token
            ).as_posix()
            copies[name] = (action.byte_size, action.sha256)
            preserved.append({
                "source": action.source, "destination": action.destination,
                "sha256": action.sha256, "byte_size": action.byte_size,
            })
    preservation = canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_preservation",
        "status": "preserved_pending_finalization",
        "plan_sha256": plan.sha256,
        "admission_sha256": _digest(admission),
        "execution_sha256": _digest(start),
        "current_revision": plan.current_revision,
        "current_snapshot_sha256": plan.current_snapshot_sha256,
        "original_fences_retained": True,
        "preserved": preserved,
    })
    completion = canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_completion",
        "status": "verified_pending_fence_cleanup",
        "plan_sha256": plan.sha256,
        "admission_sha256": _digest(admission),
        "preservation_sha256": _digest(preservation),
        "actor": approval.actor,
        "current_revision": plan.current_revision,
        "current_snapshot_sha256": plan.current_snapshot_sha256,
        "archive_relative_path": f"recovery-history/{token}",
        "derived_catalog": "not_modified_rebuild_if_stale",
    })
    finalization = canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_finalization",
        "status": "verified_ready_for_archive",
        "completion_sha256": _digest(completion),
        "plan_sha256": plan.sha256,
        "original_fences_removed": True,
    })
    return {
        "admission.json": admission,
        "execution.started.json": start,
        "preservation.json": preservation,
        "completion.json": completion,
        "finalization.json": finalization,
    }, copies


def _journal_inventory(
    transaction: Path, records: dict[str, bytes],
    copies: dict[str, tuple[int, str]],
    *, partial_copy: tuple[str, bytes, tuple[int, ...]] | None = None,
    partial_record: tuple[str, bytes, tuple[int, ...]] | None = None,
) -> dict[str, tuple[tuple[int, ...], str | None]]:
    """Observe only exact allowed paths; reject unknown children before reading."""
    directories = {
        parent.as_posix()
        for path in copies for parent in PurePosixPath(path).parents
    } | {"."}
    allowed = directories | records.keys() | copies.keys()
    result: dict[str, tuple[tuple[int, ...], str | None]] = {}

    def visit(path: Path, name: str) -> None:
        info = path.lstat()
        _require(not _unsafe(info), "recovery.restart.unsafe_journal")
        if name in directories:
            _require(stat.S_ISDIR(info.st_mode), "recovery.restart.journal_directory")
            result[name] = (_identity(info), None)
            for child in sorted(path.iterdir(), key=lambda p: p.name):
                relative = child.relative_to(transaction).as_posix()
                _require(relative in allowed, "recovery.restart.unknown_journal_path")
                visit(child, relative)
        else:
            raw, identity = _regular_bytes(path)
            digest = _digest(raw)
            # Only the reviewed prefix-repair observer supplies this exception.
            # The normal restart and replay paths still reject partial copies.
            if partial_copy is not None and name == partial_copy[0]:
                _require(
                    name in copies and (raw, identity) == partial_copy[1:],
                    "recovery.restart.partial_copy_changed",
                )
                return
            if partial_record is not None and name == partial_record[0]:
                _require(
                    name in records and name != "admission.json"
                    and (raw, identity) == partial_record[1:]
                    and len(raw) < len(records[name])
                    and records[name].startswith(raw),
                    "recovery.restart.partial_record_changed",
                )
            elif name in records:
                _require(raw == records[name], "recovery.restart.journal_bytes")
            else:
                _require(
                    (len(raw), digest) == copies[name],
                    "recovery.restart.copy_bytes",
                )
            result[name] = (identity, digest)

    _safe_ancestors(transaction)
    visit(transaction, ".")
    return result


def _prefix(flags: list[bool]) -> bool:
    return flags == sorted(flags, reverse=True)


def _assess(
    workspace_root: str | Path, plan: RecoveryPlan,
    approval: RecoveryApproval, standards_library: object | None,
    *, partial_copy: tuple[str, bytes, tuple[int, ...]] | None = None,
    partial_record: tuple[str, bytes, tuple[int, ...]] | None = None,
) -> RestartAssessment:
    _check_approval(plan, approval)
    _check_action_scope(plan)
    state = work_root(workspace_root, plan.work) / "state"
    _require(
        _digest(str(state).encode("utf-8")) == plan.state_binding,
        "recovery.restart.state_binding",
    )
    active = state / "recovery"
    archive = state / "recovery-history" / plan.transaction_token
    archived = _exists(archive)
    _require(archived != _exists(active), "recovery.restart.namespace_ambiguous")
    namespace = archive if archived else active
    _safe_ancestors(namespace)
    _require(
        {p.name for p in namespace.iterdir()} == {plan.transaction_token},
        "recovery.restart.admission_incomplete",
    )
    transaction = namespace / plan.transaction_token
    records, copies = _expected_journal(plan, approval)
    journal = _journal_inventory(
        transaction, records, copies, partial_copy=partial_copy,
        partial_record=partial_record,
    )
    present = [name in journal for name in records]
    _require(present[0] and _prefix(present), "recovery.restart.phase_sequence")
    started, preserved, completion, finalized = present[1:]
    copied = [name in journal for name in copies]
    _require(
        _prefix(copied) and (started or set(journal) <= {".", "admission.json"}),
        "recovery.restart.copy_sequence",
    )
    if partial_copy is not None:
        _require(
            not archived and started and not preserved
            and False in copied
            and list(copies)[copied.index(False)] == partial_copy[0]
            and _regular_bytes(transaction / partial_copy[0]) == partial_copy[1:],
            "recovery.restart.partial_copy_sequence",
        )
    if partial_record is not None:
        name = partial_record[0]
        _require(
            partial_copy is None and not archived and name in records
            and name != "admission.json" and name in journal
            and list(records)[sum(present) - 1] == name
            and _regular_bytes(transaction / name) == partial_record[1:],
            "recovery.restart.partial_record_sequence",
        )
        if name == "execution.started.json":
            _require(
                set(journal) == {".", "admission.json", name},
                "recovery.restart.partial_start_has_execution_evidence",
            )
    before = _inventory_without_recovery(state)
    entries = {entry.relative_path: entry for entry in plan.entries}
    actions = {action.source: action for action in plan.actions}
    extra = set(before) - set(entries)
    # Finalization may create the archive parent immediately before rename.
    if extra == {"recovery-history"} and finalized:
        parent = state / "recovery-history"
        _require(
            before["recovery-history"].kind == "archive"
            and {p.name for p in parent.iterdir()}
            == ({plan.transaction_token} if archived else set()),
            "recovery.restart.archive_namespace",
        )
        extra.clear()
    _require(not extra, "recovery.restart.unexpected_canonical_path")
    _require(
        "." in entries and ".locks/canonical.guard" in entries
        and before.get(".locks/canonical.guard") is not None
        and before[".locks/canonical.guard"].kind == "guard"
        and all(item.kind not in {"unknown", "unsafe"} for item in before.values()),
        "recovery.restart.unsafe_canonical_namespace",
    )
    removed: list[bool] = []
    fences: list[bool] = []
    results = []
    for name, entry in entries.items():
        item = before.get(name)
        if item is None:
            _require(name in actions, "recovery.restart.retained_missing")
        else:
            if item.kind == "directory" or (
                archived and name == "recovery-history" and item.kind == "archive"
            ):
                identity_matches = (
                    _directory_identity(item.identity)
                    == _directory_identity(entry.identity)
                )
            else:
                identity_matches = item.identity == entry.identity
            _require(
                identity_matches and item.size == entry.byte_size
                and item.digest == entry.sha256,
                "recovery.restart.source_changed",
            )
    for action in plan.actions:
        absent = action.source not in before
        copy_present = False
        if action.destination is not None:
            name = PurePosixPath(action.destination).relative_to(
                PurePosixPath("recovery") / plan.transaction_token
            ).as_posix()
            copy_present = name in journal
            _require(
                not absent or copy_present, "recovery.restart.source_and_copy_missing",
            )
        if action.kind == "finalize_fence":
            fences.append(absent)
        else:
            removed.append(absent)
        if absent:
            status: ActionState = "removed"
        elif action.kind == "remove_empty_directory":
            status = "directory_present"
        elif copy_present:
            status = "copied"
        else:
            status = "pending"
        results.append(RestartAction(action.source, status))
    _require(
        _prefix(removed) and _prefix(fences)
        and (not any(removed) or (started and all(copied)))
        and (not preserved or (all(copied) and all(removed)))
        and (not any(fences) or completion)
        and (not finalized or all(fences))
        and (not archived or finalized),
        "recovery.restart.action_sequence",
    )
    if partial_record is not None:
        name = partial_record[0]
        _require(
            (name != "execution.started.json" or not any(removed))
            and (name != "completion.json" or not any(fences))
            and not (name == "finalization.json" and
                     "recovery-history" not in entries and
                     "recovery-history" in before),
            "recovery.restart.partial_record_prerequisites",
        )
    if plan.current_revision is None:
        if "recovery-history" in entries:
            from concord.storage_recovery_retained import verify_initial_archives

            verify_initial_archives(workspace_root, plan.work)
        _require(
            "current.json" not in before and not any(
                entry.classification == "committed" for entry in plan.entries
            ),
            "recovery.restart.initial_changed",
        )
    else:
        revision, digest, committed = _committed_closure(
            workspace_root, plan.work, state, before, standards_library,
        )
        _require(
            revision == plan.current_revision and digest == plan.current_snapshot_sha256
            and committed == {e.relative_path for e in plan.entries
                              if e.classification == "committed"},
            "recovery.restart.closure_changed",
        )
    _require(
        before == _inventory_without_recovery(state)
        and journal == _journal_inventory(
            transaction, records, copies, partial_copy=partial_copy,
            partial_record=partial_record,
        )
        and archived == _exists(archive) and archived != _exists(active),
        "recovery.restart.observation_changed",
    )
    phase: RestartPhase = (
        "archived" if archived else "ready_to_archive" if finalized
        else "finalizing" if completion else "preserved" if preserved
        else "preserving" if started else "admitted"
    )
    return RestartAssessment(phase, plan.sha256, tuple(results))


def assess_recovery_restart(
    workspace_root: str | Path, plan: RecoveryPlan, approval: RecoveryApproval,
    *, standards_library: object | None = None,
) -> RestartAssessment:
    """No lock acquisition or mutation; never authorizes resume by itself."""
    try:
        return _assess(workspace_root, plan, approval, standards_library)
    except RecoveryPlanBlocked as error:
        return RestartAssessment("blocked", plan.sha256, blocker=str(error))
    except (ConcordStorageError, OSError, ValueError):
        return RestartAssessment(
            "blocked", plan.sha256, blocker="recovery.restart.evidence_invalid",
        )
