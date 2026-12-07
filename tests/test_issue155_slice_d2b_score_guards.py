"""#155 D2b: real canonical scoring guards and controlled menu fault injection."""

from __future__ import annotations

import builtins
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import pytest
from issue140_slice2_fixtures import (
    ACTIVITY_ID,
    SOURCE_CLASS,
    WitnessWorkspace,
    build_workspace,
)
from issue155_harness import PromptStep, require_delta, run_menu, snapshot_tree
from pds_core.classes import load_class_roster
from pds_core.rosters import student_display_name, student_sort_name
from pds_core.routing_models import ModuleWorkRef
from pds_core.standards import StandardsLibrary, write_workspace_standards_library
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    PAUSE,
    SELECT,
    assessment_graph,
    entry,
    open_activity_steps,
    step,
)
from test_issue155_slice_d2a_score_modes import (
    CRITERION,
    RATIONALE,
    SCALE,
    configure_profile,
    seed_assessment,
)

import concord.menu_score_teacher_labels as label_menu
from concord.models import PrivacyPolicy, ScoreTargetReference
from concord.storage import list_work_snapshots, load_current_record_graph
from concord.storage_errors import (
    ConcordStorageGraphIntegrityError,
    ConcordStorageValidationError,
)
from concord.workflows import (
    AddScoreRequest,
    ConcordWorkflowNotFoundError,
    ConcordWorkflowValidationError,
    UpdateActivityRequest,
    WorkflowActor,
    add_score,
    show_activity,
    update_activity,
)


def setup_case(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    *, menu: bool = False,
) -> WitnessWorkspace:
    config = tmp_path / "isolated-profile"
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(config))
    monkeypatch.setenv("NO_COLOR", "1")
    fixture = build_workspace(tmp_path, orientation="mixed")
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(fixture.root))
    write_workspace_standards_library(fixture.root, fixture.standards)
    seed_assessment(fixture, "mixed")
    if menu:
        configure_profile(config)
    return fixture


def request_for(fixture: WitnessWorkspace) -> AddScoreRequest:
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    return AddScoreRequest(
        class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
        score_record_id="d2b-score",
        target_reference=ScoreTargetReference(
            target_kind="core_student", target_id=fixture.source.students[0],
            owning_system="core",
        ),
        criterion_id="d2-criterion", scoring_scale_id="d2-scale",
        disposition="scored", value=3, basis="professional_judgment",
        rationale=RATIONALE,
        privacy_policy=PrivacyPolicy(classification="teacher_restricted"),
        actor=WorkflowActor(actor_id=ACTOR),
        expected_snapshot_revision=list_work_snapshots(fixture.root, work)[-1],
    )


@pytest.mark.parametrize(
    ("fault", "codes"),
    (
        ("missing", ()),
        ("empty", ("standards.profile.missing",)),
        ("inactive", ("standards.standard.inactive", "standards.criterion.inactive")),
        (
            "deprecated",
            ("standards.standard.deprecated", "standards.criterion.deprecated"),
        ),
        (
            "outside_profile",
            (
                "standards.standard.outside_profile",
                "standards.criterion.outside_profile",
            ),
        ),
        (
            "missing_standard",
            ("standards.standard.missing", "standards.criterion.standard_missing"),
        ),
    ),
)
def test_canonical_score_refuses_invalid_standards_without_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    fault: str, codes: tuple[str, ...],
) -> None:
    fixture = setup_case(tmp_path, monkeypatch)
    root = fixture.root
    library = fixture.standards
    (standard,) = library.standards
    (profile,) = library.profiles
    invalid: StandardsLibrary | None
    if fault == "missing":
        invalid = None
    elif fault == "empty":
        invalid = StandardsLibrary(standards=())
    elif fault == "inactive":
        invalid = replace(library, standards=(replace(standard, active=False),))
    elif fault == "deprecated":
        invalid = replace(library, standards=(replace(standard, tags=("deprecated",)),))
    else:
        alternate = replace(
            standard, standard_id="synthetic-alternate-standard",
            code="synthetic-alternate-standard",
        )
        standards = (
            (standard, alternate) if fault == "outside_profile" else (alternate,)
        )
        invalid = replace(
            library, standards=standards,
            profiles=(replace(profile, standards=(alternate.standard_id,)),),
        )
    request = request_for(fixture)
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    before = load_current_record_graph(root, work, standards_library=library)
    snapshot = snapshot_tree(root)
    if invalid is None:
        with pytest.raises(
            ConcordStorageValidationError, match="standards_library is required",
        ):
            add_score(request, workspace_root=root, standards_library=invalid)
    else:
        with pytest.raises(ConcordStorageGraphIntegrityError) as caught:
            add_score(request, workspace_root=root, standards_library=invalid)
        assert {item.code for item in caught.value.issues} == set(codes)
        assert {item.record_id for item in caught.value.issues} <= {
            ACTIVITY_ID, "d2-criterion",
        }
    require_delta(snapshot, snapshot_tree(root), {})
    assert load_current_record_graph(root, work, standards_library=library) == before
    assert not before.graph.score_records


def test_historical_standard_criterion_retains_library_requirement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch)
    root = fixture.root
    library = fixture.standards
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    before = load_current_record_graph(root, work, standards_library=library)
    changed = update_activity(
        UpdateActivityRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            scoring_orientation="local_criteria_only",
            expected_snapshot_revision=before.snapshot_revision,
            actor=WorkflowActor(actor_id=ACTOR),
        ),
        workspace_root=root, standards_library=library,
    )
    after = load_current_record_graph(root, work, standards_library=library)
    assert after.snapshot_revision == changed.commit.snapshot_revision
    assert after.snapshot_revision == before.snapshot_revision + 1
    assert after.graph.activities[0].scoring_orientation == "local_criteria_only"
    assert after.graph.criteria == before.graph.criteria
    assert after.graph.criterion_sets == before.graph.criterion_sets
    assert after.graph.criteria[0].criterion_kind == "standard_backed"
    snapshot = snapshot_tree(root)
    with pytest.raises(
        ConcordStorageValidationError, match="standards_library is required",
    ):
        load_current_record_graph(root, work)
    with pytest.raises(
        ConcordWorkflowValidationError, match="orientation forbids standard-backed",
    ):
        add_score(request_for(fixture), workspace_root=root, standards_library=library)
    require_delta(snapshot, snapshot_tree(root), {})
    assert load_current_record_graph(root, work, standards_library=library) == after


def test_score_refuses_other_class_student_without_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch)
    request = request_for(fixture)
    wrong_target = replace(
        request.target_reference, target_id=fixture.target.students[0],
    )
    snapshot = snapshot_tree(fixture.root)
    with pytest.raises(
        ConcordWorkflowNotFoundError,
        match="Student is not available in the Core roster",
    ):
        add_score(
            replace(request, target_reference=wrong_target),
            workspace_root=fixture.root, standards_library=fixture.standards,
        )
    require_delta(snapshot, snapshot_tree(fixture.root), {})


def score_inputs(fixture: WitnessWorkspace) -> tuple[tuple[PromptStep, ...], str, str]:
    root = fixture.root
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    student = sorted(
        load_class_roster(root, SOURCE_CLASS).students, key=student_sort_name,
    )[0]
    name = student_display_name(student)
    return (
        (
            *open_activity_steps(root, activity),
            step("score-menu", "5", "5. Score"),
            step("record", "1", "1. Record a Score"),
            step("criterion", "1", f"1. {CRITERION} [standard_backed]"),
            step("target-kind", "1", "1. Core Student"),
            step("student", "1", f"1. {name}"),
            step("scale", "1", f"1. {SCALE} - revision 1"),
            step("session", "1", "1. No separate Score Session context"),
            step("disposition", "1", "1. Scored"),
            step("basis", "2", "2. Professional Judgment"),
            step("value", "3", "3. 3 - Meeting"),
            step("rationale", RATIONALE, "Professional Judgment",
                 prompt="Rationale: "),
            step("id", "d2b-menu-score", "Record a Score", prompt="Score Record ID: "),
        ),
        name, student.student_id,
    )


def test_actual_score_menu_refuses_unavailable_roster_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch, menu=True)
    root = fixture.root
    inputs, _, student_id = score_inputs(fixture)
    snapshot = snapshot_tree(root)

    # Fault only the label reader's Core roster lookup. All menu choices,
    # underlying records, target selection and persistence remain real.
    def fail_roster(*_args: object, **_kwargs: object) -> None:
        raise OSError("synthetic private roster read failure")

    monkeypatch.setattr(label_menu, "load_class_roster", fail_roster)
    run_menu(
        entry,
        (
            *inputs,
            PromptStep(
                "refused", PAUSE, "",
                ("Scoring Error", "Core student roster labels could not be verified",
                 "no Score was recorded."),
                (student_id, "synthetic private roster read failure"),
            ),
            step("quit", "q", "1. Record a Score"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    assert not assessment_graph(fixture, activity).score_records


def test_actual_score_confirmation_stale_commit_reloads_without_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch, menu=True)
    root = fixture.root
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    inputs, name, student_id = score_inputs(fixture)
    before = load_current_record_graph(root, work, standards_library=fixture.standards)
    injected: list[dict[str, str]] = []
    other_tree = root / "classes" / fixture.target.class_id
    other_before = snapshot_tree(other_tree)

    def concurrent_entry() -> int:
        scripted = builtins.input

        def intercepted(prompt: str = "") -> str:
            answer = scripted(prompt)
            if prompt == CONFIRM and answer == "SCORE":
                assert not injected
                # Simulate an independently committed change after preview,
                # without replacing the Score writer or its canonical CAS.
                update_activity(
                    UpdateActivityRequest(
                        class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
                        title="Synthetic independently updated Activity",
                        expected_snapshot_revision=before.snapshot_revision,
                        actor=WorkflowActor(actor_id="issue155-concurrent-actor"),
                    ),
                    workspace_root=root, standards_library=fixture.standards,
                )
                injected.append(snapshot_tree(root))
            return answer

        with patch("builtins.input", intercepted):
            return entry()

    run_menu(
        concurrent_entry,
        (
            *inputs,
            PromptStep(
                "confirm", CONFIRM, "SCORE",
                (f"Target: {name}", f"Criterion: {CRITERION}", "Value: 3", ACTOR),
                (student_id,),
            ),
            step("reload", "1", "Activity Write Conflict",
                 "Do not repeat the action until you have reviewed that state.",
                 "1. Reload", prompt=SELECT),
            step("quit", "q", "1. Record a Score",
                 "Synthetic independently updated Activity"),
        ),
    )
    assert len(injected) == 1
    require_delta(injected[0], snapshot_tree(root), {})
    after = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert after.snapshot_revision == before.snapshot_revision + 1
    assert after.graph.activities[0].title == "Synthetic independently updated Activity"
    assert after.graph == replace(before.graph, activities=after.graph.activities)
    assert not after.graph.score_records and not after.graph.score_evidence_links
    require_delta(other_before, snapshot_tree(other_tree), {})
