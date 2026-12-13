"""Durable review handoff outside the canonical workspace (#180 R1-F3C).

The bundle is a review template, not a completed admission or credential.
Caller must protect the external directory and independently renew custody.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from pds_core.routing_models import ModuleWorkRef
from pds_core.workspace import resolve_workspace_root

from concord.storage import _write_exclusive
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import _safe_ancestors
from concord.storage_recovery_execution import _regular_bytes
from concord.storage_recovery_finalization import _digest
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_journal import (
    JournalAdmission,
    RecoveryApproval,
    _check_approval,
    _journal_bytes,
    admit_recovery,
)
from concord.storage_recovery_plan import (
    RecoveryPlan,
    RecoveryPlanBlocked,
    revalidate_recovery_plan,
)
from concord.storage_recovery_prefix import (
    PrefixRepair,
    complete_prefix_repair,
    prepare_prefix_repair,
)
from concord.storage_recovery_replay import _sync_verified
from concord.storage_recovery_restart import RestartAssessment
from concord.storage_recovery_retained import _decode
from concord.storage_serialization import canonical_json_bytes, strict_json_loads

_NAME = re.compile(r"Concord-Recovery-([0-9a-f]{32})\.review\.json\Z")


@dataclass(frozen=True, slots=True)
class ReviewBundle:
    plan: RecoveryPlan
    approval: RecoveryApproval
    bundle_sha256: str
    admission_template_sha256: str


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _bundle_bytes(plan: RecoveryPlan, approval: RecoveryApproval) -> bytes:
    return canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_review_bundle",
        "status": "reviewed_not_admitted",
        "admission_template": strict_json_loads(_journal_bytes(plan, approval)),
    })


def _external_directory(root: str | Path, directory: Path) -> None:
    _require(directory.is_absolute(), "recovery.bundle.absolute_directory")
    _safe_ancestors(directory)
    _require(directory.is_dir(), "recovery.bundle.directory_required")
    resolved = directory.resolve(strict=True)
    workspace = resolve_workspace_root(root).resolve(strict=True)
    _require(
        not resolved.is_relative_to(workspace),
        "recovery.bundle.outside_workspace_required",
    )


def export_review_bundle(
    root: str | Path, plan: RecoveryPlan, approval: RecoveryApproval,
    directory: Path, *, standards_library: object | None = None,
) -> Path:
    """Exclusively create a durable review file before any admission.

    Existing paths are never overwritten. An uncertain or incomplete export
    must be retained and a different safe destination chosen for a new review.
    No canonical bytes, phase files or active recovery namespace are changed.
    """
    _check_approval(plan, approval)
    _require(
        re.fullmatch(r"[0-9a-f]{32}", plan.transaction_token) is not None,
        "recovery.bundle.token",
    )
    _external_directory(root, directory)
    target = directory / f"Concord-Recovery-{plan.transaction_token}.review.json"
    state = work_root(root, plan.work) / "state"
    with exclusive_local_guard(state / ".locks" / "canonical.guard", create=False):
        revalidate_recovery_plan(
            root, plan, approval.reviewed_plan_sha256,
            standards_library=standards_library,
        )
        _external_directory(root, directory)
        raw = _bundle_bytes(plan, approval)
        _write_exclusive(target, raw)
        _require(_regular_bytes(target)[0] == raw, "recovery.bundle.export_mismatch")
    return target


def load_review_bundle(
    root: str | Path, work: ModuleWorkRef, path: Path,
) -> ReviewBundle:
    """Strict, read-only reconstruction; no claim about current live state."""
    try:
        _external_directory(root, path.parent)
        match = _NAME.fullmatch(path.name)
        if match is None:
            raise RecoveryPlanBlocked("recovery.bundle.filename")
        raw, identity = _regular_bytes(path)
        value = strict_json_loads(raw)
        template = canonical_json_bytes(value["admission_template"])
        retained = _decode(template, work, work_root(root, work) / "state", match[1])
        _require(
            raw == _bundle_bytes(retained.plan, retained.approval)
            and _regular_bytes(path) == (raw, identity),
            "recovery.bundle.invalid_bytes",
        )
        return ReviewBundle(
            retained.plan, retained.approval, _digest(raw), retained.admission_sha256,
        )
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, OSError, ValueError, TypeError, KeyError) as error:
        raise RecoveryPlanBlocked("recovery.bundle.invalid_evidence") from error


def _renew(
    root: str | Path, work: ModuleWorkRef, path: Path, *,
    reviewed_bundle_sha256: str, actor: str, exclusive_local_custody: bool,
) -> ReviewBundle:
    bundle = load_review_bundle(root, work, path)
    _require(
        reviewed_bundle_sha256 == bundle.bundle_sha256
        and actor == bundle.approval.actor and exclusive_local_custody is True,
        "recovery.bundle.renewed_approval_required",
    )
    return bundle


def admit_exported_review(
    root: str | Path, work: ModuleWorkRef, path: Path, *,
    reviewed_bundle_sha256: str, actor: str, exclusive_local_custody: bool,
    standards_library: object | None = None,
) -> JournalAdmission:
    """Renew exact review, sync bundle and admit under normal guarded validation."""
    bundle = _renew(
        root, work, path, reviewed_bundle_sha256=reviewed_bundle_sha256,
        actor=actor, exclusive_local_custody=exclusive_local_custody,
    )
    _sync_verified(path, _bundle_bytes(bundle.plan, bundle.approval))
    return admit_recovery(
        root, bundle.plan, bundle.approval, standards_library=standards_library,
    )


def prepare_exported_prefix_repair(
    root: str | Path, work: ModuleWorkRef, path: Path, *,
    standards_library: object | None = None,
) -> PrefixRepair:
    """Read-only proposal even when the live admission is absent or incomplete."""
    bundle = load_review_bundle(root, work, path)
    return prepare_prefix_repair(
        root, bundle.plan, bundle.approval, standards_library=standards_library,
    )


def complete_exported_prefix_repair(
    root: str | Path, work: ModuleWorkRef, path: Path, reviewed: PrefixRepair, *,
    reviewed_bundle_sha256: str, reviewed_repair_sha256: str, actor: str,
    exclusive_local_custody: bool, standards_library: object | None = None,
) -> RestartAssessment:
    """Complete only the separately reviewed prefix; ordinary replay is separate."""
    bundle = _renew(
        root, work, path, reviewed_bundle_sha256=reviewed_bundle_sha256,
        actor=actor, exclusive_local_custody=exclusive_local_custody,
    )
    _sync_verified(path, _bundle_bytes(bundle.plan, bundle.approval))
    return complete_prefix_repair(
        root, bundle.plan, bundle.approval, reviewed,
        reviewed_repair_sha256=reviewed_repair_sha256,
        standards_library=standards_library,
    )
