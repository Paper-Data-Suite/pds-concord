"""#155 D1a: real Review and explicitly scoped Moderation on returned work."""

from __future__ import annotations

from dataclasses import replace

from issue140_slice2_fixtures import WitnessWorkspace
from issue155_collection import cluster_one_artifact
from issue155_harness import PromptStep, require_delta, run_menu, snapshot_tree
from pds_core.routing_models import ModuleWorkRef
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    PAUSE,
    assessment_graph,
    entry,
    open_activity_steps,
    step,
)

from concord.model_validation import ConcordRecordGraph
from concord.storage import list_work_snapshots
from concord.workflows import ActivitySummary, list_groups
from concord.workflows.artifact_review import current_artifact_review
from concord.workflows.artifact_routine_review import inspect_artifact_routine_review
from concord.workflows.moderation import list_applicable_moderation_records
from concord.workflows.teacher_artifact_choices import list_teacher_artifact_choices

DETAIL_ID = "issue155-synthetic-detailed-review"
MODERATION_ID = "issue155-synthetic-cluster-moderation"
DETAIL_NOTE = "Synthetic teacher judgment after explicit occurrence inspection."
RATIONALE = "Synthetic judgment supports the named Cluster only."


def review_steps(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    return (
        *open_activity_steps(fixture.root, activity),
        step("review", "4", "4. Review", f"Activity: {activity.title}"),
        step("review-work", "1", "1. Review collected work"),
    )


def artifact_choice(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> PromptStep:
    artifact_id = cluster_one_artifact(fixture, activity)
    choices = list_teacher_artifact_choices(
        activity.class_id, activity.activity_id, workspace_root=fixture.root,
    )
    index = next(
        i for i, item in enumerate(choices, 1)
        if item.summary.artifact_instance_id == artifact_id
    )
    return step("artifact", str(index), f"{index}. {choices[index - 1].label}")


def quick_steps(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    return (
        *review_steps(fixture, activity),
        step("quick", "3", "3. Quick Review"),
        artifact_choice(fixture, activity),
        step("continue", "2", "2. Continue without opening"),
    )


def check_review(
    fixture: WitnessWorkspace, activity: ActivitySummary, before: ConcordRecordGraph,
    *, qualified: bool,
) -> None:
    graph = assessment_graph(fixture, activity)
    artifact_id = cluster_one_artifact(fixture, activity)
    assert len(graph.artifact_reviews) == 1
    record = graph.artifact_reviews[0]
    assert record.artifact_instance_id == artifact_id
    assert record.reviewer.actor_id == ACTOR
    assert record.supersedes_artifact_review_id is None
    assert record.readability_judgment == "readable"
    assert record.page_completeness_judgment == "complete"
    assert record.filing_judgment == "correct"
    assert record.author_judgment == record.subject_judgment == "confirmed"
    assert record.privacy_judgment == "teacher_restricted"
    assert record.privacy_policy.classification == "teacher_restricted"
    assert record.relevance_judgment == "relevant"
    assert record.moderation_requirement == "not_required"
    expected = "ready_with_qualification" if qualified else "ready"
    assert record.scoring_readiness == record.review_outcome == expected
    assert record.notes == (DETAIL_NOTE if qualified else None)
    if qualified:
        assert record.artifact_review_id == DETAIL_ID
    assert graph == replace(before, artifact_reviews=graph.artifact_reviews)
    current = current_artifact_review(
        activity.class_id, activity.activity_id, artifact_id,
        workspace_root=fixture.root,
    )
    assert current is not None and current.is_current
    assert current.artifact_review_id == record.artifact_review_id


def qualify_review(
    fixture: WitnessWorkspace, activity: ActivitySummary,
    *, detailed: bool,
) -> None:
    root = fixture.root
    before = assessment_graph(fixture, activity)
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    revisions = list_work_snapshots(root, work)
    artifact_id = cluster_one_artifact(fixture, activity)
    context = inspect_artifact_routine_review(
        activity.class_id, activity.activity_id, artifact_id, workspace_root=root,
    )
    assert context.eligibility.quick_review_eligible is not detailed
    assert context.current_review is None
    assert context.assembly_state == (
        "selection_required" if detailed else "assembled"
    )
    assert not before.artifact_reviews
    snapshot = snapshot_tree(root)
    if detailed:
        # An existing saved version does not automatically resolve ambiguity.
        run_menu(
            entry,
            (
                *quick_steps(fixture, activity),
                step("refused", "", "Quick Review is not available",
                     "unresolved occurrence selection", prompt=PAUSE),
                step("quit", "q", "5. Detailed Review"),
            ),
        )
        require_delta(snapshot, snapshot_tree(root), {})
        prefix = (
            *review_steps(fixture, activity),
            step("detailed", "5", "5. Detailed Review"),
            artifact_choice(fixture, activity),
            step("context", "", "Returned required pages: 2/2",
                 "Review judgments remain explicit.", prompt=PAUSE),
            step("id", DETAIL_ID, "Record Artifact Review",
                 prompt="Artifact Review ID: "),
            step("readability", "1", "Review Readability", "1. Readable"),
            step("completeness", "1", "Review Page Completeness", "1. Complete"),
            step("filing", "1", "Review Filing", "1. Correct"),
            step("author", "1", "Review Author Attribution", "1. Confirmed"),
            step("subject", "1", "Review Subject Attribution", "1. Confirmed"),
            step("privacy", "1", "Review Evidence Privacy", "1. Teacher Restricted"),
            step("relevance", "1", "Review Relevance", "1. Relevant"),
            step("moderation", "2", "Review Moderation Requirement", "2. Not Required"),
            step("readiness", "2", "Review Scoring Readiness",
                 "2. Ready With Qualification"),
            step("outcome", "2", "Review Outcome", "2. Ready With Qualification"),
            step("notes", DETAIL_NOTE, "Review Notes", prompt="Notes: "),
            step("record-privacy", "1", "Review Record Privacy",
                 "1. Teacher Restricted"),
        )
    else:
        prefix = (
            *quick_steps(fixture, activity),
            step("ready", "1", "1. Ready for scoring"),
        )
    expected = "ready_with_qualification" if detailed else "ready"
    anchors = (f"Outcome: {expected}", f"Scoring readiness: {expected}", ACTOR)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", *anchors, prompt=CONFIRM),
            step("quit", "q", "5. Detailed Review"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *prefix,
            step("confirm", "REVIEW", *anchors, prompt=CONFIRM),
            step("receipt", "", "Artifact Review Recorded", "Review:", prompt=PAUSE),
            step("quit", "q", "5. Detailed Review"),
        ),
    )
    check_review(fixture, activity, before, qualified=detailed)
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *review_steps(fixture, activity),
            step("current", "1", "1. View current Review"),
            artifact_choice(fixture, activity),
            step("detail", "", "Artifact Review Detail",
                 "Exact reviewed scan version not recorded in Review metadata.",
                 f"Outcome: {expected}", "Current: yes", prompt=PAUSE),
            step("quit", "q", "5. Detailed Review"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})


def qualify_group_moderation(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> None:
    root = fixture.root
    before = assessment_graph(fixture, activity)
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    revisions = list_work_snapshots(root, work)
    artifact_id = cluster_one_artifact(fixture, activity)
    groups = list_groups(
        activity.class_id, activity.activity_id, workspace_root=root,
    )
    index = next(i for i, item in enumerate(groups, 1) if item.label == "Cluster 1")
    group_id = groups[index - 1].group_id
    prefix = (
        *open_activity_steps(root, activity),
        step("review", "4", "4. Review"),
        step("moderation", "2", "2. Moderation"),
        step("record", "2", "2. Record Moderation"),
        step("evidence", "1", "1. Artifact Instance"),
        step("requirement", "1", "1. Not required by the evidence reference"),
        artifact_choice(fixture, activity),
        step("scope", "3", "3. Group"),
        step("group", str(index), f"{index}. Cluster 1 ({group_id})"),
        step("id", MODERATION_ID, "Record Moderation",
             prompt="Moderation Record ID: "),
        step("status", "1", "1. Accepted"),
        step("use", "1", "1. Support Group Score"),
        step("rationale", RATIONALE, "Moderation Rationale", prompt="Rationale: "),
        step("qualification", "", "Press Enter to leave this blank.",
             prompt="Qualification: "),
        step("privacy", "1", "1. Teacher restricted"),
    )
    anchors = (
        f"Evidence: concord:artifact_instance:{artifact_id}",
        "Subject scope count: 1", "Status: accepted",
        "Permitted use: support_group_score", ACTOR,
    )
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", *anchors, prompt=CONFIRM),
            step("quit", "q", "2. Record Moderation"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *prefix,
            step("confirm", "MODERATE", *anchors, prompt=CONFIRM),
            step("receipt", "", "Moderation Recorded", MODERATION_ID, prompt=PAUSE),
            step("quit", "q", "2. Record Moderation"),
        ),
    )
    graph = assessment_graph(fixture, activity)
    assert len(graph.moderation_records) == 1
    record = graph.moderation_records[0]
    assert record.moderation_record_id == MODERATION_ID
    assert record.moderator.actor_id == ACTOR
    assert record.target_evidence_reference.record_id == artifact_id
    assert record.target_evidence_reference.evidence_kind == "artifact_instance"
    assert record.target_evidence_reference.owning_system == "concord"
    assert len(record.target_subject_references) == 1
    subject = record.target_subject_references[0]
    assert (subject.subject_kind, subject.subject_id, subject.owning_system) == (
        "concord_group", group_id, "concord",
    )
    assert record.status == "accepted"
    assert record.permitted_use == "support_group_score"
    assert record.rationale == RATIONALE
    assert record.qualification is None
    assert record.privacy_policy.classification == "teacher_restricted"
    assert record.supersedes_moderation_record_id is None
    assert graph == replace(before, moderation_records=graph.moderation_records)
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
    applicable = list_applicable_moderation_records(
        activity.class_id, activity.activity_id, record.target_evidence_reference,
        subject_context=(subject,), workspace_root=root,
    )
    assert [item.moderation_record_id for item in applicable] == [MODERATION_ID]
    assert applicable[0].is_current


def qualify_reviews_and_moderation(
    fixture: WitnessWorkspace, source: ActivitySummary, target: ActivitySummary
) -> None:
    root = fixture.root
    target_tree = root / "classes" / target.class_id
    source_tree = root / "classes" / source.class_id
    target_before = snapshot_tree(target_tree)
    qualify_review(fixture, source, detailed=True)
    qualify_group_moderation(fixture, source)
    require_delta(target_before, snapshot_tree(target_tree), {})
    source_before = snapshot_tree(source_tree)
    qualify_review(fixture, target, detailed=False)
    require_delta(source_before, snapshot_tree(source_tree), {})
