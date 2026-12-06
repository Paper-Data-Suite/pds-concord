"""#155 E1b: explicit publication successor, withdrawal and historical reads."""

from __future__ import annotations

from dataclasses import replace

import pytest
from issue140_slice2_fixtures import WitnessWorkspace
from issue155_collection import cluster_one_artifact
from issue155_harness import require_delta, run_menu, snapshot_tree
from issue155_publication import qualify_bounded_artifact
from pds_core.academic_work_registration_storage import (
    load_current_academic_work_registration,
)
from pds_core.publication_storage import (
    get_current_publication_record,
    list_publication_record_set,
    load_publication_record,
    load_publication_withdrawal,
    verify_publication_manifest,
)
from pds_core.registry_paths import publication_record_path
from pds_core.routing_models import ModuleWorkRef
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    PAUSE,
    entry,
    open_activity_steps,
    step,
)

from concord.academic_result_manifest_generation import (
    GenerateAcademicResultManifestRequest,
    load_academic_result_manifest_revision,
)
from concord.academic_result_publication import (
    ConcordAcademicResultPublicationConflictError,
    load_concord_publication_series_status,
    supersede_concord_academic_results,
    withdraw_concord_academic_result_publication,
)
from concord.academic_result_reader import read_academic_result_manifest
from concord.pds_contract import CONCORD_ACADEMIC_RESULT_RECORD_SET_ID
from concord.storage import load_current_record_graph, load_record_graph_at_snapshot
from concord.workflows import (
    ActivitySummary,
    ReplaceScoreRequest,
    ScoreEvidenceLinkSpec,
    WorkflowActor,
    replace_score,
)

SUCCESSOR = "issue155-synthetic-cluster-score-successor"
LINK = "issue155-synthetic-cluster-link-successor"
CORRECTION = "issue155-synthetic-cluster-correction"
REASON = "Synthetic revised Cluster judgment after evidence reconsideration."
WITHDRAWAL_REASON = "Synthetic temporary stop for assessment review."


def qualify_publication_lifecycle(
    fixture: WitnessWorkspace, source: ActivitySummary, target: ActivitySummary,
) -> None:
    root = fixture.root
    work = ModuleWorkRef("concord", target.class_id, target.activity_id)
    source_work = ModuleWorkRef("concord", source.class_id, source.activity_id)
    record_set = CONCORD_ACADEMIC_RESULT_RECORD_SET_ID
    kind = "academic_result_set"
    library = fixture.standards
    source_tree = root / "classes" / source.class_id
    source_before = snapshot_tree(source_tree)
    first = get_current_publication_record(root, work, kind, record_set)
    assert first is not None and first.record_set_revision == 1
    first_path = verify_publication_manifest(root, first)
    first_raw = first_path.read_bytes()
    first_record = publication_record_path(root, first.publication_id)
    first_record_bytes = first_record.read_bytes()
    first_manifest = read_academic_result_manifest(first_raw)
    registration = load_current_academic_work_registration(root, work)
    original = load_current_record_graph(root, work, standards_library=library)
    assert first_manifest.projection.source_snapshot_revision == (
        original.snapshot_revision
    )
    predecessor = next(
        score for score in original.graph.score_records
        if score.target_reference.target_kind == "concord_group"
    )
    assert type(predecessor.value) is int and predecessor.value == 4
    (old_link,) = tuple(
        link for link in original.graph.score_evidence_links
        if link.score_record_id == predecessor.score_record_id
    )
    # Deliberate public native correction service; no ordinary correction-menu
    # coverage is claimed here. Preserve the explicit evidence/subject context.
    result = replace_score(
        ReplaceScoreRequest(
            class_id=target.class_id, activity_id=target.activity_id,
            score_record_id=predecessor.score_record_id,
            replacement_score_record_id=SUCCESSOR, correction_id=CORRECTION,
            reason=REASON, target_reference=predecessor.target_reference,
            criterion_id=predecessor.criterion_id,
            scoring_scale_id=predecessor.scoring_scale_id,
            session_id=predecessor.session_id,
            disposition="scored", value=3, basis=predecessor.basis,
            privacy_policy=predecessor.privacy_policy,
            expected_snapshot_revision=original.snapshot_revision,
            actor=WorkflowActor(actor_id=ACTOR),
            evidence_links=(ScoreEvidenceLinkSpec(
                score_evidence_link_id=LINK,
                evidence_reference=old_link.evidence_reference,
                evidence_locator=old_link.evidence_locator,
                subject_context=old_link.subject_context,
                relevance_description=old_link.relevance_description,
                significance=old_link.significance,
                moderation_record_id=old_link.moderation_record_id,
            ),),
        ),
        workspace_root=root, standards_library=library,
    )
    revised = load_current_record_graph(root, work, standards_library=library)
    assert revised.snapshot_revision == original.snapshot_revision + 1
    assert result.commit.snapshot_revision == revised.snapshot_revision
    assert result.score_record_id == SUCCESSOR
    assert result.score_evidence_link_ids == (LINK,)
    graph = revised.graph
    successor = next(item for item in graph.score_records
                     if item.score_record_id == SUCCESSOR)
    assert successor.supersedes_score_record_id == predecessor.score_record_id
    assert successor.target_reference == predecessor.target_reference
    assert successor.criterion_id == predecessor.criterion_id
    assert successor.scoring_scale_id == predecessor.scoring_scale_id
    assert successor.session_id == predecessor.session_id
    assert successor.score_kind == "local" and successor.standard_id is None
    assert successor.scorer.actor_id == ACTOR
    assert type(successor.value) is int and successor.value == 3
    assert tuple(item for item in graph.score_records
                 if item.score_record_id != SUCCESSOR) == original.graph.score_records
    new_link = next(item for item in graph.score_evidence_links
                    if item.score_evidence_link_id == LINK)
    assert new_link.score_record_id == SUCCESSOR
    assert new_link.evidence_reference == old_link.evidence_reference
    assert new_link.subject_context == old_link.subject_context
    assert tuple(item for item in graph.score_evidence_links
                 if item.score_evidence_link_id != LINK) == (
        original.graph.score_evidence_links
    )
    (correction,) = graph.correction_records
    assert correction.correction_id == CORRECTION
    assert correction.target_reference.record_id == predecessor.score_record_id
    assert correction.replacement_reference is not None
    assert correction.replacement_reference.record_id == SUCCESSOR
    assert correction.correcting_actor.actor_id == ACTOR
    assert graph == replace(
        original.graph, score_records=graph.score_records,
        score_evidence_links=graph.score_evidence_links,
        correction_records=graph.correction_records,
    )
    # A native correction must not silently supersede a shared result.
    assert get_current_publication_record(root, work, kind, record_set) == first
    assert list_publication_record_set(root, work, kind, record_set) == (first,)
    assert first_path.read_bytes() == first_raw

    prefix = (
        *open_activity_steps(root, target),
        step("share", "6", "6. Share"),
        step("publish", "3", "3. Share results"),
        step("reason", "1", "Manifest Revision Reason", "1. Native State Change"),
    )
    anchors = (
        f"Activity: {target.title}", "Scores included: 3",
        "Current / historical Scores: 2 / 1",
        "Standards-backed / Activity-specific Scores: 1 / 2", ACTOR,
    )
    before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", *anchors, prompt=CONFIRM),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *prefix,
            step("confirm", "SHARE", *anchors, prompt=CONFIRM),
            step("receipt", "", "Results Shared", "Shared revision: 2", prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    second = get_current_publication_record(root, work, kind, record_set)
    assert second is not None and second.record_set_revision == 2
    assert second.supersedes_publication_id == first.publication_id
    assert second.work == first.work
    assert second.source_record == first.source_record
    assert second.capabilities == first.capabilities
    assert second.academic_work_registration_revision == 1
    second_path = verify_publication_manifest(root, second)
    second_raw = second_path.read_bytes()
    second_record = publication_record_path(root, second.publication_id)
    second_record_bytes = second_record.read_bytes()
    second_manifest = read_academic_result_manifest(second_raw)
    assert second_manifest.projection.source_snapshot_revision == (
        revised.snapshot_revision
    )
    assert second_manifest.projection.revision_reason == "native_state_change"
    assert second_manifest.projection.generated_by.actor_id == ACTOR
    items = {score.score_record_id: score for score in second_manifest.scores}
    assert len(items) == 3
    assert items[predecessor.score_record_id].current_state == "superseded"
    assert items[predecessor.score_record_id].value == 4
    assert items[SUCCESSOR].current_state == "current"
    assert items[SUCCESSOR].supersedes_score_record_id == predecessor.score_record_id
    assert type(items[SUCCESSOR].value) is int and items[SUCCESSOR].value == 3
    assert items[SUCCESSOR].target_reference == (
        items[predecessor.score_record_id].target_reference
    )
    individual = next(item for item in first_manifest.scores
                      if item.target_reference.target_kind == "core_student")
    assert items[individual.score_record_id] == individual
    assert len(second_manifest.score_evidence_links) == 3
    assert second_manifest.standards_result_projection == (
        first_manifest.standards_result_projection
    )
    assert first_record.read_bytes() == first_record_bytes
    assert first_path.read_bytes() == first_raw
    assert load_academic_result_manifest_revision(root, work, 1).manifest == (
        first_manifest
    )
    assert load_record_graph_at_snapshot(
        root, work, original.snapshot_revision, standards_library=library,
    ) == original

    request = GenerateAcademicResultManifestRequest(
        class_id=target.class_id, activity_id=target.activity_id,
        expected_snapshot_revision=revised.snapshot_revision,
        actor=WorkflowActor(actor_id=ACTOR), revision_reason="native_state_change",
    )
    replay = supersede_concord_academic_results(
        request, expected_current_publication_id=first.publication_id,
        workspace_root=root, standards_library=library,
        clock=lambda: second_manifest.generated_at,
    )
    assert replay.disposition == "existing" and replay.publication == second
    assert replay.manifest_generation.content == second_raw
    assert set(list_publication_record_set(root, work, kind, record_set)) == {
        first, second,
    }
    before = snapshot_tree(root)
    with pytest.raises(ConcordAcademicResultPublicationConflictError):
        supersede_concord_academic_results(
            request, expected_current_publication_id="nonexistent-publication",
            workspace_root=root, standards_library=library,
        )
    require_delta(before, snapshot_tree(root), {})
    artifact_id = cluster_one_artifact(fixture, target)
    qualify_bounded_artifact(fixture, first_manifest, artifact_id)

    history_prefix = (
        *open_activity_steps(root, target),
        step("share", "6", "6. Share"),
        step("history", "4", "4. View sharing history"),
    )
    before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *history_prefix,
            step("history-receipt", "", "Shared revisions: 2",
                 "Current shared revision: 2", "Revision 1: earlier",
                 "Revision 2: current", prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    stop = (
        *open_activity_steps(root, target),
        step("share", "6", "6. Share"),
        step("stop", "5", "5. Stop sharing current results"),
        step("reason", WITHDRAWAL_REASON, "Stop Sharing", prompt="Reason: "),
    )
    anchors = (
        f"Activity: {target.title}", "Current shared revision: 2",
        f"Reason: {WITHDRAWAL_REASON}",
    )
    run_menu(
        entry,
        (
            *stop,
            step("cancel", "", *anchors, prompt=CONFIRM),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *stop,
            step("confirm", "STOP", *anchors, prompt=CONFIRM),
            step("receipt", "", "Sharing Stopped",
                 "The current shared results are no longer selectable.", prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    withdrawal = load_publication_withdrawal(root, second.publication_id)
    assert withdrawal is not None
    assert withdrawal.publication_id == second.publication_id
    assert load_publication_withdrawal(root, first.publication_id) is None
    assert get_current_publication_record(root, work, kind, record_set) is None
    state = load_concord_publication_series_status(
        target.class_id, target.activity_id, workspace_root=root,
    )
    assert state.core_head == second
    assert state.core_head_withdrawal == withdrawal
    assert state.current_selectable_publication is None
    assert state.producer_revisions == (1, 2)
    replay_stop = withdraw_concord_academic_result_publication(
        target.class_id, target.activity_id, publication_id=second.publication_id,
        reason=WITHDRAWAL_REASON, workspace_root=root,
    )
    assert replay_stop.disposition == "existing"
    assert replay_stop.withdrawal == withdrawal
    before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *history_prefix,
            step("history-receipt", "", "Shared revisions: 2",
                 "Currently shared: no", "Revision 1: earlier",
                 "Revision 2: withdrawn", prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    # Historical bytes remain addressable; an explicitly authorized historical
    # read is NOT current discovery or a grant conferred by withdrawal.
    qualify_bounded_artifact(fixture, first_manifest, artifact_id)
    assert first_record.read_bytes() == first_record_bytes
    assert second_record.read_bytes() == second_record_bytes
    assert first_path.read_bytes() == first_raw
    assert second_path.read_bytes() == second_raw
    assert load_publication_record(root, first.publication_id) == first
    assert load_publication_record(root, second.publication_id) == second
    assert load_current_record_graph(root, work, standards_library=library) == revised
    assert load_current_academic_work_registration(root, work) == registration
    assert load_current_academic_work_registration(root, source_work) is None
    assert get_current_publication_record(root, source_work, kind, record_set) is None
    require_delta(source_before, snapshot_tree(source_tree), {})
