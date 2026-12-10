"""R1-E2: admit a reviewed plan into a durable, fail-closed journal.

No canonical relocation, fence finalization or completion is implemented here.
Approval is explicit operator attribution and custody attestation, not identity
authentication or automatic filesystem/remote-writer verification.
"""

from __future__ import annotations

import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from concord.storage import (
    _fsync_directory_if_supported,
    _write_exclusive,
    read_canonical_bytes,
)
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_plan import (
    RecoveryPlan,
    RecoveryPlanBlocked,
    revalidate_recovery_plan,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads

Filesystem = Literal["ntfs", "ext4"]


@dataclass(frozen=True, slots=True)
class RecoveryApproval:
    reviewed_plan_sha256: str
    actor: str
    approved: bool
    exclusive_local_custody: bool
    filesystem: Filesystem


@dataclass(frozen=True, slots=True)
class JournalAdmission:
    plan_sha256: str
    journal_sha256: str
    relative_path: str


class RecoveryJournalPending(ConcordStorageError):
    """Admission may have created a pending namespace; never clear it blindly."""


def _check_approval(plan: RecoveryPlan, approval: RecoveryApproval) -> None:
    if not isinstance(approval, RecoveryApproval):
        raise RecoveryPlanBlocked("recovery.approval.required")
    if approval.approved is not True:
        raise RecoveryPlanBlocked("recovery.approval.required")
    if approval.exclusive_local_custody is not True:
        raise RecoveryPlanBlocked("recovery.approval.custody_required")
    if (
        not isinstance(approval.actor, str)
        or not approval.actor
        or approval.actor != approval.actor.strip()
        or len(approval.actor) > 128
        or not approval.actor.isprintable()
    ):
        raise RecoveryPlanBlocked("recovery.approval.actor_invalid")
    if approval.reviewed_plan_sha256 != plan.sha256:
        raise RecoveryPlanBlocked("recovery.approval.digest_mismatch")
    if (sys.platform, approval.filesystem) not in {
        ("win32", "ntfs"), ("linux", "ext4")
    }:
        raise RecoveryPlanBlocked("recovery.approval.filesystem_unsupported")


def _journal_bytes(plan: RecoveryPlan, approval: RecoveryApproval) -> bytes:
    return canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_recovery_admission",
        "status": "admitted_pending",
        "plan_sha256": plan.sha256,
        "plan": strict_json_loads(plan.canonical_bytes()),
        "approval": {
            "reviewed_plan_sha256": approval.reviewed_plan_sha256,
            "actor": approval.actor,
            "approved": True,
            "exclusive_local_custody_attested": True,
            "filesystem_attested": approval.filesystem,
        },
    })


def admit_recovery(
    workspace_root: str | Path,
    plan: RecoveryPlan,
    approval: RecoveryApproval,
    *,
    standards_library: object | None = None,
) -> JournalAdmission:
    """Persist authorization under exclusion; do not execute any plan actions.

    Caller must establish exclusive local custody (including absence of
    legacy, remote and sync writers) and filesystem suitability independently.
    Only a newly admitted journal is supported; resume belongs to R1-F.
    Any failure after namespace creation leaves a conservative write gate.
    """
    _check_approval(plan, approval)
    state = work_root(workspace_root, plan.work) / "state"
    guard = state / ".locks" / "canonical.guard"
    namespace = state / "recovery"
    started = False
    try:
        with exclusive_local_guard(guard, create=False):
            revalidate_recovery_plan(
                workspace_root, plan, approval.reviewed_plan_sha256,
                standards_library=standards_library,
            )
            # Revalidation compares the original plan to the live inventory
            # and rejects any existing recovery namespace. Use exclusive
            # mkdir, not exist_ok, and never roll back an uncertain admission.
            data = _journal_bytes(plan, approval)
            started = True
            namespace.mkdir(mode=0o700)
            _fsync_directory_if_supported(state)
            transaction = namespace / plan.transaction_token
            transaction.mkdir(mode=0o700)
            _fsync_directory_if_supported(namespace)
            journal = transaction / "admission.json"
            _write_exclusive(journal, data)
            if read_canonical_bytes(journal) != data:
                raise RecoveryJournalPending("recovery.journal.verification_failed")
            return JournalAdmission(
                plan.sha256,
                hashlib.sha256(data).hexdigest(),
                journal.relative_to(state).as_posix(),
            )
    except (ConcordStorageError, OSError, ValueError) as error:
        if started:
            raise RecoveryJournalPending(
                "recovery.journal.admission_uncertain; inspect pending namespace"
            ) from error
        raise
