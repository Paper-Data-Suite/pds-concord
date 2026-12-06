"""#155 F1a: fresh OS-process EOF, resumption and exact saved Score reading."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from issue140_slice2_fixtures import (
    ACTIVITY_ID,
    SOURCE_CLASS,
    TARGET_CLASS,
    build_workspace,
)
from issue155_harness import require_delta, snapshot_tree
from pds_core.routing_models import ModuleWorkRef
from pds_core.standards import write_workspace_standards_library
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    TARGET_TITLE,
    continue_steps,
    open_activity_steps,
    plan_steps,
)
from test_issue155_slice_d2a_score_modes import configure_profile
from test_issue155_slice_d2b_score_guards import score_inputs, setup_case

from concord.model_validation import ConcordRecordGraph
from concord.storage import list_work_snapshots, load_current_record_graph
from concord.teacher_attribution import ConcordTeacherAttributionStore
from concord.workflows import list_activities, show_activity
from concord.workflows.context import list_available_classes

ROOT = Path(__file__).resolve().parents[1]


def process_menu(answers: tuple[str, ...]) -> str:
    """Real redirected stdin, fresh process; not an interactive TTY."""
    environment = dict(os.environ)
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"):
        environment.pop(name, None)
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-m", "concord"],
        cwd=ROOT,
        env=environment,
        input="\n".join(answers) + "\n",
        encoding="utf-8",
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "Traceback (most recent call last)" not in result.stderr
    return result.stdout


def test_real_process_eof_before_score_authorization_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch, menu=True)
    root = fixture.root
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    saved = ConcordTeacherAttributionStore().load()
    assert saved is not None and saved.profile.actor_id == ACTOR
    inputs, name, student_id = score_inputs(fixture)
    choices = tuple(item.answer for item in inputs)
    before = snapshot_tree(root)
    native = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert not native.graph.score_records

    # Stop supplying stdin at the final authorization prompt. The real CLI
    # must unwind on EOF, not infer confirmation from the previous selection.
    output = process_menu(choices)
    assert output.rstrip().endswith("Confirmation:")
    assert f"Target: {name}" in output and "Value: 3" in output
    assert "The exact Score was saved." not in output
    require_delta(before, snapshot_tree(root), {})
    assert ConcordTeacherAttributionStore().load() == saved

    # Fresh process starts at root, no remembered pending write. Explicitly
    # reselect all inputs and authorize one exact Score.
    output = process_menu((*choices, "SCORE", "", "q"))
    assert "The exact Score was saved." in output
    after = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert after.snapshot_revision == native.snapshot_revision + 1
    (score,) = after.graph.score_records
    assert score.score_record_id == "d2b-menu-score"
    assert score.target_reference.target_id == student_id
    assert score.scorer.actor_id == ACTOR
    assert type(score.value) is int and score.value == 3
    assert not after.graph.score_evidence_links
    assert ConcordTeacherAttributionStore().load() == saved
    prefix = "classes/" + fixture.target.class_id + "/"
    require_delta(
        {k: v for k, v in before.items() if k.startswith(prefix)},
        {k: v for k, v in snapshot_tree(root).items() if k.startswith(prefix)},
        {},
    )

    # Third process: ordinary Help, Back and Main navigation around the
    # persisted Score, with no retry or hidden write.
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    reopen = tuple(item.answer for item in open_activity_steps(root, activity))
    snapshot = snapshot_tree(root)
    output = process_menu(
        (*reopen, "5", "h", "", "2", "1", "", "b", "m", "q"),
    )
    for anchor in (
        "Score Help", "A Group Score never creates individual student Scores.",
        "Score Detail", "Score state: current", f"Target: {name}",
        "Value: 3", "Basis: professional_judgment",
    ):
        assert anchor in output
    require_delta(snapshot, snapshot_tree(root), {})
    assert ConcordTeacherAttributionStore().load() == saved


def test_real_process_preparation_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reuse, interrupt authorization, and reopen the saved draft across processes."""
    config = tmp_path / "isolated-profile"
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(config))
    monkeypatch.setenv("NO_COLOR", "1")
    fixture = build_workspace(tmp_path)
    root = fixture.root
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    write_workspace_standards_library(root, fixture.standards)
    configure_profile(config)
    store = ConcordTeacherAttributionStore()
    saved = store.load()
    assert saved is not None and saved.profile.actor_id == ACTOR

    # The existing synthetic source is an explicitly seeded prerequisite.
    activities = list_activities(workspace_root=root)
    (source,) = activities
    assert (source.class_id, source.activity_id) == (SOURCE_CLASS, ACTIVITY_ID)
    source_work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    source_graph = load_current_record_graph(
        root, source_work, standards_library=fixture.standards,
    ).graph
    classes = [item.class_id for item in list_available_classes(root)]
    target_choice = str(classes.index(TARGET_CLASS) + 1)
    copy = ("1", "1", "2", "1", target_choice, TARGET_TITLE, "")
    source_before = snapshot_tree(root / "classes" / SOURCE_CLASS)
    before = snapshot_tree(root)

    output = process_menu(copy)
    for anchor in (
        f"Target class: {TARGET_CLASS}", f"New Activity: {TARGET_TITLE}",
        "WILL NOT CARRY:", ACTOR,
    ):
        assert anchor in output
    assert output.rstrip().endswith("Confirmation:")
    require_delta(before, snapshot_tree(root), {})
    assert list_activities(workspace_root=root) == activities

    # Explicitly authorize the copy in another process, then quit.
    output = process_menu((*copy, "CREATE", "2", "b", "q"))
    assert "Your confirmed work is saved." in output
    assert "were not copied." in output
    activities = list_activities(workspace_root=root)
    assert len(activities) == 2
    target = next(item for item in activities if item.title == TARGET_TITLE)
    assert target.class_id == TARGET_CLASS
    assert target.activity_id != ACTIVITY_ID
    work = ModuleWorkRef("concord", TARGET_CLASS, target.activity_id)

    def reload() -> ConcordRecordGraph:
        return load_current_record_graph(
            root, work, standards_library=fixture.standards,
        ).graph

    initial = reload()
    assert len(initial.activities) == len(initial.sessions) == 1
    assert initial.sessions[0].session_id != source_graph.sessions[0].session_id
    assert initial.activities[0].created_provenance.actor.actor_id == ACTOR
    assert (
        initial.activities[0].focus_standard_ids
        == source_graph.activities[0].focus_standard_ids
    )
    assert (
        initial.activities[0].standards_profile_id
        == source_graph.activities[0].standards_profile_id
    )
    assert initial == ConcordRecordGraph(
        activities=initial.activities, sessions=initial.sessions,
    )
    assert list_work_snapshots(root, work) == (1,)
    require_delta(source_before, snapshot_tree(root / "classes" / SOURCE_CLASS), {})

    # Reopen the committed target; EOF before draft authorization must not
    # duplicate the Activity, create a plan, or change any workspace bytes.
    prepare = tuple(item.answer for item in continue_steps(root, target)) + ("1",)
    before = snapshot_tree(root)
    output = process_menu(prepare)
    for anchor in (
        f"Target class: {TARGET_CLASS}", "Verified Core roster: 30 students",
        "Create six EMPTY planned Clusters", ACTOR,
    ):
        assert anchor in output
    assert output.rstrip().endswith("Confirmation:")
    require_delta(before, snapshot_tree(root), {})
    assert reload() == initial

    # Authorize exactly one draft in another process. Interrupt at the
    # post-commit receipt rather than relying on controller memory.
    output = process_menu((*prepare, "CREATE"))
    assert "Target Cluster Draft Saved" in output
    assert "Unresolved target students: 30" in output
    assert output.rstrip().endswith("Press Enter to continue...")
    draft = reload()
    (plan,) = draft.group_plans
    assert plan.status == "draft"
    assert len(plan.proposed_groups) == 6
    assert not any(group.student_ids for group in plan.proposed_groups)
    assert set(plan.unresolved_student_ids) == set(fixture.target.students)
    assert draft == ConcordRecordGraph(
        activities=initial.activities, sessions=initial.sessions,
        group_plans=draft.group_plans,
    )
    assert list_work_snapshots(root, work) == (1, 2)

    # Independent process reopens the exact existing plan, then quits.
    # No new Activity, plan, membership, Score or publication is inferred.
    before = snapshot_tree(root)
    reopen = tuple(
        item.answer for item in plan_steps(root, target, plan.group_plan_id)
    )
    output = process_menu((*reopen, "q"))
    assert "Existing GroupPlans: 1" in output
    assert plan.group_plan_id in output
    assert "2. Edit planned groups" in output
    require_delta(before, snapshot_tree(root), {})
    assert reload() == draft
    # Draft creation is the single authorized revision advance. Preserve
    # every other summary field, population, and ordering exactly.
    expected_activities = tuple(
        replace(item, snapshot_revision=2) if item == target else item
        for item in activities
    )
    assert list_activities(workspace_root=root) == expected_activities
    assert list_work_snapshots(root, work) == (1, 2)
    require_delta(source_before, snapshot_tree(root / "classes" / SOURCE_CLASS), {})
    assert store.load() == saved
