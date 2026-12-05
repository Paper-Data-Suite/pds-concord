"""#155 D2a: real advanced Score menus with service-seeded assessment setup."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from issue140_slice2_fixtures import (
    ACTIVITY_ID,
    PROFILE_ID,
    SOURCE_CLASS,
    STANDARD_ID,
    WitnessWorkspace,
    build_workspace,
)
from issue155_harness import require_delta, run_menu, snapshot_tree
from pds_core.classes import load_class_roster
from pds_core.rosters import student_display_name, student_sort_name
from pds_core.routing_models import ModuleWorkRef
from pds_core.standards import write_workspace_standards_library
from pds_core.workspace import get_workspace_config_path
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    NAME,
    PAUSE,
    assessment_graph,
    entry,
    open_activity_steps,
    root_step,
    step,
)

from concord.models import ScoringScaleLevel
from concord.storage import list_work_snapshots
from concord.teacher_attribution import ConcordTeacherAttributionStore
from concord.workflows import (
    CreateCriterionSetRequest,
    CreateScoringScaleRequest,
    CriterionSpec,
    SelectActivityCriterionSetsRequest,
    WorkflowActor,
    create_criterion_set,
    create_scoring_scale,
    select_activity_criterion_sets,
    show_activity,
)

SCALE = "Synthetic disposition scale"
CRITERION = "Synthetic individual criterion"
RATIONALE = "Synthetic teacher observation; no inferred numeric judgment."
NOTE = "Synthetic status context."


def seed_assessment(fixture: WitnessWorkspace, orientation: str) -> None:
    root = fixture.root
    library = fixture.standards
    standard = orientation in {"mixed", "standards_based"}
    kind = "standard_backed" if standard else "local"
    actor = WorkflowActor(actor_id=ACTOR)
    scale = create_scoring_scale(
        CreateScoringScaleRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            scoring_scale_id="d2-scale", lineage_id="d2-scale-lineage",
            name=SCALE, revision=1, scale_type="ordinal", status="active",
            levels=tuple(
                ScoringScaleLevel(
                    value=i, label=label, meaning=f"Synthetic level {i}", position=i,
                )
                for i, label in enumerate(
                    ("Developing", "Approaching", "Meeting", "Exceeding"), 1
                )
            ),
            actor=actor, expected_snapshot_revision=1,
        ),
        workspace_root=root, standards_library=library,
    )
    created = create_criterion_set(
        CreateCriterionSetRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            criterion_set_id="d2-set", lineage_id="d2-set-lineage",
            name="Synthetic disposition rubric", purpose="Synthetic mode witness.",
            revision=1, scope="activity_specific", criterion_set_kind=kind,
            standards_profile_id=PROFILE_ID if standard else None,
            criteria=(CriterionSpec(
                criterion_id="d2-criterion", key="individual", label=CRITERION,
                definition="Synthetic teacher judgment.", criterion_kind=kind,
                standard_id=STANDARD_ID if standard else None,
                supported_target_kinds=("core_student",),
                default_scoring_scale_id="d2-scale",
            ),),
            status="active", actor=actor,
            expected_snapshot_revision=scale.commit.snapshot_revision,
        ),
        workspace_root=root, standards_library=library,
    )
    select_activity_criterion_sets(
        SelectActivityCriterionSetsRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            criterion_set_ids=("d2-set",), actor=actor,
            expected_snapshot_revision=created.commit.snapshot_revision,
        ),
        workspace_root=root, standards_library=library,
    )


def configure_profile(config: Path) -> None:
    assert get_workspace_config_path().is_relative_to(config)
    store = ConcordTeacherAttributionStore()
    assert store.profile_path.is_relative_to(config)
    assert store.load() is None
    run_menu(
        entry,
        (
            root_step("settings", "8"),
            step("first-setup", "2", "2. First-time setup"),
            step("name", NAME, "My Concord Attribution",
                 prompt="Teacher name for recorded attribution: "),
            step("known-id", "2", "2. Use a known existing actor ID"),
            step("actor-id", ACTOR, "Existing Attribution ID",
                 prompt="Exact actor ID: "),
            step("save", "SAVE PROFILE", f"Stable actor ID: {ACTOR}", prompt=CONFIRM),
            step("saved", "", f"Recorded by: {NAME}", prompt=PAUSE),
            step("settings-back", "b", "1. Show saved attribution and scope"),
            root_step("quit", "q"),
        ),
    )
    saved = store.load()
    assert saved is not None and saved.profile.actor_id == ACTOR


@pytest.mark.parametrize(
    ("orientation", "cases"),
    (
        ("mixed", ((2, "insufficient_evidence"), (3, "absent"))),
        ("standards_based", ((1, "scored"), (4, "excused"), (5, "not_observed"))),
        (
            "local_criteria_only",
            ((1, "scored"), (6, "not_applicable"), (7, "deferred")),
        ),
        ("evidence_only", ()),
    ),
)
def test_advanced_score_modes_and_non_score_dispositions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    orientation: str, cases: tuple[tuple[int, str], ...],
) -> None:
    config = tmp_path / "isolated-profile"
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(config))
    monkeypatch.setenv("NO_COLOR", "1")
    fixture = build_workspace(tmp_path, orientation=orientation)
    root = fixture.root
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    write_workspace_standards_library(root, fixture.standards)
    configure_profile(config)
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    prefix = (
        *open_activity_steps(root, activity),
        step("score-menu", "5", "5. Score"),
        step("record", "1", "1. Record a Score"),
    )
    if orientation == "evidence_only":
        before = snapshot_tree(root)
        run_menu(
            entry,
            (
                *prefix,
                step("refused", "", "Evidence-only Activities cannot record Scores.",
                     prompt=PAUSE),
                step("quit", "q", "1. Record a Score"),
            ),
        )
        require_delta(before, snapshot_tree(root), {})
        assert not assessment_graph(fixture, activity).score_records
        return

    seed_assessment(fixture, orientation)
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    kind = "local" if orientation == "local_criteria_only" else "standard_backed"
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    students = sorted(
        load_class_roster(root, SOURCE_CLASS).students, key=student_sort_name,
    )
    other_tree = root / "classes" / fixture.target.class_id
    other_before = snapshot_tree(other_tree)
    for index, (number, disposition) in enumerate(cases, 1):
        student = students[index - 1]
        name = student_display_name(student)
        score_id = f"d2-{disposition}"
        before = assessment_graph(fixture, activity)
        revisions = list_work_snapshots(root, work)
        value = 3 if disposition == "scored" else None
        inputs = (
            *prefix,
            step("criterion", "1", f"1. {CRITERION} [{kind}]"),
            step("target-kind", "1", "1. Core Student"),
            step("student", str(index), f"{index}. {name}"),
            step("scale", "1", f"1. {SCALE} - revision 1"),
            step("session", "1", "1. No separate Score Session context"),
            step("disposition", str(number),
                 f"{number}. {disposition.replace('_', ' ').title()}"),
            step("basis", "2", "2. Professional Judgment"),
        )
        if value is not None:
            inputs += (step("value", "3", "3. 3 - Meeting"),)
        inputs += (
            step("rationale", RATIONALE, "Professional Judgment",
                 prompt="Rationale: "),
        )
        if value is None:
            inputs += (
                step("status-note", NOTE, "Non-score Disposition",
                     prompt="Status reason note: "),
            )
        inputs += (
            step("id", score_id, "Record a Score", prompt="Score Record ID: "),
        )
        anchors = (
            f"Target: {name}", f"Criterion: {CRITERION}", f"Scale: {SCALE}",
            f"Disposition: {disposition}", f"Value: {value if value else '-'}",
            "Basis: professional_judgment", "Evidence Links: 0", ACTOR,
        )
        snapshot = snapshot_tree(root)
        run_menu(
            entry,
            (
                *inputs,
                step("cancel", "", *anchors, prompt=CONFIRM),
                step("quit", "q", "1. Record a Score"),
            ),
        )
        require_delta(snapshot, snapshot_tree(root), {})
        run_menu(
            entry,
            (
                *inputs,
                step("confirm", "SCORE", *anchors, prompt=CONFIRM),
                step("receipt", "", "The exact Score was saved.",
                     "Evidence Links: 0", prompt=PAUSE),
                step("quit", "q", "1. Record a Score"),
            ),
        )
        after = assessment_graph(fixture, activity)
        assert len(after.score_records) == len(before.score_records) + 1
        record = next(
            item for item in after.score_records if item.score_record_id == score_id
        )
        assert tuple(
            item for item in after.score_records if item.score_record_id != score_id
        ) == before.score_records
        assert record.target_reference.target_kind == "core_student"
        assert record.target_reference.target_id == student.student_id
        assert record.target_reference.owning_system == "core"
        assert record.criterion_id == "d2-criterion"
        assert record.scoring_scale_id == "d2-scale"
        assert record.score_kind == kind
        assert record.standard_id == (
            STANDARD_ID if kind == "standard_backed" else None
        )
        assert record.value == value and type(record.value) is type(value)
        assert record.disposition == disposition
        assert record.basis == "professional_judgment"
        assert record.scorer.actor_id == ACTOR
        assert record.rationale == RATIONALE
        assert record.session_id is None
        if value is None:
            assert record.status_reason is not None
            assert record.status_reason.reason_code == disposition
            assert record.status_reason.recorded_by.actor_id == ACTOR
            assert record.status_reason.note == NOTE
            assert not record.moderation_complete
        else:
            assert record.status_reason is None and record.moderation_complete
        assert not after.score_evidence_links
        assert after == replace(before, score_records=after.score_records)
        assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
    require_delta(other_before, snapshot_tree(other_tree), {})
