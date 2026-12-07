"""#155 D1b: separate student and Cluster Scores on one real return."""

from __future__ import annotations

from dataclasses import replace

import pytest
from issue140_slice2_fixtures import STANDARD_ID, WitnessWorkspace
from issue155_collection import cluster_one_artifact
from issue155_harness import PromptStep, require_delta, run_menu, snapshot_tree
from issue155_review import artifact_choice
from pds_core.classes import load_class_roster
from pds_core.rosters import student_display_name, student_sort_name
from pds_core.routing_models import ModuleWorkRef
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CLUSTER,
    CONFIRM,
    INDIVIDUAL,
    PAUSE,
    SCALE_NAME,
    SELECT,
    assessment_graph,
    entry,
    open_activity_steps,
    step,
)

from concord.models import ScoreTargetReference, SubjectReference
from concord.storage import list_work_snapshots
from concord.workflows import ActivitySummary
from concord.workflows.artifact_routine_scoring import inspect_artifact_routine_scoring
from concord.workflows.artifact_routine_scoring_preparation import (
    RoutineScorePreparationRequest,
    prepare_routine_score_preview,
    routine_subject_context_options,
)
from concord.workflows.artifact_routine_scoring_selection import (
    routine_criteria_for_target,
    routine_target_options,
)
from concord.workflows.errors import ConcordWorkflowValidationError

SUBJECT_ID = "issue155-synthetic-named-student-subject"


def named_student(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> tuple[str, str]:
    assert activity.class_id == fixture.target.class_id
    roster = load_class_roster(fixture.root, activity.class_id)
    student = sorted(roster.students, key=student_sort_name)[0]
    assert student.student_id == fixture.target.students[0]
    return student.student_id, student_display_name(student)


def add_named_student_subject(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> None:
    root = fixture.root
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    before = assessment_graph(fixture, activity)
    revisions = list_work_snapshots(root, work)
    artifact_id = cluster_one_artifact(fixture, activity)
    student_id, name = named_student(fixture, activity)
    criterion = next(item for item in before.criteria if item.label == INDIVIDUAL)
    assert not before.artifact_reviews and not before.score_records
    assert not any(
        item.subject_reference.subject_kind == "core_student"
        for item in before.artifact_subjects
    )
    prefix = (
        *open_activity_steps(root, activity),
        step("collect", "3", "3. Collect"),
        step("advanced", "4", "4. Advanced attribution tools"),
        step("subjects", "2", "2. Subjects"),
        step("add", "2", "2. Add Subject"),
        artifact_choice(fixture, activity),
        step("id", SUBJECT_ID, "Add Artifact Subject",
             prompt="Artifact Subject ID: "),
        step("kind", "1", "What Does This Artifact Concern?", "1. Student"),
        step("student", "1", "Choose a Student", f"1. {name}"),
        step("role", "", "Current/default: observed_participant",
             prompt="Subject role: "),
        step("criterion", criterion.criterion_id, "Artifact Subject Criterion Context",
             prompt="Criterion ID: "),
        step("status", "2", "2. Confirmed"),
    )
    anchors = (
        "Subject kind: core_student", "Subject role: observed_participant",
        "Confirmation: confirmed", ACTOR,
    )
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", *anchors, prompt=CONFIRM),
            step("quit", "q", "2. Add Subject"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})
    source_tree = root / "classes" / fixture.source.class_id
    source_before = snapshot_tree(source_tree)
    run_menu(
        entry,
        (
            *prefix,
            step("confirm", "ADD", *anchors, prompt=CONFIRM),
            step("receipt", "", "Artifact Subject Added", prompt=PAUSE),
            step("quit", "q", "2. Add Subject"),
        ),
    )
    after = assessment_graph(fixture, activity)
    assert len(after.artifact_subjects) == len(before.artifact_subjects) + 1
    subject = next(
        item for item in after.artifact_subjects
        if item.artifact_subject_id == SUBJECT_ID
    )
    assert subject.artifact_instance_id == artifact_id
    assert subject.subject_reference == SubjectReference(
        subject_kind="core_student", subject_id=student_id, owning_system="core",
    )
    assert subject.subject_role == "observed_participant"
    assert subject.confirmation_status == "confirmed"
    assert subject.assignment_source == "teacher"
    assert subject.criterion_id == criterion.criterion_id
    assert subject.created_provenance.actor.actor_id == ACTOR
    assert tuple(
        item for item in after.artifact_subjects
        if item.artifact_subject_id != SUBJECT_ID
    ) == before.artifact_subjects
    assert after == replace(before, artifact_subjects=after.artifact_subjects)
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
    require_delta(source_before, snapshot_tree(source_tree), {})


def qualify_distinct_scores(
    fixture: WitnessWorkspace, source: ActivitySummary, target: ActivitySummary
) -> None:
    root = fixture.root
    source_tree = root / "classes" / source.class_id
    source_before = snapshot_tree(source_tree)
    source_context = inspect_artifact_routine_scoring(
        source.class_id, source.activity_id, cluster_one_artifact(fixture, source),
        workspace_root=root,
    )
    assert source_context.eligibility.routine_scoring_eligible
    assert {
        item.target_reference.target_kind
        for item in routine_target_options(source_context).candidates
    } == {"concord_group"}
    work = ModuleWorkRef("concord", target.class_id, target.activity_id)
    artifact_id = cluster_one_artifact(fixture, target)
    student_id, student_name = named_student(fixture, target)
    initial = assessment_graph(fixture, target)
    assert not initial.score_records and not initial.score_evidence_links
    group = next(item for item in initial.groups if item.label == "Cluster 1")
    targets = (
        ScoreTargetReference(
            target_kind="core_student", target_id=student_id, owning_system="core",
        ),
        ScoreTargetReference(
            target_kind="concord_group", target_id=group.group_id,
            owning_system="concord",
        ),
    )
    labels = (f"{student_name} — student", "Cluster 1 — group")
    subject_refs = (
        SubjectReference(
            subject_kind="core_student", subject_id=student_id, owning_system="core",
        ),
        SubjectReference(
            subject_kind="concord_group", subject_id=group.group_id,
            owning_system="concord",
        ),
    )
    cases = zip(
        targets, labels, subject_refs, (INDIVIDUAL, CLUSTER),
        (3, 4), ("Meeting", "Exceeding"), strict=True,
    )
    for target_index, case in enumerate(cases):
        reference, label, subject, criterion_label, value, level = case
        before = assessment_graph(fixture, target)
        revisions = list_work_snapshots(root, work)
        context = inspect_artifact_routine_scoring(
            target.class_id, target.activity_id, artifact_id, workspace_root=root,
        )
        assert context.eligibility.routine_scoring_eligible
        candidates = routine_target_options(context).candidates
        assert {item.target_reference for item in candidates} == set(targets)
        index = next(
            i for i, item in enumerate(candidates, 1)
            if item.target_reference == reference
        )
        (criterion,) = routine_criteria_for_target(context, reference)
        assert criterion.label == criterion_label
        (scale,) = context.current_scoring_scales
        assert scale.name == SCALE_NAME
        assert scale.scoring_scale_id == criterion.default_scoring_scale_id
        other = next(item for item in before.criteria if item.label != criterion_label)
        assert len(before.criteria) == 2
        session_id = before.sessions[0].session_id
        subjects = routine_subject_context_options(
            context, reference, criterion.criterion_id,
        )
        subject_index = subjects.index(subject) + 1
        if target_index == 1:
            assert subjects == (subject,)
        snapshot = snapshot_tree(root)
        for criterion_id, bad_value in (
            (other.criterion_id, value), (criterion.criterion_id, "3"),
            (criterion.criterion_id, 99),
        ):
            with pytest.raises(ConcordWorkflowValidationError):
                prepare_routine_score_preview(
                    context,
                    RoutineScorePreparationRequest(
                        target_reference=reference, criterion_id=criterion_id,
                        scoring_scale_id=scale.scoring_scale_id, value=bad_value,
                    ),
                )
        require_delta(snapshot, snapshot_tree(root), {})
        prefix = (
            *open_activity_steps(root, target),
            step("review", "4", "4. Review"),
            step("score", "3", "3. Score this work"),
            artifact_choice(fixture, target),
            step("start", "1", "1. Score this work", "Review: ready"),
            PromptStep(
                "target", SELECT, str(index), (f"{index}. {label}",),
                (student_id, group.group_id),
            ),
            step(
                "criterion", "1", f"1. {criterion_label} [{criterion.criterion_kind}]",
            ),
            step("scale", "1", f"1. {SCALE_NAME} [default]"),
            step("value", str(value), f"{value}. {value} — {level}:"),
            step("session", "2", "2. 1. Day 1 [Artifact context]"),
            step(
                "subject-mode", "2", "Choose from current confirmed Artifact Subjects",
            ),
            step("subject", str(subject_index), f"{subject_index}. [ ] {label}"),
            step("subject-done", "d", "Selected: 1"),
            step("relevance", "2", "2. Edit relevance description"),
            step("description", f"Synthetic observation supports {criterion_label}.",
                 "Evidence Relevance", prompt="Relevance description: "),
        )
        anchors = (
            f"Target: {label}", f"Criterion: {criterion_label}",
            f"Value: {value} — {level}", f"Subject context: {label}",
            "Review provenance (preview only): explicit current Artifact Review",
            "no exact scanned-file or assembled-PDF version linked", ACTOR,
        )
        if target_index == 1:
            anchors += (
                "GROUP SCORE WARNING:", "It creates no individual student Scores.",
            )
        run_menu(
            entry,
            (
                *prefix,
                step("cancel", "", *anchors, prompt=CONFIRM),
                step("quit", "q", "1. Score this work"),
            ),
        )
        require_delta(snapshot, snapshot_tree(root), {})
        run_menu(
            entry,
            (
                *prefix,
                PromptStep(
                    "confirm", CONFIRM, "SCORE", anchors,
                    (student_id, group.group_id),
                ),
                step("receipt", "", "Native Artifact Evidence Links: 1",
                     "Recording a Score is not a Grade or a Meridian publication.",
                     f"Target: {label}", f"Value: {value} — {level}", prompt=PAUSE),
                step("quit", "q", "C. Score another Criterion"),
            ),
        )
        after = assessment_graph(fixture, target)
        old_ids = {item.score_record_id for item in before.score_records}
        (score,) = tuple(
            item for item in after.score_records if item.score_record_id not in old_ids
        )
        assert len(after.score_records) == len(before.score_records) + 1
        assert tuple(
            item for item in after.score_records if item.score_record_id in old_ids
        ) == before.score_records
        assert score.target_reference == reference
        assert score.activity_id == target.activity_id
        assert score.criterion_id == criterion.criterion_id
        assert score.scoring_scale_id == scale.scoring_scale_id
        assert score.score_kind == ("standard_backed" if target_index == 0 else "local")
        assert score.standard_id == (STANDARD_ID if target_index == 0 else None)
        assert type(score.value) is int and score.value == value
        assert score.session_id == session_id
        assert score.scorer.actor_id == ACTOR
        assert score.disposition == "scored" and score.basis == "linked_evidence"
        assert score.supersedes_score_record_id is None
        (link,) = tuple(
            item for item in after.score_evidence_links
            if item.score_record_id == score.score_record_id
        )
        assert len(after.score_evidence_links) == len(before.score_evidence_links) + 1
        assert tuple(
            item for item in after.score_evidence_links
            if item.score_record_id != score.score_record_id
        ) == before.score_evidence_links
        assert link.evidence_reference == context.evidence_reference
        assert link.evidence_reference.record_id == artifact_id
        assert link.subject_context == (subject,)
        assert link.relevance_description == (
            f"Synthetic observation supports {criterion_label}."
        )
        assert link.evidence_locator is None
        assert link.created_provenance.actor.actor_id == ACTOR
        assert after == replace(
            before, score_records=after.score_records,
            score_evidence_links=after.score_evidence_links,
        )
        assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
        snapshot = snapshot_tree(root)
        run_menu(
            entry,
            (
                *prefix,
                step("duplicate", "", "A current Score already exists",
                     "will not create a parallel Score.", prompt=PAUSE),
                step("quit", "q", "1. Score this work"),
            ),
        )
        require_delta(snapshot, snapshot_tree(root), {})

    final = assessment_graph(fixture, target)
    assert {item.target_reference for item in final.score_records} == set(targets)
    assert len(final.score_records) == len(final.score_evidence_links) == 2
    assert {
        item.evidence_reference.record_id for item in final.score_evidence_links
    } == {artifact_id}
    require_delta(source_before, snapshot_tree(source_tree), {})
