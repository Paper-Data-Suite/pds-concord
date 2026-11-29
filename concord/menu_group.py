"""Teacher-facing Group and Membership workflows for one Concord Activity."""

from __future__ import annotations

import uuid

from pds_core.workspace import resolve_workspace_root

from concord.menu_actor_action import confirm_actor_write
from concord.menu_assignment_end import (
    assignment_end_review,
    choose_assignment_end_status,
)
from concord.menu_context import CancelMenuAction, MenuSessionContext
from concord.menu_group_plan import launch_group_plan_menu
from concord.menu_navigation import (
    ConcordMenuChoice,
    NavigationChoice,
    QuitPDS,
    ReturnToMainMenu,
    navigation_hint_with_help,
    parse_menu_navigation,
)
from concord.menu_prompts import (
    choose_effective_context,
    choose_group,
    choose_membership,
    choose_students,
    confirm_write,
    handle_write_error,
    prompt_text,
    select_one,
    show_result,
    slug_identifier,
)
from concord.menu_saved_groupings import launch_saved_groupings_menu
from concord.menu_standards_context import standards_kwargs_for_activity
from concord.menu_teacher_history import distinguish_equal_labels
from concord.menu_ui import (
    activity_context_label,
    clear_screen,
    pause_for_user,
    print_menu_header,
    print_navigation,
)
from concord.models import EffectiveContext
from concord.workflows import (
    ActivitySummary,
    AddMembershipsRequest,
    ConcordWorkflowConflictError,
    ConcordWorkflowError,
    ConcordWorkflowValidationError,
    CreateGroupRequest,
    EndMembershipRequest,
    GroupMemberSpec,
    GroupSummary,
    ReassignMembershipRequest,
    UpdateGroupRequest,
    add_memberships,
    create_group,
    end_membership,
    list_groups,
    list_memberships,
    list_sessions,
    reassign_membership,
    show_activity,
    show_group,
    update_group,
)

_GROUP_STATUS_CHOICES = (
    "planned",
    "active",
    "inactive",
    "completed",
    "cancelled",
    "archived",
    "superseded",
)
_GROUP_STATUS_LABELS = (
    "Planned - the Group is being prepared",
    "Active - the Group is currently in use",
    "Inactive - the Group is not presently in use",
    "Completed - the Group's classroom work has concluded",
    "Cancelled - the planned Group arrangement was cancelled",
    "Archived - the Group remains available as historical context",
    "Superseded - the Group is marked superseded; no successor is created",
)


def _choose_group_status(activity: ActivitySummary, group: GroupSummary) -> str:
    """Select a native Group status; do not invent a Group successor or link."""
    if group.status not in _GROUP_STATUS_CHOICES:
        raise ConcordWorkflowValidationError(
            "The Group has an unrecognized status. Reopen the Group; nothing changed."
        )
    labels = tuple(
        label + (" [current]" if status == group.status else "")
        for status, label in zip(
            _GROUP_STATUS_CHOICES, _GROUP_STATUS_LABELS, strict=True
        )
    )
    choice = select_one(
        "\n".join(
            (
                "Edit Group Status",
                f"Activity: {activity.title}",
                f"Class: {activity.class_id}",
                f"Group: {group.label}",
                f"Group ID: {group.group_id}",
                f"Current status: {group.status}",
                f"Snapshot: {activity.snapshot_revision}",
            )
        ),
        _GROUP_STATUS_CHOICES,
        labels,
        help_text=(
            "These are the exact native Group statuses; they are not a new "
            "transition policy. Selecting Superseded only sets this Group's "
            "status: it does not create another Group, record a successor link, "
            "move students, or establish evidence, Scores, or Grades. "
            "Use the dedicated Group and Membership workflows for those actions."
        ),
    )
    if choice not in _GROUP_STATUS_CHOICES:
        raise ConcordWorkflowValidationError(
            "Invalid Group status choice. No changes were saved."
        )
    return choice


def _latest(activity: ActivitySummary) -> ActivitySummary:
    return show_activity(activity.class_id, activity.activity_id).summary


def _handle_error(
    activity: ActivitySummary,
    title: str,
    error: Exception,
) -> None:
    handle_write_error(
        error,
        reload=lambda: _latest(activity),
        error_title=title,
    )


def _list_groups(activity: ActivitySummary) -> None:
    clear_screen()
    print_menu_header("Groups")
    try:
        groups = list_groups(activity.class_id, activity.activity_id)
    except ConcordWorkflowError as error:
        print(f"Groups could not be loaded: {error}")
    else:
        if not groups:
            print("No Groups are available.")
        labels = distinguish_equal_labels(
            tuple(
                f"{item.label} - {item.status.replace('_', ' ')}; "
                f"members: {item.member_count}"
                for item in groups
            ),
            noun="group choice",
        )
        for label in labels:
            print(label)
    print()
    pause_for_user()


def _create_group(activity: ActivitySummary, state: MenuSessionContext) -> None:
    try:
        current = _latest(activity)
        label = prompt_text(
            "Create Group",
            "Group label",
            help_text="Use the classroom-facing name for this Activity-specific Group.",
        )
        assert label is not None
        proposed = slug_identifier(label, "group")
        group_id = prompt_text(
            "Create Group",
            "Group ID",
            help_text="The Group ID is durable and distinct from the display label.",
            default=proposed,
        )
        assert group_id is not None
        description = prompt_text(
            "Create Group",
            "Description",
            help_text="Optional short description of the Group's purpose.",
            optional=True,
        )
        actor = confirm_actor_write(
            "Create Group",
            "CREATE",
            (
                f"Activity: {current.title}",
                f"Group: {label}",
                f"Group ID: {group_id}",
                "Status: planned",
            ),
            state=state,
            legacy_confirm=confirm_write,
        )
        if actor is None:
            return
        result = create_group(
            CreateGroupRequest(
                class_id=current.class_id,
                activity_id=current.activity_id,
                group_id=group_id,
                label=label,
                expected_snapshot_revision=current.snapshot_revision,
                actor=actor,
                description=description,
            ),
            **standards_kwargs_for_activity(current),
        )
        show_result(
            "Group Result",
            (
                (
                    "Group saved."
                    if not result.commit.no_op
                    else "No changes were needed."
                ),
                f"Group: {result.group_id}",
                f"Snapshot: {result.commit.snapshot_revision}",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except Exception as error:
        _handle_error(activity, "Group Error", error)


def _choose_parent_group(
    activity: ActivitySummary,
    current_group_id: str,
) -> str | None:
    groups = tuple(
        item
        for item in list_groups(activity.class_id, activity.activity_id)
        if item.group_id != current_group_id
    )
    options: tuple[GroupSummary | None, ...] = (None, *groups)
    labels = ("No parent Group",) + distinguish_equal_labels(
        tuple(item.label for item in groups), noun="group choice"
    )
    selected = select_one(
        "Choose Parent Group",
        options,
        labels,
        help_text=(
            "A parent must belong to this Activity. Concord rejects parent cycles."
        ),
    )
    if selected is None:
        return None
    return selected.group_id


def _choose_group_context(
    activity: ActivitySummary,
) -> EffectiveContext | None:
    while True:
        clear_screen()
        print_menu_header("Group Effective Context")
        print("1. Set Session context")
        print("2. Clear Session context")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Group Context Help")
            print("A Group context limits when its contextual assignments may apply.")
            print("Leave it unset when the Group is valid across the Activity.")
            print()
            pause_for_user()
            continue
        if navigation is NavigationChoice.BACK:
            raise CancelMenuAction
        if choice == "1":
            sessions = list_sessions(activity.class_id, activity.activity_id)
            return choose_effective_context(activity.activity_id, sessions)
        if choice == "2":
            return None
        print(navigation_hint_with_help())
        pause_for_user()


def _edit_group(activity: ActivitySummary, state: MenuSessionContext) -> None:
    try:
        groups = list_groups(activity.class_id, activity.activity_id)
        selected = choose_group(groups, title="Edit a Group")
        detail = show_group(activity.class_id, activity.activity_id, selected.group_id)
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except Exception as error:
        _handle_error(activity, "Group Error", error)
        return
    while True:
        clear_screen()
        print_menu_header("Edit Group")
        print(f"Group: {selected.label}")
        print()
        print("1. Label")
        print("2. Description")
        print("3. Status")
        print("4. Parent Group")
        print("5. Effective Session context")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Group Help")
            print("Group revision preserves the same durable Group identity.")
            print()
            pause_for_user()
            continue
        if navigation is NavigationChoice.BACK:
            return
        try:
            current = _latest(activity)
            values: dict[str, object] = {
                "class_id": current.class_id,
                "activity_id": current.activity_id,
                "group_id": selected.group_id,
                "expected_snapshot_revision": current.snapshot_revision,
            }
            change_label = ""
            if choice == "1":
                value = prompt_text(
                    "Edit Group",
                    "Label",
                    help_text="Change only the teacher-facing Group label.",
                    default=selected.label,
                )
                assert value is not None
                values["label"] = value
                change_label = "Label"
            elif choice == "2":
                values["description"] = prompt_text(
                    "Edit Group",
                    "Description",
                    help_text="Change or add a short Group description.",
                    default=detail.description,
                    optional=True,
                )
                change_label = "Description"
            elif choice == "3":
                live = show_group(
                    current.class_id, current.activity_id, selected.group_id
                ).summary
                if (
                    selected.snapshot_revision != current.snapshot_revision
                    or live.snapshot_revision != current.snapshot_revision
                    or live.status != selected.status
                ):
                    raise ConcordWorkflowConflictError(
                        "The Group changed since it was selected. Reopen the "
                        "Group and retry. No changes were saved."
                    )
                value = _choose_group_status(current, live)
                if value == live.status:
                    show_result(
                        "Group Result",
                        (
                            "No Group changes were needed.",
                            f"Group: {live.label}",
                            f"Status remains: {live.status}",
                            f"Snapshot: {current.snapshot_revision}",
                        ),
                    )
                    return
                values["status"] = value
                change_label = "Status"
            elif choice == "4":
                values["parent_group_id"] = _choose_parent_group(
                    current, selected.group_id
                )
                change_label = "Parent Group"
            elif choice == "5":
                values["effective_context"] = _choose_group_context(current)
                change_label = "Effective Session context"
            else:
                print(navigation_hint_with_help())
                pause_for_user()
                continue
            review_lines: tuple[str, ...] = (
                f"Group: {selected.label}",
                f"Change: {change_label}",
            )
            if choice == "3":
                review_lines += (
                    f"Class: {current.class_id}",
                    f"Activity: {current.title}",
                    f"Group ID: {selected.group_id}",
                    f"Current status: {selected.status}",
                    f"Requested status: {values['status']}",
                    f"Snapshot: {current.snapshot_revision}",
                    "No Group successor, Membership, evidence, Score, or Grade "
                    "is created by changing the status.",
                )
            actor = confirm_actor_write(
                "Edit Group",
                "UPDATE",
                review_lines,
                state=state,
                legacy_confirm=confirm_write,
            )
            if actor is None:
                return
            values["actor"] = actor
            result = update_group(
                UpdateGroupRequest(**values),  # type: ignore[arg-type]
                **standards_kwargs_for_activity(current),
            )
            result_lines: tuple[str, ...] = (
                (
                    "Group saved."
                    if not result.commit.no_op
                    else "No changes were needed."
                ),
                f"Group: {result.group_id}",
                f"Snapshot: {result.commit.snapshot_revision}",
            )
            if choice == "3":
                result_lines += (f"Status: {selected.status} -> {values['status']}",)
            show_result("Group Result", result_lines)
            return
        except CancelMenuAction:
            return
        except (ReturnToMainMenu, QuitPDS):
            raise
        except Exception as error:
            _handle_error(activity, "Group Error", error)
            return


def _list_members(activity: ActivitySummary) -> None:
    clear_screen()
    print_menu_header("Group Memberships")
    try:
        items = list_memberships(activity.class_id, activity.activity_id)
        groups = list_groups(activity.class_id, activity.activity_id)
    except ConcordWorkflowError as error:
        print(f"Memberships could not be loaded: {error}")
    else:
        if not items:
            print("No Memberships are available.")
        group_labels = {item.group_id: item.label for item in groups}
        labels = distinguish_equal_labels(
            tuple(
                f"{item.participant_display_label or 'Participant name unavailable'} "
                f"in {group_labels.get(item.group_id, 'Group not recorded')} "
                f"- {item.status.replace('_', ' ')}"
                for item in items
            ),
            noun="membership choice",
        )
        for label in labels:
            print(label)
    print()
    pause_for_user()


def _add_member(activity: ActivitySummary, state: MenuSessionContext) -> None:
    try:
        current = _latest(activity)
        groups = list_groups(current.class_id, current.activity_id)
        group = choose_group(groups, title="Choose a Group")
        sessions = list_sessions(current.class_id, current.activity_id)
        context = choose_effective_context(current.activity_id, sessions)
        root = resolve_workspace_root()
        students = choose_students(root, current.class_id)
        members = tuple(
            GroupMemberSpec(
                membership_id=f"membership-{uuid.uuid4().hex}",
                student_id=student.student_id,
                effective_context=context,
            )
            for student in students
        )
        actor = confirm_actor_write(
            "Add Group Members",
            "ADD",
            (
                f"Group: {group.label}",
                f"Students: {len(students)}",
                f"Sessions: {len(context.session_ids)}",
            ),
            state=state,
            legacy_confirm=confirm_write,
        )
        if actor is None:
            return
        result = add_memberships(
            AddMembershipsRequest(
                class_id=current.class_id,
                activity_id=current.activity_id,
                group_id=group.group_id,
                members=members,
                expected_snapshot_revision=current.snapshot_revision,
                actor=actor,
            ),
            **standards_kwargs_for_activity(current),
        )
        show_result(
            "Membership Result",
            (
                f"Memberships added: {len(result.membership_ids)}",
                f"Group: {group.label}",
                "Members are recorded in the selected Activity.",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except Exception as error:
        _handle_error(activity, "Membership Error", error)


def _end_member(activity: ActivitySummary, state: MenuSessionContext) -> None:
    try:
        current = _latest(activity)
        memberships = list_memberships(current.class_id, current.activity_id)
        active = tuple(
            item for item in memberships if item.status in {"planned", "active"}
        )
        if not active:
            show_result(
                "Membership Result",
                ("No planned or active Memberships are available to end.",),
            )
            return
        membership = choose_membership(active, title="End a Membership")
        if membership.snapshot_revision != current.snapshot_revision:
            raise ConcordWorkflowError(
                "The Membership selection is stale. Reopen this Activity and retry."
            )
        group_labels = {
            item.group_id: item.label
            for item in list_groups(current.class_id, current.activity_id)
        }
        participant = (
            membership.participant_display_label
            or membership.participant_reference.participant_id
        )
        group = group_labels.get(membership.group_id, membership.group_id)
        display = f"{participant} / Group: {group}"
        status = choose_assignment_end_status(
            current,
            record_kind="Membership",
            record_id=membership.membership_id,
            display_label=display,
            current_status=membership.status,
        )
        actor = confirm_actor_write(
            "End Membership",
            "END",
            assignment_end_review(
                current,
                record_kind="Membership",
                record_id=membership.membership_id,
                display_label=display,
                previous_status=membership.status,
                requested_status=status,
            ),
            state=state,
            legacy_confirm=confirm_write,
        )
        if actor is None:
            return
        result = end_membership(
            EndMembershipRequest(
                class_id=current.class_id,
                activity_id=current.activity_id,
                membership_id=membership.membership_id,
                expected_snapshot_revision=current.snapshot_revision,
                actor=actor,
                status=status,
            ),
            **standards_kwargs_for_activity(current),
        )
        show_result(
            "Membership Result",
            (
                "Membership ended; prior revisions retained.",
                f"Membership: {result.membership_id}",
                f"Status: {membership.status} -> {status}",
                f"Snapshot: {result.commit.snapshot_revision}",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except Exception as error:
        _handle_error(activity, "Membership Error", error)


def _reassign_member(activity: ActivitySummary, state: MenuSessionContext) -> None:
    try:
        current = _latest(activity)
        memberships = list_memberships(current.class_id, current.activity_id)
        active = tuple(
            item for item in memberships if item.status in {"planned", "active"}
        )
        membership = choose_membership(active, title="Reassign a Membership")
        groups = tuple(
            item
            for item in list_groups(current.class_id, current.activity_id)
            if item.group_id != membership.group_id
        )
        new_group = choose_group(groups, title="Choose the New Group")
        sessions = list_sessions(current.class_id, current.activity_id)
        context = choose_effective_context(current.activity_id, sessions)
        successor_id = f"membership-{uuid.uuid4().hex}"
        actor = confirm_actor_write(
            "Reassign Membership",
            "REASSIGN",
            (
                (
                    "Student: "
                    + (
                        membership.participant_display_label
                        or "Participant name unavailable"
                    )
                ),
                "From: previously assigned Group",
                f"To: {new_group.label}",
            ),
            state=state,
            legacy_confirm=confirm_write,
        )
        if actor is None:
            return
        reassign_membership(
            ReassignMembershipRequest(
                class_id=current.class_id,
                activity_id=current.activity_id,
                membership_id=membership.membership_id,
                successor_membership_id=successor_id,
                new_group_id=new_group.group_id,
                effective_context=context,
                expected_snapshot_revision=current.snapshot_revision,
                actor=actor,
            ),
            **standards_kwargs_for_activity(current),
        )
        show_result(
            "Membership Result",
            (
                "Membership reassigned.",
                f"New Group: {new_group.label}",
                "The preceding membership is retained in history.",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except Exception as error:
        _handle_error(activity, "Membership Error", error)


def launch_direct_group_menu(
    activity: ActivitySummary, state: MenuSessionContext
) -> None:
    """Manage canonical Activity-specific Groups and Memberships."""
    while True:
        clear_screen()
        print_menu_header(
            "Groups and Participants",
            context_line=activity_context_label(activity.title),
        )
        print("1. List Groups")
        print("2. Create a Group")
        print("3. Edit a Group")
        print("4. List Memberships")
        print("5. Add Members")
        print("6. End a Membership")
        print("7. Reassign a Membership")
        print("8. Saved class groupings")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header(
                "Group Help", context_line=activity_context_label(activity.title)
            )
            print(
                "Groups are Activity-specific; students remain Core roster identities."
            )
            print("Membership changes preserve earlier contextual history.")
            print()
            pause_for_user()
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            _list_groups(activity)
        elif choice == "2":
            _create_group(activity, state)
        elif choice == "3":
            _edit_group(activity, state)
        elif choice == "4":
            _list_members(activity)
        elif choice == "5":
            _add_member(activity, state)
        elif choice == "6":
            _end_member(activity, state)
        elif choice == "7":
            _reassign_member(activity, state)
        elif choice == "8":
            launch_saved_groupings_menu(activity, state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def launch_group_menu(activity: ActivitySummary, state: MenuSessionContext) -> None:
    """Choose planning proposals or direct canonical Group management."""
    while True:
        clear_screen()
        print_menu_header(
            "Groups and Participants",
            context_line=activity_context_label(activity.title),
        )
        print("1. Plan groups")
        print("2. Manage Groups and Memberships")
        print("3. Saved class groupings")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header(
                "Groups and Participants Help",
                context_line=activity_context_label(activity.title),
            )
            print("Plan groups creates or edits GroupPlan proposals.")
            print(
                "Manage Groups and Memberships edits canonical classroom "
                "Group state directly."
            )
            print(
                "A GroupPlan never becomes canonical Group state merely by "
                "preview or approval."
            )
            print()
            pause_for_user()
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            launch_group_plan_menu(activity, state)
        elif choice == "2":
            launch_direct_group_menu(activity, state)
        elif choice == "3":
            launch_saved_groupings_menu(activity, state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()
