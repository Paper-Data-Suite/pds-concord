"""#155 B1/B2 initial creation, cross-class copy and target draft witness.

Only actual menu entry and input substitution. No domain service is mocked.
The existing #140 seeded Activity remains a separate, untouched control.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from issue140_slice2_fixtures import (
    ACTIVITY_ID,
    PROFILE_ID,
    SOURCE_CLASS,
    STANDARD_ID,
    TARGET_CLASS,
    SyntheticClass,
    WitnessWorkspace,
    build_workspace,
)
from issue155_harness import (
    PromptStep,
    require_delta,
    require_identity,
    run_menu,
    snapshot_tree,
)
from pds_core.classes import load_class_roster
from pds_core.rosters import student_sort_name
from pds_core.route_registrations import load_route_registration
from pds_core.routes import safe_module_work_descendant
from pds_core.routing_models import ModuleWorkRef, RouteLocator
from pds_core.scan_failure_metadata import load_routing_failure_metadata
from pds_core.standards import write_workspace_standards_library
from pds_core.workspace import get_workspace_config_path
from PIL import Image, ImageDraw

from concord.cli import main
from concord.model_validation import ConcordRecordGraph
from concord.routing.review import list_routing_failures
from concord.storage import list_work_snapshots, load_current_record_graph
from concord.teacher_attribution import ConcordTeacherAttributionStore
from concord.workflows import (
    ActivitySummary,
    list_activities,
    list_packets,
    read_activity_criterion_set_selection,
    show_activity,
)
from concord.workflows.context import (
    list_available_classes,
    resolve_read_workspace_root,
)
from concord.workflows.template import get_template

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


    # Both plans must be populated and separately applied by real menu actions.
    # Source creation occurs after proving the blank-copy boundary above.
    run_menu(
        entry,
        (
            *continue_steps(root, source),
            step("cluster", "1", "Verified Core roster: 29 students"),
            step(
                "create-draft", "CREATE", f"Target class: {SOURCE_CLASS}",
                "Create six EMPTY planned Clusters", ACTOR, prompt=CONFIRM,
            ),
            step(
                "draft-saved", "", "Unresolved target students: 29", prompt=PAUSE,
            ),
            step("quit", "q", "Existing GroupPlans: 1"),
        ),
    )
    target_before_source = snapshot_tree(class_tree / TARGET_CLASS)
    applied_source = place_and_apply(fixture, source, fixture.source)
    require_delta(target_before_source, snapshot_tree(class_tree / TARGET_CLASS), {})
    source_before_target = snapshot_tree(class_tree / SOURCE_CLASS)
    applied_target = place_and_apply(fixture, target, fixture.target)
    require_delta(source_before_target, snapshot_tree(class_tree / SOURCE_CLASS), {})
    assert {g.group_id for g in applied_source.groups}.isdisjoint(
        {g.group_id for g in applied_target.groups}
    )
    assert store.load() == saved

    # Extend the same prepared classes through real assessment creation/reuse.
    target_before_assessment = snapshot_tree(class_tree / TARGET_CLASS)
    create_source_assessment(fixture, source)
    require_delta(
        target_before_assessment, snapshot_tree(class_tree / TARGET_CLASS), {}
    )
    source_before_import = snapshot_tree(class_tree / SOURCE_CLASS)
    import_target_assessment(fixture, source, target)
    require_delta(source_before_import, snapshot_tree(class_tree / SOURCE_CLASS), {})
    assert store.load() == saved

    before_library = snapshot_tree(class_tree)
    install_packet(fixture, source)
    require_delta(before_library, snapshot_tree(class_tree), {})
    target_before_packets = snapshot_tree(class_tree / TARGET_CLASS)
    source_packets = generate_and_verify_packets(fixture, source)
    require_delta(
        target_before_packets, snapshot_tree(class_tree / TARGET_CLASS), {}
    )
    source_before_packets = snapshot_tree(class_tree / SOURCE_CLASS)
    target_packets = generate_and_verify_packets(fixture, target)
    require_delta(source_before_packets, snapshot_tree(class_tree / SOURCE_CLASS), {})
    for left, right in zip(source_packets, target_packets, strict=True):
        assert left.isdisjoint(right)
    assert store.load() == saved

    # Actual marked page images, never reconstructed QR payloads or fake scans.
    from issue155_collection import qualify_assembly_and_attribution

    returns = tmp_path / "digital-returns"
    qualify_return_intake(fixture, source, target, returns)
    qualify_assembly_and_attribution(fixture, source, target, returns)

    from issue155_review import qualify_reviews_and_moderation
    from issue155_scoring import (
        add_named_student_subject,
        qualify_distinct_scores,
    )

    add_named_student_subject(fixture, target)
    qualify_reviews_and_moderation(fixture, source, target)
    qualify_distinct_scores(fixture, source, target)

    from issue155_publication import qualify_initial_publication

    qualify_initial_publication(fixture, source, target)

    from issue155_publication_lifecycle import qualify_publication_lifecycle

    qualify_publication_lifecycle(fixture, source, target)
    assert store.load() == saved


def continue_steps(root: Path, activity: ActivitySummary) -> tuple[PromptStep, ...]:
    activities = list_activities(workspace_root=root)
    selected = next(
        i for i, item in enumerate(activities, 1)
        if (item.class_id, item.activity_id)
        == (activity.class_id, activity.activity_id)
    )
    return (
        root_step("root", "1"),
        step("continue", "2", "2. Continue setup for an Activity"),
        step(
            "select-activity", str(selected),
            f"{selected}. {activity.title} — {activity.class_id}",
        ),
        step("setup", "c", "Continue Classroom Setup", f"Class: {activity.class_id}"),
    )


def plan_steps(
    root: Path, activity: ActivitySummary, plan_id: str
) -> tuple[PromptStep, ...]:
    return (
        *continue_steps(root, activity),
        step("cluster-tools", "1", "Review existing target grouping"),
        step("open-plan", "6", "6. Open a GroupPlan"),
        step("select-plan", "1", f"1. {plan_id}"),
    )


def place_and_apply(
    fixture: WitnessWorkspace, activity: ActivitySummary, section: SyntheticClass
) -> ConcordRecordGraph:
    root = fixture.root
    work = ModuleWorkRef("concord", section.class_id, activity.activity_id)

    def reload() -> ConcordRecordGraph:
        return load_current_record_graph(
            root, work, standards_library=fixture.standards
        ).graph

    initial = reload()
    assert len(initial.group_plans) == 1
    plan_id = initial.group_plans[0].group_plan_id
    roster = load_class_roster(root, section.class_id)
    ordered = sorted(
        roster.students, key=lambda item: (student_sort_name(item), item.student_id)
    )
    ids = [item.student_id for item in ordered]
    assert set(ids) == set(section.students)
    assert len(ids) == len(section.students)
    assigned = 0
    for index, expected in enumerate(section.cluster_members, 1):
        before = reload()
        revisions = list_work_snapshots(root, work)
        plan = before.group_plans[0]
        choice = next(
            i for i, group in enumerate(plan.proposed_groups, 1)
            if group.label == f"Cluster {index}"
        )
        steps = [
            *plan_steps(root, activity, plan_id),
            step("edit", "2", "2. Edit planned groups"),
            step("bulk", "4", "4. Manage students in this planned Cluster"),
            step("select-cluster", str(choice), f"{choice}. Cluster {index} ("),
            step("place", "1", "Add or move roster students INTO"),
        ]
        page = 0
        prompt = "Choose an item or action: "
        for student in sorted(expected, key=ids.index):
            offset = ids.index(student)
            desired_page = offset // 10
            while page < desired_page:
                steps.append(
                    step(
                        f"page-{page}", "n", f"Page {page + 1} of 3",
                        "N. Next page", prompt=prompt,
                    )
                )
                page += 1
            steps.append(
                step(
                    f"student-{offset}", str(offset % 10 + 1),
                    f"{offset % 10 + 1}. [ ]", f"({student})",
                    prompt=prompt,
                )
            )
        steps.extend(
            (
                step(
                    "review", "d", f"Selected: {len(expected)} of",
                    prompt=prompt,
                ),
                step(
                    "save-batch", "SAVE BATCH", f"Target: Cluster {index} (",
                    f"Selected: {len(expected)}; added: {len(expected)}; moved: 0",
                    ACTOR, prompt="Choose SAVE BATCH or navigation: ",
                ),
                step("saved", "", "Batch saved.", prompt=PAUSE),
                step("quit", "q", "4. Manage students in this planned Cluster"),
            )
        )
        run_menu(entry, steps)
        current = reload()
        assigned += len(expected)
        assert len(current.group_plans) == 1
        actual_plan = current.group_plans[0]
        assert actual_plan.status == "draft"
        for number, students in enumerate(section.cluster_members, 1):
            group = next(
                g for g in actual_plan.proposed_groups
                if g.label == f"Cluster {number}"
            )
            assert set(group.student_ids) == (
                set(students) if number <= index else set()
            )
        assert len(actual_plan.unresolved_student_ids) == len(ids) - assigned
        assert current == ConcordRecordGraph(
            activities=initial.activities, sessions=initial.sessions,
            group_plans=current.group_plans,
        )
        assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)

    # Preview and approval are independent canonical plan-only revisions.
    for action, token, status in (
        ("7", "PREVIEW", "previewed"),
        ("8", "APPROVE", "approved"),
    ):
        revisions = list_work_snapshots(root, work)
        run_menu(
            entry,
            (
                *plan_steps(root, activity, plan_id),
                step("action", action, f"{action}. {token.title()}"),
                step("confirm", token, "Canonical Groups", ACTOR, prompt=CONFIRM)
                if token == "APPROVE" else
                step("confirm", token, "Unresolved students: 0", ACTOR,
                     prompt=CONFIRM),
                step("receipt", "", f"Status: {status}", prompt=PAUSE),
                step("quit", "q", f"Status: {status}"),
            ),
        )
        verified = reload()
        assert verified.group_plans[0].status == status
        assert verified == ConcordRecordGraph(
            activities=initial.activities, sessions=initial.sessions,
            group_plans=verified.group_plans,
        )
        assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)

    approved = reload()
    revisions = list_work_snapshots(root, work)
    apply_steps = (
        *plan_steps(root, activity, plan_id),
        step("apply", "10", "10. Apply approved plan"),
        step("context", "1", "1. One Session"),
        step("session", "1", "Session 1 - Day 1"),
        step(
            "preview", "", "Canonical Groups to create: 6",
            f"Canonical Memberships to create: {len(ids)}",
            "Students left without Membership: 0",
            "No changes have been written.", prompt=PAUSE,
        ),
    )
    before_cancel = snapshot_tree(root / "classes" / section.class_id)
    run_menu(
        entry,
        (
            *apply_steps,
            step("cancel", "", "Canonical Groups: 6", ACTOR, prompt=CONFIRM),
            step("quit", "q", "Status: approved"),
        ),
    )
    require_delta(
        before_cancel, snapshot_tree(root / "classes" / section.class_id), {}
    )
    run_menu(
        entry,
        (
            *apply_steps,
            step("confirm", "APPLY", "Canonical Groups: 6", ACTOR, prompt=CONFIRM),
            step(
                "receipt", "", "Groups created: 6",
                f"Memberships created: {len(ids)}", prompt=PAUSE,
            ),
            step("quit", "q", "Status: applied"),
        ),
    )
    final = reload()
    assert final.group_plans[0].status == "applied"
    assert len(final.groups) == 6
    assert len(final.memberships) == len(ids)
    for index, expected in enumerate(section.cluster_members, 1):
        group = next(g for g in final.groups if g.label == f"Cluster {index}")
        members = [m for m in final.memberships if m.group_id == group.group_id]
        assert len(members) == len(expected)
        assert {m.participant_reference.participant_id for m in members} == set(
            expected
        )
        assert all(m.participant_reference.owning_system == "core" for m in members)
        assert all(
            m.participant_reference.participant_kind == "core_student"
            for m in members
        )
    assert final == ConcordRecordGraph(
        activities=approved.activities, sessions=approved.sessions,
        group_plans=final.group_plans, groups=final.groups,
        memberships=final.memberships,
    )
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
    return final


SCALE_NAME = "Synthetic Four Levels"
RUBRIC_NAME = "Synthetic Discussion Rubric"
INDIVIDUAL = "Individual discussion evidence"
CLUSTER = "Cluster analysis"
INDIVIDUAL_DEFINITION = "Evaluate each learner's evidence-based discussion."
CLUSTER_DEFINITION = "Evaluate the Cluster's shared analysis independently."


def assessment_steps(
    root: Path, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    # The same ordinary Continue setup route supports source and target.
    prefix = continue_steps(root, activity)
    return (
        *prefix[:-1],
        step("setup", "r", "Use saved rubric / target assessment setup"),
        step("assessment", "1", f"Target class: {activity.class_id}",
             "Open saved rubric, Scale or Criteria setup"),
    )


def assessment_graph(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> ConcordRecordGraph:
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    return load_current_record_graph(
        fixture.root, work, standards_library=fixture.standards
    ).graph


def create_source_assessment(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> None:
    root = fixture.root
    initial = assessment_graph(fixture, activity)
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    revisions = list_work_snapshots(root, work)
    assert not initial.scoring_scales and not initial.criterion_sets
    run_menu(
        entry,
        (
            *assessment_steps(root, activity),
            step("scales", "3", "3. Scoring scales"),
            step("create-scale", "1", "1. Create Scoring Scale"),
            step("scale-name", SCALE_NAME, "Create Scoring Scale",
                 prompt="Scale name: "),
            step("starter", "1", "Four-level proficiency"),
            step("review-levels", "", "Review Exact Scale Draft", "Exceeding",
                 prompt=PAUSE),
            step("use-draft", "1", "1. Use this draft"),
            step("intended-use", "", "Create Scoring Scale", prompt="Intended use: "),
            step("notes", "", "Optional notes on combining assessment results",
                 prompt="Notes: "),
            step("create-confirm", "CREATE", f"Scale: {SCALE_NAME}", ACTOR,
                 prompt=CONFIRM),
            step("created", "", "Scale created; not yet linked", prompt=PAUSE),
            step("next", "3", "Save this Scale for another class"),
            step("save-scale", "SAVE", "Source native Scale ID:", ACTOR,
                 prompt=CONFIRM),
            step("preset-saved", "", "Both writes succeeded independently.",
                 prompt=PAUSE),
            step("quit", "q", "1. Create Scoring Scale"),
        ),
    )
    scaled = assessment_graph(fixture, activity)
    assert len(scaled.scoring_scales) == 1
    native_scale = scaled.scoring_scales[0]
    assert [type(level.value) for level in native_scale.levels] == [int] * 4
    assert [level.value for level in native_scale.levels] == [1, 2, 3, 4]
    assert [level.label for level in native_scale.levels] == [
        "Developing", "Approaching", "Meeting", "Exceeding",
    ]
    assert scaled == replace(initial, scoring_scales=scaled.scoring_scales)
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)

    revisions = list_work_snapshots(root, work)
    run_menu(
        entry,
        (
            *assessment_steps(root, activity),
            step("criteria", "2", "2. Criteria"),
            step("create-rubric", "1", "1. Create and use a rubric (guided)"),
            step("rubric-name", RUBRIC_NAME, "Create a rubric",
                 prompt="Assessment/rubric name: "),
            step("purpose", "Separate individual and Cluster judgments.",
                 "Create a rubric", prompt="Purpose: "),
            step("scope", "2", "Reusable intent (still Activity-owned)"),
            step("add-individual", "1", "1. Add a Criterion"),
            step("individual-name", INDIVIDUAL, "Rubric Criterion",
                 prompt="What are you assessing? (Criterion name): "),
            step("individual-definition", INDIVIDUAL_DEFINITION, "Rubric Criterion",
                 prompt="Describe the evidence or judgment: "),
            step("individual-kind", "1", "Linked to a Focus Standard"),
            step("focus", "1", STANDARD_ID),
            step("individual-target", "1", "Individual student"),
            step("individual-target-done", "d", "Selected: 1"),
            step("individual-alignment", "1", "Keep current alignments (or none)"),
            step("individual-scale", "2", f"2. {SCALE_NAME}"),
            step("add-cluster", "1", "1. Add a Criterion"),
            step("cluster-name", CLUSTER, "Rubric Criterion",
                 prompt="What are you assessing? (Criterion name): "),
            step("cluster-definition", CLUSTER_DEFINITION, "Rubric Criterion",
                 prompt="Describe the evidence or judgment: "),
            step("cluster-kind", "2", "Local classroom judgment"),
            step("cluster-target", "2", "Cluster Group"),
            step("cluster-target-done", "d", "Selected: 1"),
            step("cluster-alignment", "1", "Keep current alignments (or none)"),
            step("cluster-scale", "2", f"2. {SCALE_NAME}"),
            step("review", "5", "Finish and review (no write yet)"),
            step("create-use", "CREATE & USE", INDIVIDUAL, CLUSTER, ACTOR,
                 prompt=CONFIRM),
            step("created-selected", "", "Rubric Created and Selected",
                 prompt=PAUSE),
            step("save-rubric", "5", "5. Save this assessment for another class"),
            step("select-rubric", "1", f"1. {RUBRIC_NAME}"),
            step("exact-scale", "2", f"2. {SCALE_NAME}"),
            step("save-preset", "SAVE", "SAVE is one separate reusable-preset write",
                 ACTOR, prompt=CONFIRM),
            step("saved", "", "Assessment Saved for Another Class", prompt=PAUSE),
            step("quit", "q", "1. Create and use a rubric (guided)"),
        ),
    )
    result = assessment_graph(fixture, activity)
    assert len(result.criterion_sets) == 1
    assert len(result.criteria) == 2
    assert result.criterion_sets[0].criterion_set_kind == "mixed"
    assert result.criterion_sets[0].standards_profile_id == PROFILE_ID
    criteria = {criterion.label: criterion for criterion in result.criteria}
    assert set(criteria) == {INDIVIDUAL, CLUSTER}
    assert criteria[INDIVIDUAL].criterion_kind == "standard_backed"
    assert criteria[INDIVIDUAL].standard_id == STANDARD_ID
    assert criteria[INDIVIDUAL].supported_target_kinds == ("core_student",)
    assert criteria[CLUSTER].criterion_kind == "local"
    assert criteria[CLUSTER].standard_id is None
    assert criteria[CLUSTER].supported_target_kinds == ("concord_group",)
    assert all(
        item.default_scoring_scale_id == native_scale.scoring_scale_id
        for item in result.criteria
    )
    assert result == replace(
        scaled, activities=result.activities, criterion_sets=result.criterion_sets,
        criteria=result.criteria,
    )
    selection = read_activity_criterion_set_selection(
        activity.class_id, activity.activity_id,
        workspace_root=root, standards_library=fixture.standards,
    )
    assert selection.criterion_set_ids == (result.criterion_sets[0].criterion_set_id,)
    assert list_work_snapshots(root, work) == (
        *revisions, revisions[-1] + 1, revisions[-1] + 2,
    )


def import_target_assessment(
    fixture: WitnessWorkspace, source: ActivitySummary, target: ActivitySummary
) -> None:
    root = fixture.root
    before = assessment_graph(fixture, target)
    source_graph = assessment_graph(fixture, source)
    work = ModuleWorkRef("concord", target.class_id, target.activity_id)
    revisions = list_work_snapshots(root, work)
    assert not before.criterion_sets and not before.scoring_scales
    prefix = (
        *assessment_steps(root, target),
        step("saved-assessment", "1", "1. Use saved assessment setup"),
        step("select-saved", "1", f"1. {RUBRIC_NAME}"),
        step("read-only-preview", "", "Saved Assessment — Read-only Preview",
             prompt=PAUSE),
        step("recommended-scale", "1", f"Recommended: {SCALE_NAME}"),
    )
    tree = root / "classes" / target.class_id
    snapshot = snapshot_tree(tree)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", "This creates fresh Activity configuration only.",
                 ACTOR, prompt=CONFIRM),
            step("quit", "q", "1. Use saved assessment setup"),
        ),
    )
    require_delta(snapshot, snapshot_tree(tree), {})
    run_menu(
        entry,
        (
            *prefix,
            step("use", "USE", "This creates fresh Activity configuration only.",
                 ACTOR, prompt=CONFIRM),
            step("added", "", "Criteria: 2", "Scores created: 0", prompt=PAUSE),
            step("return", "b", "1. Use saved assessment setup"),
            step("verified", "", "Target Assessment Verification",
                 "No Score records changed during this setup.", prompt=PAUSE),
            step("quit", "q", "Continue Classroom Setup"),
        ),
    )
    result = assessment_graph(fixture, target)
    assert len(result.scoring_scales) == len(result.criterion_sets) == 1
    assert len(result.criteria) == 2
    scale = result.scoring_scales[0]
    original_scale = source_graph.scoring_scales[0]
    assert scale.scoring_scale_id != original_scale.scoring_scale_id
    assert scale.lineage_id != original_scale.lineage_id
    assert scale.levels == original_scale.levels
    assert [type(level.value) for level in scale.levels] == [int] * 4
    assert scale.scale_type == original_scale.scale_type
    assert result.criterion_sets[0].criterion_set_id != (
        source_graph.criterion_sets[0].criterion_set_id
    )
    assert result.criterion_sets[0].lineage_id != (
        source_graph.criterion_sets[0].lineage_id
    )
    assert result.criterion_sets[0].standards_profile_id == PROFILE_ID
    assert {item.criterion_id for item in result.criteria}.isdisjoint(
        {item.criterion_id for item in source_graph.criteria}
    )
    originals = {item.label: item for item in source_graph.criteria}
    for item in result.criteria:
        original = originals[item.label]
        assert item.definition == original.definition
        assert item.criterion_kind == original.criterion_kind
        assert item.standard_id == original.standard_id
        assert item.supported_target_kinds == original.supported_target_kinds
        assert item.default_scoring_scale_id == scale.scoring_scale_id
    assert result == replace(
        before, activities=result.activities, criterion_sets=result.criterion_sets,
        criteria=result.criteria, scoring_scales=result.scoring_scales,
    )
    selection = read_activity_criterion_set_selection(
        target.class_id, target.activity_id,
        workspace_root=root, standards_library=fixture.standards,
    )
    assert selection.criterion_set_ids == (result.criterion_sets[0].criterion_set_id,)
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)


STARTER_KEY = "structured_academic_controversy"
STARTER_NAME = "Structured Academic Controversy"
TEMPLATE_ID = "starter-structured-academic-controversy"
PACKET_NAME = "Synthetic Two-Page Cluster Packet"


def open_activity_steps(
    root: Path, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    activities = list_activities(workspace_root=root)
    selected = next(
        i for i, item in enumerate(activities, 1)
        if (item.class_id, item.activity_id)
        == (activity.class_id, activity.activity_id)
    )
    return (
        root_step("root", "2"),
        step(
            "open-activity", str(selected),
            f"{selected}. {activity.title} ({activity.class_id} / "
            f"{activity.activity_id})",
        ),
    )


def material_steps(
    root: Path, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    return (
        *open_activity_steps(root, activity),
        step("prepare", "2", "2. Prepare", f"Activity: {activity.title}"),
        step("materials", "1", "1. Prepare classroom materials"),
    )


def install_packet(fixture: WitnessWorkspace, source: ActivitySummary) -> None:
    root = fixture.root
    run_menu(
        entry,
        (
            root_step("templates", "5"),
            step("starter-library", "9", "9. Browse / install / update starter"),
            step("install-one", "2", "2. Install / update one starter Template"),
            step("select-starter", "5", f"5. {STARTER_NAME} ({STARTER_KEY})"),
            step("install", "INSTALL", f"Starter: {STARTER_KEY}", ACTOR,
                 prompt=CONFIRM),
            step("receipt", "", "Starter Installation Result", TEMPLATE_ID,
                 prompt=PAUSE),
            step("quit", "q", "2. Install / update one starter Template"),
        ),
    )
    template = get_template(TEMPLATE_ID, workspace_root=root)
    current = next(
        item for item in template.versions
        if item.template_version_id == template.summary.current_template_version_id
    )
    choices = [
        key for key in ("activity", "group", "participant", "teacher")
        if key in current.compatibility.audience_kinds
    ]
    group_choice = str(choices.index("group") + 1)
    run_menu(
        entry,
        (
            *material_steps(root, source),
            step("from-template", "2", "2. Start with a saved Template"),
            step("choose-template", "1", f"1. {STARTER_NAME}"),
            step("audience", group_choice, f"{group_choice}. One set for each group"),
            step("packet-name", PACKET_NAME, "Save Classroom Packet",
                 prompt="Packet name: "),
            step("save", "SAVE", f"Saved Packet: {PACKET_NAME}",
                 "Copies for: each group", ACTOR, prompt=CONFIRM),
            step("saved", "2", f"Packet: {PACKET_NAME}",
                 "Return to classroom materials"),
            step("quit", "q", "1. Use a saved Packet"),
        ),
    )
    packets = list_packets(workspace_root=root)
    assert len(packets) == 1
    assert packets[0].name == PACKET_NAME
    assert packets[0].component_count == 1


def generate_and_verify_packets(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> tuple[set[str], set[str], set[str], set[str]]:
    root = fixture.root
    before = assessment_graph(fixture, activity)
    assert not before.packet_instances and not before.artifact_instances
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    prefix = (
        *material_steps(root, activity),
        step("use-packet", "1", "1. Use a saved Packet"),
        step("choose-packet", "1", f"1. {PACKET_NAME}"),
        step("session", "1", "Day 1"),
    )
    anchors = (
        f"Packet: {PACKET_NAME}", "Packet Instances: 6", "Artifacts: 6",
        "Pages: 12", "Routes: 12", ACTOR,
    )
    workspace_before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", *anchors, prompt=CONFIRM),
            step("quit", "q", "1. Use a saved Packet"),
        ),
    )
    require_delta(workspace_before, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *prefix,
            step("generate", "GENERATE", *anchors, prompt=CONFIRM),
            step("generated", "3", "Packet generation completed.",
                 "Ready PDFs: 6", "Pages: 12", "Routes: 12"),
            step("quit", "q", "1. Use a saved Packet"),
        ),
    )
    after = assessment_graph(fixture, activity)
    assert len(after.packet_instances) == len(after.artifact_instances) == 6
    assert len(after.artifact_pages) == 12
    assert len({packet.generation_id for packet in after.packet_instances}) == 1
    saved_packet = list_packets(workspace_root=root)[0]
    assert {packet.packet_version_id for packet in after.packet_instances} == {
        saved_packet.current_packet_version_id
    }
    groups = {group.group_id for group in before.groups}
    assert {packet.target_context.group_id for packet in after.packet_instances} == (
        groups
    )
    assert {artifact.group_id for artifact in after.artifact_instances} == groups
    artifacts = {
        artifact.artifact_instance_id: artifact for artifact in after.artifact_instances
    }
    pages = {page.artifact_page_id: page for page in after.artifact_pages}
    route_ids: set[str] = set()
    paths: set[str] = set()
    assert len(before.sessions) == 1
    session_id = before.sessions[0].session_id
    for packet in after.packet_instances:
        assert packet.generation_status == "generated"
        assert packet.session_id == session_id
        assert packet.activity_id == activity.activity_id
        assert packet.target_context.audience_kind == "group"
        assert packet.output_relative_path is not None
        output = safe_module_work_descendant(root, work, packet.output_relative_path)
        content = output.read_bytes()
        assert content.startswith(b"%PDF")
        assert hashlib.sha256(content).hexdigest() == packet.output_sha256
        paths.add(packet.output_relative_path)
        pdf = pdfium.PdfDocument(content)
        try:
            assert len(pdf) == 2
        finally:
            pdf.close()
        assert len(packet.artifact_bindings) == 1
        artifact = artifacts[packet.artifact_bindings[0].artifact_instance_id]
        assert artifact.packet_instance_id == packet.packet_instance_id
        assert artifact.group_id == packet.target_context.group_id
        assert artifact.session_id == session_id
        assert artifact.activity_id == activity.activity_id
        assert artifact.artifact_status == "generated"
        assert artifact.generation_status == "completed"
        assert artifact.expected_return_status == "returned_expected"
        assert len(artifact.page_ids) == 2
        ordered = [pages[page_id] for page_id in artifact.page_ids]
        assert [page.page_number for page in ordered] == [1, 2]
        for page in ordered:
            assert page.artifact_instance_id == artifact.artifact_instance_id
            assert page.page_status == "generated"
            assert page.return_expected and page.route_required
            assert page.route_id is not None
            registration = load_route_registration(
                root, RouteLocator(schema="PDS2", work=work, route_id=page.route_id)
            )
            assert registration.locator.work == work
            assert registration.target.record_kind == "artifact_page"
            assert registration.target.record_id == page.artifact_page_id
            assert str(registration.module_details["page_number"]) == str(
                page.page_number
            )
            route_ids.add(page.route_id)
    assert len(paths) == 6
    assert len(route_ids) == 12
    assert all(item.attribution_status == "proposed" for item in after.artifact_authors)
    assert all(
        item.confirmation_status == "proposed" for item in after.artifact_subjects
    )
    assert after == replace(
        before, packet_instances=after.packet_instances,
        artifact_instances=after.artifact_instances,
        artifact_pages=after.artifact_pages,
        artifact_authors=after.artifact_authors,
        artifact_subjects=after.artifact_subjects,
    )
    before_readiness = snapshot_tree(root)
    run_menu(
        entry,
        (
            *open_activity_steps(root, activity),
            step("readiness", "r", "Before class - lesson readiness (read-only)"),
            step(
                "read-only", "b", "Packets generated: 6; still preparing: 0;",
                "Printing/distribution: not verified",
                "Return records: 0 Artifact(s) have routed page references;",
                "6 expected-return Artifact(s) have none.",
                "Review, Score, Share and teacher decisions are not inferred here.",
                prompt="Select B to return: ",
            ),
            step("quit", "q", "Activity Tasks"),
        ),
    )
    require_delta(before_readiness, snapshot_tree(root), {})
    return (
        {packet.packet_instance_id for packet in after.packet_instances},
        set(artifacts), set(pages), route_ids,
    )


def write_digital_returns(
    fixture: WitnessWorkspace,
    activity: ActivitySummary,
    folder: Path,
    prefix: str,
) -> tuple[Path, Path, tuple[str, str]]:
    """Derive test input pixels from one actual rendered two-page group PDF."""
    graph = assessment_graph(fixture, activity)
    group = next(item for item in graph.groups if item.label == "Cluster 1")
    packet = next(
        item for item in graph.packet_instances
        if item.target_context.group_id == group.group_id
    )
    artifact = next(
        item for item in graph.artifact_instances
        if item.packet_instance_id == packet.packet_instance_id
    )
    assert packet.output_relative_path is not None
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    output = safe_module_work_descendant(
        fixture.root, work, packet.output_relative_path
    )
    original = output.read_bytes()
    document = pdfium.PdfDocument(original)
    paths = []
    try:
        assert len(document) == 2
        for index in range(2):
            page = document[index]
            try:
                bitmap = page.render(scale=3)
                try:
                    image = bitmap.to_pil().convert("RGB")
                finally:
                    bitmap.close()
            finally:
                page.close()
            try:
                # A distinct small synthetic mark, far from the header QR.
                draw = ImageDraw.Draw(image)
                draw.text(
                    (40, image.height - 70),
                    f"SYNTHETIC {prefix} LOGICAL PAGE {index + 1}",
                    fill=(30, 30, 160),
                )
                if prefix == "target" and index == 0:
                    draw.text(
                        (40, image.height - 105),
                        "SYNTHETIC: Learner01 cited evidence; Cluster compared claims.",
                        fill=(30, 30, 160),
                    )
                destination = folder / f"{prefix}-page-{index + 1}.png"
                image.save(destination)
                paths.append(destination)
            finally:
                image.close()
    finally:
        document.close()
    assert output.read_bytes() == original
    return paths[0], paths[1], (artifact.page_ids[0], artifact.page_ids[1])


def route_steps(
    root: Path, opened: ActivitySummary, sources: tuple[Path, ...]
) -> tuple[PromptStep, ...]:
    return (
        *open_activity_steps(root, opened),
        step("collect", "3", "3. Collect"),
        step("route-handoff", "r", "R. Route or review scans"),
        step("route-scans", "1", "1. Route scans"),
        step(
            "custom", "c", "C. Choose custom file/folder path",
            prompt="Select scan: ",
        ),
        step(
            "paths", ";".join(str(path) for path in sources),
            "Route Scans — Custom Path",
            prompt="Source file/folder paths (semicolon separated): ",
        ),
    )


def check_return_delta(
    fixture: WitnessWorkspace,
    activity: ActivitySummary,
    before: ConcordRecordGraph,
    expected: dict[str, Path],
) -> ConcordRecordGraph:
    """Check the entire academic graph delta plus exact retained source bytes."""
    result = assessment_graph(fixture, activity)
    old_ids = {item.scan_reference_id for item in before.scan_references}
    added = [
        item for item in result.scan_references
        if item.scan_reference_id not in old_ids
    ]
    assert len(added) == len(expected)
    assert {item.artifact_page_id for item in added} == set(expected)
    assert {
        item.scan_reference_id: item for item in result.scan_references
        if item.scan_reference_id in old_ids
    } == {item.scan_reference_id: item for item in before.scan_references}
    pages = {item.artifact_page_id: item for item in before.artifact_pages}
    for scan in added:
        original = expected[scan.artifact_page_id].read_bytes()
        retained = fixture.root / scan.retained_source_relative_path
        assert retained.resolve().is_relative_to(fixture.root.resolve())
        assert retained.read_bytes() == original
        assert scan.retained_source_sha256 == hashlib.sha256(original).hexdigest()
        assert scan.source_page_number == 1  # each input is one physical image
        assert scan.activity_id == activity.activity_id
        assert scan.route_id == pages[scan.artifact_page_id].route_id
        assert scan.created_provenance.source_kind == "routed"
        assert scan.created_provenance.actor.actor_id == "pds_core_dispatch"
    expected_pages = {
        key: replace(page, page_status="returned") if key in expected else page
        for key, page in pages.items()
    }
    assert {
        item.artifact_page_id: item for item in result.artifact_pages
    } == expected_pages
    expected_artifacts = {}
    for artifact in before.artifact_instances:
        changed = any(key in expected for key in artifact.page_ids)
        if changed:
            complete = all(
                expected_pages[key].page_status == "returned"
                for key in artifact.page_ids
                if expected_pages[key].return_expected
            )
            artifact = replace(
                artifact, artifact_status="returned" if complete
                else "partially_returned",
            )
        expected_artifacts[artifact.artifact_instance_id] = artifact
    assert {
        item.artifact_instance_id: item for item in result.artifact_instances
    } == expected_artifacts
    assert result == replace(
        before, artifact_instances=result.artifact_instances,
        artifact_pages=result.artifact_pages, scan_references=result.scan_references,
    )
    return result


def qualify_return_intake(
    fixture: WitnessWorkspace,
    source: ActivitySummary,
    target: ActivitySummary,
    folder: Path,
) -> None:
    root = fixture.root
    folder.mkdir()
    a1, a2, a_ids = write_digital_returns(fixture, source, folder, "source")
    b1, b2, b_ids = write_digital_returns(fixture, target, folder, "target")
    missing = folder / "missing-qr.png"
    with Image.new("RGB", (800, 1000), "white") as image:
        ImageDraw.Draw(image).text((40, 40), "SYNTHETIC NO ROUTE", fill="black")
        image.save(missing)
    inputs = {path: path.read_bytes() for path in (a1, a2, b1, b2, missing)}
    a_before = assessment_graph(fixture, source)
    b_before = assessment_graph(fixture, target)
    assert not a_before.scan_references and not b_before.scan_references
    assert not list_routing_failures(workspace_root=root)

    # Cancellation is entirely read-only, even when invoked from another class.
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *route_steps(root, target, (a2,)),
            step("cancel", "", f"Source: {a2}", prompt=CONFIRM),
            step("quit", "q", "1. Route scans"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})

    # Reverse logical order: page 2 arrives first, through the other class.
    other_tree = root / "classes" / target.class_id
    other_before = snapshot_tree(other_tree)
    run_menu(
        entry,
        (
            *route_steps(root, target, (a2,)),
            step("route", "ROUTE", f"Source: {a2}", prompt=CONFIRM),
            step("receipt", "", "Dispatched: 1", "Review required: 0",
                 prompt=PAUSE),
            step("back", "b", "1. Route scans"),
            step("quit", "q", "R. Route or review scans"),
        ),
    )
    partial = check_return_delta(fixture, source, a_before, {a_ids[1]: a2})
    require_delta(other_before, snapshot_tree(other_tree), {})
    assert assessment_graph(fixture, target) == b_before

    from issue155_collection import assert_incomplete_collection_is_read_only

    assert_incomplete_collection_is_read_only(fixture, source)

    # One shared batch completes source and target and retains one unroutable input.
    run_menu(
        entry,
        (
            *route_steps(root, source, (a1, b1, b2, missing)),
            step("route", "ROUTE", "Source files/folders: 4", prompt=CONFIRM),
            step("receipt", "", "Sources: 4", "Dispatched: 3",
                 "Review required: 1", prompt=PAUSE),
            step("back", "b", "1. Route scans"),
            step("quit", "q", "R. Route or review scans"),
        ),
    )
    check_return_delta(fixture, source, partial, {a_ids[0]: a1})
    check_return_delta(fixture, target, b_before, dict(zip(b_ids, (b1, b2))))
    failures = list_routing_failures(workspace_root=root)
    assert len(failures) == 1
    failure = load_routing_failure_metadata(root, failures[0].failure_id)
    assert failure.failure_category == "payload_missing"
    assert failure.source_filename == missing.name
    assert failure.source_page_number == 1
    assert failure.retained_source_path is not None
    assert failure.source_sha256 == hashlib.sha256(inputs[missing]).hexdigest()
    assert (root / failure.retained_source_path).read_bytes() == inputs[missing]
    assert all(path.read_bytes() == data for path, data in inputs.items())
