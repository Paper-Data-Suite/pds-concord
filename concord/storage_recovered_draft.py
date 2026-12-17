"""Reviewed reconstruction of a draft from ambiguous first-save evidence.

Never publish the source pointer, clear its fences, or call its data committed.
Only a complete initial Activity/Session setup can be reconstructed here.
"""
from __future__ import annotations

import hashlib
import socket
import sys
from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from pds_core.routing_models import ModuleWorkRef, module_work_ref_to_dict

from concord.model_conversion import record_to_dict
from concord.model_validation import ConcordRecordGraph, validate_record_graph
from concord.models import Activity, PrivacyPolicy, Session
from concord.storage import (
    _require_lexical_workspace_root,
    _require_safe_storage_directories,
    _validate_canonical_write_history,
    _validate_loaded_graph_standards,
    commit_record_batch,
    load_current_record_graph,
    load_record_graph_at_snapshot,
    load_work_snapshot,
)
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import canonical_guard_path, state_path, work_root
from concord.storage_recovery_diagnostics import (
    _POINTER_TEMP,
    _checked_bytes,
    _inventory,
)
from concord.storage_recovery_guard import exclusive_local_guard
from concord.storage_recovery_journal import RecoveryApproval
from concord.storage_recovery_plan import RecoveryPlanBlocked, _parents
from concord.storage_recovery_retained import verify_initial_archives
from concord.storage_serialization import canonical_json_bytes, strict_json_loads
from concord.storage_transaction import owner_token, parse_prepared, parse_publication
from concord.workflows.context import provenance, require_core_class
from concord.workflows.errors import ConcordWorkflowError
from concord.workflows.models import WorkflowActor


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class RecoveredDraftReview:
    source: ModuleWorkRef
    target: ModuleWorkRef
    source_evidence_sha256: str
    source_snapshot_sha256: str
    actor: str
    activity: Activity
    session: Session

    @property
    def sha256(self) -> str:
        return _digest(canonical_json_bytes({
            "schema": "concord_recovered_draft_review_v1",
            "source": module_work_ref_to_dict(self.source),
            "target": module_work_ref_to_dict(self.target),
            "source_evidence_sha256": self.source_evidence_sha256,
            "source_snapshot_sha256": self.source_snapshot_sha256,
            "actor": self.actor,
            "activity": record_to_dict(self.activity),
            "session": record_to_dict(self.session),
        }))


@dataclass(frozen=True, slots=True)
class RecoveredDraftResult:
    target: ModuleWorkRef
    review_sha256: str
    initial_snapshot_sha256: str
    already_created: bool


def prepare_recovered_draft(
    root: str | Path, source: ModuleWorkRef, actor: str,
    *, standards_library: object | None = None,
) -> RecoveredDraftReview:
    """Validate candidate contents, not historical publication; zero writes."""
    try:
        _require(
            isinstance(actor, str) and bool(actor) and actor == actor.strip()
            and len(actor) <= 128 and actor.isprintable(),
            "recovery.draft.actor_invalid",
        )
        _require_lexical_workspace_root(root)
        _require_safe_storage_directories(root, source)
        state = state_path(root, source)
        before = _inventory(state)
        _require(
            "current.json" not in before and
            all(e.kind not in {"unknown", "unsafe"} for e in before.values()),
            "recovery.draft.unsupported_source",
        )
        _require(
            {p.name for p in work_root(root, source).iterdir()} == {"state"},
            "recovery.draft.additional_work_files",
        )
        guard = before.get(".locks/canonical.guard")
        _require(guard is not None and guard.kind == "guard",
                 "recovery.draft.guard_required")
        owner = _checked_bytes(state, before, ".locks/write.lock")
        token = owner_token(owner, source, "canonical_commit")
        _require(strict_json_loads(owner)["host"] == socket.gethostname(),
                 "recovery.draft.foreign_owner")
        raw = _checked_bytes(state, before, ".locks/transaction.prepared.json")
        intent = parse_prepared(raw, source, token)
        _require(intent.base_revision == 0 and intent.initial_pristine,
                 "recovery.draft.initial_intent_required")
        attempted = _checked_bytes(state, before, ".locks/transaction.publication.json")
        target_digest = parse_publication(attempted, source, token, raw)
        snapshot, digest = load_work_snapshot(root, source, 1)
        loaded = load_record_graph_at_snapshot(root, source, 1)
        _require(
            digest == loaded.snapshot_sha256 == target_digest
            and len(snapshot.records) == 2
            and all(ref.record_revision == 1 for ref in snapshot.records)
            and {ref.record_kind for ref in snapshot.records}
            == {"activity", "session"},
            "recovery.draft.complete_setup_required",
        )
        expected = {"work.json", "snapshots/1.json"} | {
            f"records/{ref.record_kind}/{ref.record_id}/revisions/1.json"
            for ref in snapshot.records
        }
        _require(set(intent.paths) == expected, "recovery.draft.intent_scope")
        files = expected | {
            ".locks/write.lock", ".locks/transaction.prepared.json",
            ".locks/transaction.publication.json",
        }
        directories = _parents(files) | {".", "records", "snapshots", ".locks"}
        for name, item in before.items():
            _require(
                (item.kind == "file" and (
                    name in files or _POINTER_TEMP.fullmatch(name) is not None
                ))
                or (item.kind == "directory" and name in directories)
                or (item.kind == "guard" and name == ".locks/canonical.guard")
                or (item.kind == "archive" and name == "recovery-history"),
                "recovery.draft.unexplained_material",
            )
        if "recovery-history" in before:
            verify_initial_archives(root, source)
        graph: ConcordRecordGraph = loaded.graph
        _validate_loaded_graph_standards(graph, standards_library)
        _require(len(graph.activities) == len(graph.sessions) == 1,
                 "recovery.draft.complete_setup_required")
        original, first = graph.activities[0], graph.sessions[0]
        _require(first.sequence == 1, "recovery.draft.first_session_required")
        require_core_class(root, source.class_id)
        # A single deterministic target prevents retries from making duplicates.
        # Copy only setup fields, with fresh teacher attribution and no old
        # lifecycle, references, evidence, schedules or operational history.
        target = ModuleWorkRef(
            module_id="concord", class_id=source.class_id,
            work_id=f"recovered-{token}",
        )
        _require(target != source, "recovery.draft.target_is_source")
        preview = replace(
            provenance(
                WorkflowActor(actor_id=actor),
                clock=lambda: datetime(1970, 1, 1, tzinfo=timezone.utc),
            ), application_version=None,
        )
        activity = Activity(
            activity_id=target.work_id, class_reference=original.class_reference,
            title=original.title + " (recovered draft)",
            description=original.description,
            activity_type=original.activity_type,
            scoring_orientation=original.scoring_orientation,
            status="draft", created_provenance=preview,
            standards_profile_id=original.standards_profile_id,
            focus_standard_ids=original.focus_standard_ids,
            privacy_policy=PrivacyPolicy(classification="teacher_restricted"),
        )
        session = Session(
            session_id="session-1", activity_id=target.work_id, sequence=1,
            status="planned", created_provenance=preview, label=first.label,
        )
        proposed = ConcordRecordGraph(activities=(activity,), sessions=(session,))
        validate_record_graph(proposed)
        _validate_loaded_graph_standards(proposed, standards_library)
        _require(before == _inventory(state), "recovery.draft.source_changed")
        return RecoveredDraftReview(
            source, target, _digest(canonical_json_bytes({
                "state": str(state), "entries": {
                    name: asdict(item) for name, item in before.items()
                },
            })), digest, actor, activity, session,
        )
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, ConcordWorkflowError, ValueError, OSError) as error:
        raise RecoveryPlanBlocked("recovery.draft.evidence_invalid") from error


def _note(review: RecoveredDraftReview) -> str:
    return (
        f"Recovered draft; original publication unverified; "
        f"source={review.source.class_id}/{review.source.work_id}; "
        f"evidence={review.source_evidence_sha256}; review={review.sha256}"
    )


def _existing_result(
    root: str | Path, review: RecoveredDraftReview,
    standards_library: object | None,
) -> RecoveredDraftResult | None:
    """Only recognize the exact prior draft, or a proven empty target."""
    target = review.target
    _require_safe_storage_directories(root, target)
    location = work_root(root, target)
    try:
        location.lstat()
    except FileNotFoundError:
        return None
    _require(
        {p.name for p in location.iterdir()} == {"state"},
        "recovery.draft.target_occupied",
    )
    state = state_path(root, target)
    before = _inventory(state)
    _require(
        all(item.kind not in {"unknown", "unsafe"} for item in before.values()),
        "recovery.draft.target_recovery_required",
    )
    if "current.json" not in before:
        # A target interrupted before publication can be reviewed and cleared
        # by the existing initial-recovery protocol, then retried here.
        _require(
            set(before) <= {
                ".", ".locks", ".locks/canonical.guard", "records",
                "snapshots", "recovery-history",
            }
            and all(item.kind in {"directory", "guard", "archive"}
                    for item in before.values()),
            "recovery.draft.target_recovery_required",
        )
        if "recovery-history" in before:
            verify_initial_archives(root, target)
        _require(before == _inventory(state), "recovery.draft.target_changed")
        return None
    _require(
        not any(name in before for name in (
            ".locks/write.lock", ".locks/catalog.lock",
            ".locks/transaction.prepared.json", ".locks/transaction.publication.json",
            "recovery",
        )),
        "recovery.draft.target_recovery_required",
    )
    current = load_current_record_graph(
        root, target, standards_library=standards_library,
    )
    snapshot, _ = load_work_snapshot(root, target, current.snapshot_revision)
    _validate_canonical_write_history(root, target, snapshot)
    first = load_record_graph_at_snapshot(root, target, 1)
    graph: ConcordRecordGraph = first.graph
    _require(len(graph.activities) == len(graph.sessions) == 1,
             "recovery.draft.target_occupied")
    created = graph.activities[0].created_provenance
    _require(
        created.actor == review.activity.created_provenance.actor
        and created.source_kind == "manual" and created.note == _note(review)
        and graph == ConcordRecordGraph(
            activities=(replace(review.activity, created_provenance=created),),
            sessions=(replace(review.session, created_provenance=created),),
        ),
        "recovery.draft.target_occupied",
    )
    _require(before == _inventory(state), "recovery.draft.target_changed")
    return RecoveredDraftResult(target, review.sha256, first.snapshot_sha256, True)


def create_recovered_draft(
    root: str | Path, review: RecoveredDraftReview, approval: RecoveryApproval,
    *, standards_library: object | None = None,
) -> RecoveredDraftResult:
    """Explicitly create one independent draft; never change source bytes.

    A destination interrupted during creation is not overwritten or guessed.
    Use Storage Recovery on that destination before retrying. The caller
    attests local exclusive custody across both Activities.
    """
    _require(
        isinstance(approval, RecoveryApproval)
        and approval.approved is True and approval.exclusive_local_custody is True
        and approval.actor == review.actor
        and approval.reviewed_plan_sha256 == review.sha256
        and (sys.platform, approval.filesystem) in {
            ("win32", "ntfs"), ("linux", "ext4"),
        },
        "recovery.draft.approval_required",
    )
    _require_lexical_workspace_root(root)
    _require_safe_storage_directories(root, review.source)
    with exclusive_local_guard(canonical_guard_path(root, review.source), create=False):
        fresh = prepare_recovered_draft(
            root, review.source, review.actor, standards_library=standards_library,
        )
        _require(fresh == review, "recovery.draft.review_changed")
        existing = _existing_result(root, review, standards_library)
        if existing is not None:
            return existing
        created = replace(
            provenance(WorkflowActor(actor_id=review.actor)), note=_note(review),
        )
        committed = commit_record_batch(
            root, review.target,
            (replace(review.activity, created_provenance=created),
             replace(review.session, created_provenance=created)),
            expected_snapshot_revision=None, standards_library=standards_library,
        )
        _require(committed.snapshot_revision == 1, "recovery.draft.target_revision")
        _require(
            prepare_recovered_draft(
                root, review.source, review.actor,
                standards_library=standards_library,
            ) == review,
            "recovery.draft.source_changed",
        )
        return RecoveredDraftResult(
            review.target, review.sha256, committed.snapshot_sha256, False,
        )
