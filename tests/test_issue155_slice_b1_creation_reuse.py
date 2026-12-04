"""#155 B1/B2 initial creation, cross-class copy and target draft witness.

Only actual menu entry and input substitution. No domain service is mocked.
The existing #140 seeded Activity remains a separate, untouched control.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from issue140_slice2_fixtures import (
    ACTIVITY_ID,
    PROFILE_ID,
    SOURCE_CLASS,
    STANDARD_ID,
    TARGET_CLASS,
    build_workspace,
)
from issue155_harness import (
    PromptStep,
    require_delta,
    require_identity,
    run_menu,
    snapshot_tree,
)
from pds_core.routing_models import ModuleWorkRef
from pds_core.standards import write_workspace_standards_library
from pds_core.workspace import get_workspace_config_path

from concord.cli import main
from concord.model_validation import ConcordRecordGraph
from concord.storage import list_work_snapshots, load_current_record_graph
from concord.teacher_attribution import ConcordTeacherAttributionStore
from concord.workflows import list_activities, show_activity
from concord.workflows.context import (
    list_available_classes,
    resolve_read_workspace_root,
)

ACTOR = "issue155-synthetic-teacher"
NAME = "Synthetic Qualification Teacher"
SOURCE_TITLE = "Synthetic Qualification Source"
TARGET_TITLE = "Synthetic Qualification Target"
SELECT = "Select an option: "
CONFIRM = "Confirmation: "
PAUSE = "Press Enter to continue..."


def step(
    name: str, answer: str, *anchors: str, prompt: str = SELECT
) -> PromptStep:
    return PromptStep(name, prompt, answer, anchors)


def entry() -> int:
    return main(())


def root_step(name: str, answer: str) -> PromptStep:
    return step(name, answer, "Concord", "1. Activity Management")


def creation_prefix(class_choice: str) -> tuple[PromptStep, ...]:
    return (
        root_step("root", "1"),
        step("manage", "1", "1. Create Classroom Activity"),
        step("fresh", "1", "1. Start fresh"),
        step("source-class", class_choice, f"{class_choice}. {SOURCE_CLASS}"),
        step(
            "title", SOURCE_TITLE, "Create Classroom Activity",
            prompt="Activity title: ",
        ),
        step("type", "1", "1. Discussion / seminar"),
        step("orientation", "3", "3. Use standards and local criteria"),
        step("profile", "1", "1. Synthetic English 12 Standards Profile"),
        step("focus", "1", f"1. {STANDARD_ID} -"),
        step(
            "description", "", "Press Enter to leave this blank.",
            prompt="Short description: ",
        ),
        step("session", "", "Current/default: Day 1", prompt="First session: "),
    )


def test_real_create_cancel_copy_resume_and_target_cluster_draft(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Isolate all profile locations before opening or writing teacher settings.
    config = tmp_path / "isolated-profile"
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(config))
    monkeypatch.setenv("NO_COLOR", "1")
    fixture = build_workspace(tmp_path)
    root = fixture.root
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    write_workspace_standards_library(root, fixture.standards)
    assert resolve_read_workspace_root() == root
    assert get_workspace_config_path().is_relative_to(config)
    store = ConcordTeacherAttributionStore()
    assert store.profile_path.is_relative_to(config)
    assert store.load() is None
    class_tree = root / "classes"
    before_profile = snapshot_tree(class_tree)

    # Real Teacher Settings, with a deliberate stable synthetic Actor ID.
    run_menu(
        entry,
        (
            root_step("settings", "8"),
            step("first-setup", "2", "2. First-time setup"),
            step(
                "name", NAME, "My Concord Attribution",
                prompt="Teacher name for recorded attribution: ",
            ),
            step("known-id", "2", "2. Use a known existing actor ID"),
            step(
                "actor-id", ACTOR, "Existing Attribution ID",
                prompt="Exact actor ID: ",
            ),
            step("save", "SAVE PROFILE", f"Stable actor ID: {ACTOR}", prompt=CONFIRM),
            step("saved", "", f"Recorded by: {NAME}", prompt=PAUSE),
            step("settings-back", "b", "1. Show saved attribution and scope"),
            root_step("quit", "q"),
        ),
    )
    saved = store.load()
    assert saved is not None
    assert saved.profile.actor_id == ACTOR
    assert saved.profile.display_name == NAME
    require_delta(before_profile, snapshot_tree(class_tree), {})

    class_ids = [item.class_id for item in list_available_classes(root)]
    source_choice = str(class_ids.index(SOURCE_CLASS) + 1)
    target_choice = str(class_ids.index(TARGET_CLASS) + 1)
    confirm_anchors = (f"Class: {SOURCE_CLASS}", f"Activity: {SOURCE_TITLE}", ACTOR)
    before_cancel = snapshot_tree(class_tree)
    run_menu(
        entry,
        (
            *creation_prefix(source_choice),
            step("cancel", "", *confirm_anchors, prompt=CONFIRM),
            step("management-back", "b", "1. Create Classroom Activity"),
            root_step("quit", "q"),
        ),
    )
    require_delta(before_cancel, snapshot_tree(class_tree), {})

    # Create the source via ordinary menus, not the historical seeded fixture.
    target_before = snapshot_tree(class_tree / TARGET_CLASS)
    run_menu(
        entry,
        (
            *creation_prefix(source_choice),
            step("create", "CREATE", *confirm_anchors, prompt=CONFIRM),
            step("saved", "2", "Your confirmed work is saved.", SOURCE_TITLE),
            step("management-back", "b", "1. Create Classroom Activity"),
            root_step("quit", "q"),
        ),
    )
    activities = list_activities(workspace_root=root)
    assert len(activities) == 2
    source = next(item for item in activities if item.title == SOURCE_TITLE)
    require_identity((SOURCE_CLASS,), (source.class_id,))
    assert source.activity_id != ACTIVITY_ID
    source_work = ModuleWorkRef("concord", SOURCE_CLASS, source.activity_id)
    source_graph = load_current_record_graph(
        root, source_work, standards_library=fixture.standards
    ).graph
    assert source.scoring_orientation == "mixed"
    assert source_graph.activities[0].focus_standard_ids == (STANDARD_ID,)
    assert source_graph.activities[0].standards_profile_id == PROFILE_ID
    assert source_graph.activities[0].created_provenance.actor.actor_id == ACTOR
    assert len(source_graph.sessions) == 1
    assert list_work_snapshots(root, source_work) == (1,)
    require_delta(target_before, snapshot_tree(class_tree / TARGET_CLASS), {})

    # Exact selection is derived from authoritative list order, not a guessed ID.
    source_choice_in_list = str(activities.index(source) + 1)
    source_before_copy = snapshot_tree(class_tree / SOURCE_CLASS)
    run_menu(
        entry,
        (
            root_step("root", "1"),
            step("manage", "1", "1. Create Classroom Activity"),
            step("reuse", "2", "2. Use this lesson with another class"),
            step(
                "source", source_choice_in_list,
                f"{source_choice_in_list}. {SOURCE_TITLE} — {SOURCE_CLASS}",
            ),
            step("target", target_choice, f"{target_choice}. {TARGET_CLASS}"),
            step(
                "new-title", TARGET_TITLE, "Create Classroom Activity",
                prompt="New Activity title: ",
            ),
            step("session", "", "Current/default: Day 1", prompt="First session: "),
            step(
                "copy", "CREATE", f"Target class: {TARGET_CLASS}",
                f"New Activity: {TARGET_TITLE}", "WILL NOT CARRY:", ACTOR,
                prompt=CONFIRM,
            ),
            step(
                "target-saved", "2", "Your confirmed work is saved.",
                "were not copied.", TARGET_TITLE,
            ),
            step("management-back", "b", "1. Create Classroom Activity"),
            root_step("quit", "q"),
        ),
    )
    after = list_activities(workspace_root=root)
    assert len(after) == 3
    target = next(item for item in after if item.title == TARGET_TITLE)
    require_identity((TARGET_CLASS,), (target.class_id,))
    assert target.activity_id not in {source.activity_id, ACTIVITY_ID}
    target_work = ModuleWorkRef("concord", TARGET_CLASS, target.activity_id)
    loaded = load_current_record_graph(
        root, target_work, standards_library=fixture.standards
    )
    graph = loaded.graph
    assert len(graph.activities) == len(graph.sessions) == 1
    assert graph.activities[0].created_provenance.actor.actor_id == ACTOR
    assert graph.activities[0].focus_standard_ids == (STANDARD_ID,)
    assert graph.activities[0].standards_profile_id == PROFILE_ID
    assert graph.sessions[0].session_id != source_graph.sessions[0].session_id
    # Dataclass equality checks every native collection, not a selected subset.
    assert graph == ConcordRecordGraph(
        activities=graph.activities, sessions=graph.sessions
    )
    assert list_work_snapshots(root, target_work) == (1,)
    require_delta(source_before_copy, snapshot_tree(class_tree / SOURCE_CLASS), {})

    # Fresh menu session reopens the existing target instead of copying again.
    # This is not an independent OS-process restart; that remains a later lane.
    target_choice_in_list = str(after.index(target) + 1)
    run_menu(
        entry,
        (
            root_step("root", "1"),
            step("continue", "2", "2. Continue setup for an Activity"),
            step(
                "target", target_choice_in_list,
                f"{target_choice_in_list}. {TARGET_TITLE} — {TARGET_CLASS}",
            ),
            step("setup", "c", "Continue Classroom Setup", f"Class: {TARGET_CLASS}"),
            step("cluster", "1", "Verified Core roster: 30 students"),
            step(
                "create-draft", "CREATE", f"Target class: {TARGET_CLASS}",
                "Create six EMPTY planned Clusters", ACTOR, prompt=CONFIRM,
            ),
            step(
                "draft-saved", "", "Unresolved target students: 30", prompt=PAUSE,
            ),
            step("cluster-back", "b", "Existing GroupPlans: 1"),
            step("setup-back", "b", "Continue Classroom Setup"),
            step("management-back", "b", "1. Create Classroom Activity"),
            root_step("quit", "q"),
        ),
    )
    assert len(list_activities(workspace_root=root)) == 3
    final = load_current_record_graph(
        root, target_work, standards_library=fixture.standards
    ).graph
    assert len(final.group_plans) == 1
    plan = final.group_plans[0]
    assert plan.status == "draft"
    assert len(plan.proposed_groups) == 6
    assert not any(group.student_ids for group in plan.proposed_groups)
    assert final == ConcordRecordGraph(
        activities=graph.activities, sessions=graph.sessions,
        group_plans=final.group_plans,
    )
    assert list_work_snapshots(root, target_work) == (1, 2)
    assert show_activity(
        TARGET_CLASS, target.activity_id, workspace_root=root
    ).summary.group_count == 0
    require_delta(source_before_copy, snapshot_tree(class_tree / SOURCE_CLASS), {})
    assert store.load() == saved
