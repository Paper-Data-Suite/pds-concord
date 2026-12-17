"""Read-only recovery disposition for unsupported evidence and reviewed paths.

A disposition is a local diagnostic observation, not permission to mutate.
In particular no legacy fence or unexplained orphan becomes actionable.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pds_core.routing_models import ModuleWorkRef

from concord.storage_recovery_diagnostics import (
    RecoveryObservation,
    inspect_recovery_state,
)
from concord.storage_recovery_plan import (
    RecoveryPlan,
    RecoveryPlanBlocked,
    prepare_recovery_plan,
)
from concord.storage_recovery_prefix import PrefixRepair, prepare_prefix_repair
from concord.storage_recovery_restart import RestartAssessment, assess_recovery_restart
from concord.storage_recovery_retained import load_retained_admission

DispositionKind = Literal[
    "no_interruption_observed", "review_plan", "review_retained",
    "review_prefix", "review_bundle", "operator_required",
    "standards_required", "retry_observation",
]


@dataclass(frozen=True, slots=True)
class RecoveryDisposition:
    kind: DispositionKind
    reason: str
    guidance: str
    observation: RecoveryObservation
    plan: RecoveryPlan | None = None
    restart: RestartAssessment | None = None
    prefix: PrefixRepair | None = None


def _escalate(observation: RecoveryObservation, reason: str) -> RecoveryDisposition:
    guidance = {
        "unsupported_namespace": (
            "Preserve the workspace and obtain operator review of unsupported "
            "paths or filesystem objects. Do not move or follow them."
        ),
        "committed_history_unverified": (
            "Preserve all evidence. Obtain operator review and a verified "
            "backup of the committed history; do not reconstruct a pointer "
            "from the highest revision."
        ),
        "catalog_fence": (
            "The catalog fence requires separate operator review. Do not clear "
            "it or rebuild the catalog while its ownership is unresolved."
        ),
        "guard_unavailable": (
            "The supported local guard is unavailable. Obtain operator review "
            "of the storage protocol; do not create or replace a guard here."
        ),
        "transaction_unproven": (
            "Owner or transaction provenance is unproven. Preserve legacy, "
            "foreign or malformed fences; obtain offline operator review. "
            "A free guard, PID or age is not proof of legacy writer inactivity."
        ),
        "unexplained_material": (
            "Preserve unexplained records, snapshots, directories and pointer "
            "temporary files. Obtain operator review of their provenance. "
            "Do not adopt, relocate or delete them on this evidence."
        ),
        "initial_state_unproven": (
            "No verified current pointer or positive initial-creation proof "
            "is available. Preserve the namespace and obtain operator review "
            "of historical evidence or a verified backup."
        ),
        "pending_evidence_unproven": (
            "The pending recovery cannot be verified or repaired by exact "
            "prefix completion. Preserve the journal and all sources and "
            "copies; obtain operator review. Do not clear the pending gate."
        ),
    }.get(reason, (
        "Recovery evidence does not establish a supported plan. Preserve all "
        "bytes and obtain operator review; do not clear any fence or journal."
    ))
    return RecoveryDisposition("operator_required", reason, guidance, observation)


def _retry(observation: RecoveryObservation) -> RecoveryDisposition:
    return RecoveryDisposition(
        "retry_observation", "observation_unstable",
        "No stable observation is available. Stop competing operations and "
        "inspect again under local custody. Do not modify recovery evidence.",
        observation,
    )


def _pending(
    root: str | Path, work: ModuleWorkRef, observation: RecoveryObservation,
    standards_library: object | None,
) -> RecoveryDisposition:
    try:
        retained = load_retained_admission(root, work)
    except RecoveryPlanBlocked:
        return RecoveryDisposition(
            "review_bundle", "retained_admission_unavailable",
            "Locate the exact external review bundle, if retained. Review "
            "its binding and the incomplete admission before any repair. "
            "Without that evidence, obtain operator review; leave the gate in place.",
            observation,
        )
    plan, approval = retained.plan, retained.approval
    restart = assess_recovery_restart(
        root, plan, approval, standards_library=standards_library,
    )
    if restart.phase not in {"blocked", "archived"}:
        return RecoveryDisposition(
            "review_retained", "retained_recovery_verified",
            "Review the retained plan and restart assessment. Renew exact "
            "authorization and exclusive local custody before guarded replay.",
            observation, plan=plan, restart=restart,
        )
    try:
        prefix = prepare_prefix_repair(
            root, plan, approval, standards_library=standards_library,
        )
    except RecoveryPlanBlocked:
        return _escalate(observation, "pending_evidence_unproven")
    return RecoveryDisposition(
        "review_prefix", "exact_prefix_repair_available",
        "Review the exact prefix repair digest separately from the original "
        "plan. Renew authorization and exclusive local custody. Ordinary "
        "replay remains separate and must revalidate after repair.",
        observation, plan=plan, prefix=prefix,
    )


def _classify(
    root: str | Path, work: ModuleWorkRef, observation: RecoveryObservation,
    standards_library: object | None,
) -> RecoveryDisposition:
    if not observation.stable_observation:
        if "recovery.inventory_unavailable" in observation.blockers:
            return _escalate(observation, "unsupported_namespace")
        return _retry(observation)
    labels = {e.relative_path: e.classification for e in observation.entries}
    if any(
        label == "unsafe" or (label == "unknown" and path != "recovery")
        for path, label in labels.items()
    ):
        return _escalate(observation, "unsupported_namespace")
    if "recovery.standards_context_required" in observation.blockers:
        return RecoveryDisposition(
            "standards_required", "standards_context_required",
            "Supply the applicable Core Standards library and repeat inspection. "
            "Missing validation context is not proof of damaged records.",
            observation,
        )
    if observation.closure_status in {"invalid", "blocked"}:
        return _escalate(observation, "committed_history_unverified")
    if ".locks/catalog.lock" in labels:
        return _escalate(observation, "catalog_fence")
    if "recovery" in labels:
        if labels["recovery"] != "unknown":
            return _escalate(observation, "unsupported_namespace")
        return _pending(root, work, observation, standards_library)
    if (observation.transaction_phase == "none"
            and "pointer_temp" not in labels.values()):
        if any(
            label in {"unpublished", "unpublished_directory", "pointer_temp"}
            for label in labels.values()
        ):
            return _escalate(observation, "unexplained_material")
        if observation.closure_status in {"empty", "verified"} and not any(
            label in {"unclassified", "transaction_evidence", "lock_unknown"}
            for label in labels.values()
        ):
            return RecoveryDisposition(
                "no_interruption_observed", "no_supported_interruption_detected",
                "No canonical interruption was observed. This is not a "
                "write-availability, archive-integrity or writer-liveness check.",
                observation,
            )
        return _escalate(observation, "initial_state_unproven")
    if observation.transaction_phase == "unknown":
        return _escalate(observation, "transaction_unproven")
    try:
        plan = prepare_recovery_plan(
            root, work, standards_library=standards_library,
        )
    except RecoveryPlanBlocked as error:
        # Only known internal reason codes are surfaced. Never render arbitrary
        # exception text, filesystem paths, or record bodies to the operator.
        reason = {
            "recovery.plan.foreign_owner": "transaction_unproven",
            "recovery.plan.transaction_unproven": "transaction_unproven",
            "recovery.plan.guard_unavailable": "guard_unavailable",
            "recovery.plan.unexplained_file": "unexplained_material",
            "recovery.plan.unexplained_directory": "unexplained_material",
            "recovery.plan.owner_only_empty_unproven": "initial_state_unproven",
            "recovery.plan.committed_closure_unverified": "initial_state_unproven",
        }.get(str(error), "plan_unproven")
        return _escalate(observation, reason)
    if (
        plan.current_revision != observation.current_revision
        or plan.current_snapshot_sha256 != observation.current_snapshot_sha256
        or tuple(
            (e.relative_path, e.classification, e.byte_size, e.sha256)
            for e in plan.entries
        ) != tuple(
            (e.relative_path, e.classification, e.byte_size, e.sha256)
            for e in observation.entries
        )
    ):
        return _retry(observation)
    return RecoveryDisposition(
        "review_plan", "supported_plan_available",
        "Review the exact plan, export the durable review bundle, and obtain "
        "explicit authorization and exclusive local custody before admission. "
        "Do not infer writer inactivity from this observation.",
        observation, plan=plan,
    )


def inspect_recovery_disposition(
    workspace_root: str | Path, work: ModuleWorkRef,
    *, standards_library: object | None = None,
) -> RecoveryDisposition:
    """Route a read-only observation; do not acquire a lock or write any bytes.

    Unknown evidence is preserved in place. No result changes the canonical
    recovery policy. Guarded executors retain independent mutation checks.
    """
    observation = inspect_recovery_state(
        workspace_root, work, standards_library=standards_library,
    )
    result = _classify(workspace_root, work, observation, standards_library)
    if observation != inspect_recovery_state(
        workspace_root, work, standards_library=standards_library,
    ):
        return _retry(observation)
    return result
