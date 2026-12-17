"""Read-only recovery plans for interrupted versioned canonical transactions.

Plans describe exact preservation actions; they are not executable authority.
The future executor must repeat validation under the common kernel guard and
obtain explicit authorization and exclusive local workspace custody.
"""

from __future__ import annotations

import hashlib
import socket
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from pds_core.routing_models import ModuleWorkRef, module_work_ref_to_dict

from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import (
    RecoveryObservation,
    _checked_bytes,
    _inspect_recovery_state,
    _inventory,
    _inventory_without_recovery,
    inspect_recovery_state,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads
from concord.storage_transaction import (
    owner_token,
    parse_prepared,
    parse_publication,
    parse_surviving_publication,
)

PlanMode = Literal[
    "initial_prepublication", "preserve_base", "preserve_published", "owner_only",
    "publication_only", "pointer_cleanup",
]
ActionKind = Literal["preserve_file", "remove_empty_directory", "finalize_fence"]

_FENCE = ".locks/write.lock"
_PREPARED = ".locks/transaction.prepared.json"
_PUBLICATION = ".locks/transaction.publication.json"
_GUARD = ".locks/canonical.guard"
_CATALOG_FENCE = ".locks/catalog.lock"


class RecoveryPlanBlocked(ConcordStorageError):
    """A read-only plan cannot be safely constructed or revalidated."""


@dataclass(frozen=True, slots=True)
class PlanEntry:
    relative_path: str
    classification: str
    identity: tuple[int, ...]
    byte_size: int | None
    sha256: str | None


@dataclass(frozen=True, slots=True)
class PreservationAction:
    kind: ActionKind
    source: str
    destination: str | None
    byte_size: int | None
    sha256: str | None


@dataclass(frozen=True, slots=True)
class RecoveryPlan:
    work: ModuleWorkRef
    state_binding: str
    transaction_token: str
    mode: PlanMode
    current_revision: int | None
    current_snapshot_sha256: str | None
    entries: tuple[PlanEntry, ...]
    actions: tuple[PreservationAction, ...]

    def canonical_bytes(self) -> bytes:
        return canonical_json_bytes({
            "schema_version": "1",
            "record_type": "concord_recovery_plan",
            "work": module_work_ref_to_dict(self.work),
            "state_binding": self.state_binding,
            "transaction_token": self.transaction_token,
            "mode": self.mode,
            "current_revision": self.current_revision,
            "current_snapshot_sha256": self.current_snapshot_sha256,
            "entries": [asdict(entry) for entry in self.entries],
            "actions": [asdict(action) for action in self.actions],
            "authorization": "required",
            "exclusive_local_custody": "required",
            "derived_catalog": "not_modified_by_plan",
        })

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.canonical_bytes()).hexdigest()


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _parents(paths: set[str]) -> set[str]:
    result: set[str] = set()
    for name in paths:
        result.update(
            parent.as_posix()
            for parent in Path(name).parents
            if parent != Path(".")
        )
    return result


def _construct(
    workspace_root: str | Path,
    work: ModuleWorkRef,
    standards_library: object | None,
    *,
    admitted: bool = False,
) -> RecoveryPlan:
    state = work_root(workspace_root, work) / "state"
    inventory = _inventory_without_recovery if admitted else _inventory
    before = inventory(state)
    observation: RecoveryObservation = (
        _inspect_recovery_state(workspace_root, work, standards_library, inventory)
        if admitted else inspect_recovery_state(
            workspace_root, work, standards_library=standards_library
        )
    )
    _require(observation.stable_observation, "recovery.plan.unstable")
    _require(
        set(before) == {entry.relative_path for entry in observation.entries},
        "recovery.plan.inventory_changed",
    )
    _require(
        all(item.kind not in {"unknown", "unsafe"} for item in before.values()),
        "recovery.plan.unsupported_path",
    )
    _require(_CATALOG_FENCE not in before, "recovery.plan.catalog_fence")
    _require(
        _GUARD in before and before[_GUARD].kind == "guard",
        "recovery.plan.guard_unavailable",
    )
    # With verified committed closure, recognized root-level pointer temps
    # are noncanonical. Their bytes are never evidence of ownership or
    # publication. Preserve them through exact review, not automatic deletion.
    pointer_files = {
        entry.relative_path for entry in observation.entries
        if entry.classification == "pointer_temp"
    }
    cleanup = observation.transaction_phase == "none" and bool(pointer_files)
    committed = set(observation.committed_paths)
    files: set[str]
    mode: PlanMode
    intended: set[str]
    if cleanup:
        _require(
            observation.closure_status == "verified",
            "recovery.plan.committed_closure_unverified",
        )
        # No writer token exists. Bind a deterministic journal identity to
        # the workspace and observed objects, excluding state-directory
        # timestamps that change when a review is admitted.
        token = hashlib.sha256(canonical_json_bytes({
            "purpose": "pointer_cleanup",
            "state": str(state),
            "state_identity": before["."].identity[:2],
            "current_pointer": before["current.json"].digest,
            "guard": before[_GUARD].identity,
            "archive": (
                before["recovery-history"].identity
                if "recovery-history" in before else None
            ),
            "temporary_files": [
                (name, before[name].identity, before[name].digest)
                for name in sorted(pointer_files)
            ],
        })).hexdigest()[:32]
    else:
        _require(
            observation.transaction_phase in {
                "prepared", "publication_attempted", "owner_only",
                "publication_only",
            },
            "recovery.plan.transaction_unproven",
        )
        owner = _checked_bytes(state, before, _FENCE)
        token = owner_token(owner, work, "canonical_commit")
        _require(
            strict_json_loads(owner)["host"] == socket.gethostname(),
            "recovery.plan.foreign_owner",
        )
    if cleanup:
        mode = "pointer_cleanup"
        intended = set()
        files = set()
    elif observation.transaction_phase == "owner_only":
        # No ownership of orphan bytes is implied by owner metadata.
        # Only the reviewed owner fence may be preserved and cleared.
        _require(
            _PREPARED not in before and _PUBLICATION not in before,
            "recovery.plan.owner_only_phase",
        )
        if observation.closure_status != "verified":
            _require(
                observation.closure_status == "ambiguous_initial"
                and set(before) <= {
                    ".", ".locks", _GUARD, _FENCE, "records", "snapshots",
                    "recovery-history",
                },
                "recovery.plan.owner_only_empty_unproven",
            )
        if observation.current_revision is None and "recovery-history" in before:
            from concord.storage_recovery_retained import verify_initial_archives

            verify_initial_archives(workspace_root, work)
        mode = "owner_only"
        intended = set()
        files = set()
    elif observation.transaction_phase == "publication_only":
        _require(
            _PREPARED not in before and _PUBLICATION in before
            and observation.closure_status == "verified",
            "recovery.plan.publication_only_closure",
        )
        revision, digest = parse_surviving_publication(
            _checked_bytes(state, before, _PUBLICATION), work, token,
        )
        _require(
            revision == observation.current_revision
            and digest == observation.current_snapshot_sha256,
            "recovery.plan.publication_only_target",
        )
        # The missing prepared intent cannot be authenticated. Require all
        # academic paths to be committed and preserve only the two fences.
        mode = "publication_only"
        intended = set()
        files = set()
    else:
        raw = _checked_bytes(state, before, _PREPARED)
        intent = parse_prepared(raw, work, token)
        target_digest = (
            parse_publication(
                _checked_bytes(state, before, _PUBLICATION), work, token, raw
            )
            if _PUBLICATION in before else None
        )
        intended = set(intent.paths)
        if observation.initial_prepublication_evidence:
            _require(
                observation.closure_status == "ambiguous_initial"
                and intent.base_revision == 0
                and target_digest is None,
                "recovery.plan.initial_unproven",
            )
            mode = "initial_prepublication"
            files = intended & before.keys()
        else:
            _require(
                observation.closure_status == "verified",
                "recovery.plan.committed_closure_unverified",
            )
            if observation.current_revision == intent.base_revision:
                _require(
                    intent.base_revision > 0
                    and observation.current_snapshot_sha256
                    == intent.base_snapshot_sha256
                    and before["current.json"].digest == intent.base_pointer_sha256
                    and not (intended & committed),
                    "recovery.plan.base_mismatch",
                )
                mode = "preserve_base"
                files = intended & before.keys()
                if target_digest is not None:
                    target = f"snapshots/{intent.base_revision + 1}.json"
                    _require(
                        target in before and before[target].digest == target_digest,
                        "recovery.plan.target_mismatch",
                    )
            else:
                _require(
                    observation.current_revision == intent.base_revision + 1
                    and target_digest is not None
                    and observation.current_snapshot_sha256 == target_digest
                    and intended <= committed,
                    "recovery.plan.publication_mismatch",
                )
                if intent.base_revision:
                    base = f"snapshots/{intent.base_revision}.json"
                    _require(
                        base in committed
                        and before[base].digest == intent.base_snapshot_sha256,
                        "recovery.plan.base_mismatch",
                    )
                mode = "preserve_published"
                files = set()
    files |= pointer_files
    _require(not (files & committed), "recovery.plan.committed_action")
    _require(
        all(before[name].kind == "file" for name in files),
        "recovery.plan.unsupported_path",
    )
    # Unexplained academic files and other names still block the plan.
    fence_paths = set() if cleanup else {_FENCE}
    if _PREPARED in before:
        fence_paths.add(_PREPARED)
    if _PUBLICATION in before:
        fence_paths.add(_PUBLICATION)
    permitted_files = committed | files | fence_paths
    allowed_dirs = _parents(committed | intended) | {
        ".", ".locks", "records", "snapshots",
    }
    for name, item in before.items():
        if item.kind == "file":
            _require(name in permitted_files, "recovery.plan.unexplained_file")
        elif item.kind == "directory":
            _require(name in allowed_dirs, "recovery.plan.unexplained_directory")
    directories = {
        name for name, item in before.items()
        if item.kind == "directory" and name.startswith("records/")
        and name not in _parents(committed)
    }
    # Leave shared namespace roots and guard alone. Only exact orphan
    # descendants may be removed, deepest first, after verified preservation.
    prefix = f"recovery/{token}/preserved"
    actions = [
        PreservationAction(
            "preserve_file", name, f"{prefix}/{name}",
            before[name].size, before[name].digest,
        )
        for name in sorted(files)
    ]
    actions.extend(
        PreservationAction("remove_empty_directory", name, None, None, None)
        for name in sorted(directories, key=lambda name: (-name.count("/"), name))
    )
    # Preserve the phase/fence bytes before any finalization. Their removal
    # order is part of the reviewed plan, not an instruction to unlink now.
    for name in (_PREPARED, _PUBLICATION, _FENCE):
        if name in fence_paths:
            actions.append(PreservationAction(
                "finalize_fence", name, f"{prefix}/{name}",
                before[name].size, before[name].digest,
            ))
    labels = {entry.relative_path: entry for entry in observation.entries}
    for name, item in before.items():
        label = labels[name]
        _require(
            (label.byte_size, label.sha256) == (item.size, item.digest),
            "recovery.plan.inventory_changed",
        )
    _require(before == inventory(state), "recovery.plan.inventory_changed")
    return RecoveryPlan(
        work, hashlib.sha256(str(state).encode("utf-8")).hexdigest(), token,
        mode, observation.current_revision, observation.current_snapshot_sha256,
        tuple(
            PlanEntry(name, labels[name].classification, item.identity,
                      item.size, item.digest)
            for name, item in sorted(before.items())
        ),
        tuple(actions),
    )


def prepare_recovery_plan(
    workspace_root: str | Path,
    work: ModuleWorkRef,
    *,
    standards_library: object | None = None,
) -> RecoveryPlan:
    """Construct a deterministic plan without writing or acquiring a lock."""
    try:
        return _construct(workspace_root, work, standards_library)
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, ValueError, OSError) as error:
        raise RecoveryPlanBlocked("recovery.plan.evidence_invalid") from error


def revalidate_recovery_plan(
    workspace_root: str | Path,
    plan: RecoveryPlan,
    expected_sha256: str,
    *,
    standards_library: object | None = None,
) -> None:
    """Read-only exact-match check; not an authorization or liveness check."""
    _require(plan.sha256 == expected_sha256, "recovery.plan.digest_mismatch")
    observed = prepare_recovery_plan(
        workspace_root, plan.work, standards_library=standards_library
    )
    _require(
        observed.canonical_bytes() == plan.canonical_bytes(),
        "recovery.plan.preconditions_changed",
    )
