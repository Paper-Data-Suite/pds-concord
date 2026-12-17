"""Teacher-facing Activity workflows and open-Activity navigation."""

from __future__ import annotations

from pathlib import Path

from pds_core.standards import StandardsLibrary
from pds_core.workspace import WorkspaceRootError

from concord.menu_actor_action import confirm_actor_write
from concord.menu_artifact import (
    launch_artifact_page_menu,
    launch_collect_work_menu,
    launch_review_work_menu,
)
from concord.menu_attention import (
    launch_activity_attention_details,
    launch_activity_attention_discovery,
    launch_activity_prelesson_readiness,
    print_activity_attention_summary,
)
from concord.menu_context import (
    CancelMenuAction,
    MenuSessionContext,
    new_menu_session,
)
from concord.menu_group import launch_group_menu
from concord.menu_guided_activity import (
    launch_classroom_materials_menu,
    launch_guided_activity_menu,
    launch_guided_continue_setup,
    launch_guided_setup_for_activity,
    launch_manage_saved_materials_menu,
)
from concord.menu_navigation import (
    ConcordMenuChoice,
    NavigationChoice,
    QuitPDS,
    ReturnToMainMenu,
    navigation_hint_with_help,
    parse_menu_navigation,
)
from concord.menu_notes import notes_boundary
from concord.menu_packet_generation import (
    launch_packet_generation_menu,
    launch_prepared_materials_menu,
)
from concord.menu_prompts import (
    choose_class,
    choose_focus_standards,
    choose_standards_profile,
    confirm_write,
    handle_write_error,
    load_menu_standards_library,
    prompt_text,
    select_one,
    show_partial_success,
    show_result,
    show_technical_details,
    slug_identifier,
)
from concord.menu_publication import (
    launch_publication_menu,
    launch_share_results_menu,
)
from concord.menu_responsibility import launch_responsibility_menu
from concord.menu_role import launch_role_menu
from concord.menu_scoring import (
    launch_assessment_setup_menu,
    launch_score_menu,
    launch_scoring_menu,
)
from concord.menu_session import launch_session_menu
from concord.menu_ui import (
    activity_context_label,
    clear_screen,
    page_count,
    page_items,
    pause_for_user,
    print_menu_header,
    print_navigation,
)
from concord.standards_display import (
    resolve_profile_display,
    resolve_standard_display,
)
from concord.storage_errors import (
    ConcordStorageError,
    ConcordStoragePartialSuccessError,
)
from concord.workflows import (
    ActivitySummary,
    ClassSummary,
    ConcordWorkflowError,
    CopyActivityRequest,
    CreateActivityContextRequest,
    PrepareActivityCopyRequest,
    PreparedActivityCopy,
    UpdateActivityRequest,
    copy_activity,
    create_activity_context,
    list_activities,
    list_available_classes,
    list_groups,
    list_memberships,
    list_responsibilities,
    list_roles,
    list_sessions,
    prepare_activity_copy,
    resolve_read_workspace_root,
    show_activity,
    update_activity,
)
from concord.workflows.activity import _load_activity_context
from concord.workflows.activity_attention import (
    _inspect_activity_attention_from_context,
    inspect_activity_attention,
)
from concord.workflows.activity_read import activity_summary_from_context
from concord.workflows.context import require_core_class
from concord.workflows.models import UNSET, OptionalTextUpdate, TextUpdate

_ACTIVITY_TYPES = ("socratic_seminar", "laboratory", "project")
_SCORING_ORIENTATIONS = (
    "evidence_only",
    "standards_based",
    "mixed",
    "local_criteria_only",
)


def _activity_help() -> None:
    clear_screen()
    print_menu_header("Activity Help")
    print("An Activity is the durable collaboration context for classroom work.")
    print("Every Activity has at least one Session.")
    print("Groups, Memberships, Roles, and Responsibilities stay contextual.")
    print("Assignment does not itself prove authorship, contribution, or performance.")
    print()
    pause_for_user()


def _selection_help() -> None:
    clear_screen()
    print_menu_header("Activity Selection Help")
    print("Choose the Activity you want to open.")
    print("Only compact identity and status information is shown here.")
    print("N/P change pages when more than ten Activities are available.")
    print()
    pause_for_user()


def _selection_hint(page_index: int, pages: int) -> str:
    commands: list[str] = []
    if page_index + 1 < pages:
        commands.append("N")
    if page_index > 0:
        commands.append("P")
    commands.extend(("H", "B", "M", "Q"))
    if len(commands) == 1:
        suffix = commands[0]
    elif len(commands) == 2:
        suffix = f"{commands[0]} or {commands[1]}"
    else:
        suffix = ", ".join(commands[:-1]) + f", or {commands[-1]}"
    return f"Please choose a listed option, {suffix}."


def _activity_technical_lines(summary: ActivitySummary) -> tuple[str, ...]:
    return (
        f"Activity: {summary.title}",
        f"Class: {summary.class_id}",
        f"Activity ID: {summary.activity_id}",
        f"Snapshot: {summary.snapshot_revision}",
    )


def _print_summary(activity: ActivitySummary) -> None:
    try:
        detail = show_activity(activity.class_id, activity.activity_id)
    except ConcordWorkflowError:
        show_result(
            "Activity Summary",
            ("Activity could not be loaded safely. Reopen the Activity.",),
        )
        return

    summary = detail.summary
    feedback = ""
    while True:
        clear_screen()
        print_menu_header(
            "Activity Summary", context_line=activity_context_label(summary.title)
        )
        print(f"Class: {summary.class_id}")
        print(f"Activity ID: {summary.activity_id}")
        print(f"Status: {summary.status}")
        print(f"Type: {detail.activity_type}")
        print(f"Scoring: {summary.scoring_orientation}")
        print(f"Sessions: {summary.session_count}")
        print(f"Groups: {summary.group_count}")
        if detail.description:
            print(f"Description: {detail.description}")
        if detail.focus_standard_ids:
            print(f"Focus Standards: {len(detail.focus_standard_ids)}")
        print()
        if feedback:
            print(feedback)
            feedback = ""
        print("T. Technical Details (read-only)")
        print("Press Enter or B to return.")
        print_navigation(help=False)
        print()
        raw = input("Select an option: ").strip()
        navigation = parse_menu_navigation(raw, allow_help=False)
        if navigation is NavigationChoice.BACK or not raw:
            return
        if raw.casefold() == "t":
            show_technical_details(
                "Activity Summary - Technical Details",
                _activity_technical_lines(summary),
            )
            continue
        feedback = "Use Enter, T, B, M or Q."


def _read_context_counts(activity: ActivitySummary) -> None:
    clear_screen()
    print_menu_header("Collaboration Context")
    try:
        sessions = list_sessions(activity.class_id, activity.activity_id)
        groups = list_groups(activity.class_id, activity.activity_id)
        memberships = list_memberships(activity.class_id, activity.activity_id)
        roles = list_roles(activity.class_id, activity.activity_id)
        responsibilities = list_responsibilities(
            activity.class_id, activity.activity_id
        )
    except ConcordWorkflowError as error:
        print(f"Context could not be loaded: {error}")
    else:
        print(f"Sessions: {len(sessions)}")
        print(f"Groups: {len(groups)}")
        print(f"Memberships: {len(memberships)}")
        print(f"Roles: {len(roles)}")
        print(f"Responsibilities: {len(responsibilities)}")
    print()
    pause_for_user()


def _choose_activity_type() -> str:
    builtins = tuple(_ACTIVITY_TYPES)
    labels = tuple(item.replace("_", " ").title() for item in builtins)
    while True:
        clear_screen()
        print_menu_header("Activity Type")
        for index, label in enumerate(labels, start=1):
            print(f"{index}. {label}")
        print("4. Custom namespaced type")
        print_navigation()
        print()
        raw = input("Select an option: ").strip()
        navigation = parse_menu_navigation(raw)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Activity Type Help")
            print("Choose a built-in type or enter a valid namespaced extension key.")
            print()
            pause_for_user()
            continue
        if navigation is NavigationChoice.BACK:
            raise CancelMenuAction
        if raw.isdigit():
            index = int(raw)
            if 1 <= index <= len(builtins):
                return builtins[index - 1]
            if index == 4:
                custom = prompt_text(
                    "Custom Activity Type",
                    "Activity type",
                    help_text="Enter a valid namespace-qualified Activity type key.",
                )
                assert custom is not None
                return custom
        print(navigation_hint_with_help())
        pause_for_user()


def _choose_scoring_orientation() -> str:
    labels = (
        "Evidence only - collect collaboration evidence without Scores",
        "Standards based - use Core Focus Standards",
        "Mixed - standards plus local criteria later",
        "Local criteria only - no Core standards required",
    )
    return select_one(
        "Scoring Orientation",
        _SCORING_ORIENTATIONS,
        labels,
        help_text=(
            "Scoring orientation controls what kinds of later Concord scoring "
            "records may be added. Concord does not calculate Grades."
        ),
    )


_ACTIVITY_STATUS_CHOICES = (
    "draft",
    "configured",
    "active",
    "completed",
    "cancelled",
    "archived",
)
_ACTIVITY_STATUS_EXPLANATIONS = (
    "Draft - still being planned; not yet declared ready",
    "Configured - teacher declares setup ready; packets need not be returned",
    "Active - teacher marks classroom work as underway",
    "Completed - teacher marks the Activity complete; no Scores are created",
    "Cancelled - teacher explicitly ends the planned Activity",
    "Archived - teacher marks the Activity archived; history is retained",
)


def _choose_activity_status(current: ActivitySummary) -> str:
    """Choose a native Activity status; no new lifecycle graph is invented."""
    labels = tuple(
        f"{description}{' [current]' if value == current.status else ''}"
        for value, description in zip(
            _ACTIVITY_STATUS_CHOICES, _ACTIVITY_STATUS_EXPLANATIONS, strict=True
        )
    )
    return select_one(
        "Edit Activity Status",
        _ACTIVITY_STATUS_CHOICES,
        labels,
        help_text=(
            "These are exact Concord Activity statuses, not a new transition "
            "policy. Configured is a teacher decision: preparing packets or "
            "GroupPlans does not change the Activity lifecycle. Status alone "
            "never proves returned evidence, Scores, Grades, or publication."
        ),
        technical_details=_activity_technical_lines(current),
        intro_lines=(
            f"Activity: {current.title}",
            f"Class: {current.class_id}",
            f"Activity ID: {current.activity_id}",
            f"Current status: {current.status}",
        ),
    )


def _standards_selection(
    orientation: str,
    *,
    workspace_root: Path | None = None,
) -> tuple[StandardsLibrary | None, str | None, tuple[str, ...]]:
    if orientation not in {"standards_based", "mixed"}:
        return None, None, ()
    library = (
        load_menu_standards_library(workspace_root)
        if workspace_root is not None
        else load_menu_standards_library()
    )
    if library is None:
        raise ConcordWorkflowError(
            "A Core standards library is required for this scoring orientation."
        )
    profile = choose_standards_profile(library)
    standards = choose_focus_standards(library, profile)
    return library, profile.profile_id, standards


def _create_activity(state: MenuSessionContext) -> None:
    try:
        root = resolve_read_workspace_root()
        classes: tuple[ClassSummary, ...]
        if root is None:
            # Workspace mutation is allowed here; class creation remains Core-owned.
            classes = ()
        else:
            classes = list_available_classes(root)
        if not classes:
            show_result(
                "Create an Activity",
                (
                    "No classes are available yet.",
                    "Create or import the class and roster through Paper Data Suite,",
                    "then return here.",
                ),
            )
            return
        selected_class = choose_class(classes)
        title = prompt_text(
            "Create an Activity",
            "Title",
            help_text="Use the teacher-facing Activity title.",
        )
        assert title is not None
        activity_id = prompt_text(
            "Create an Activity",
            "Activity ID",
            help_text="The durable Activity ID may be edited before creation.",
            default=slug_identifier(title, "activity"),
        )
        assert activity_id is not None
        activity_type = _choose_activity_type()
        orientation = _choose_scoring_orientation()
        library, profile_id, focus_ids = _standards_selection(orientation)
        description = prompt_text(
            "Create an Activity",
            "Description",
            help_text="Optional short description of the Activity.",
            optional=True,
        )
        session_id = prompt_text(
            "First Session",
            "Session ID",
            help_text="Every Activity is created atomically with its first Session.",
            default=slug_identifier(f"{activity_id}-session-1", "session-1"),
        )
        assert session_id is not None
        session_label = prompt_text(
            "First Session",
            "Session label",
            help_text="Optional teacher-facing label for the first Session.",
            optional=True,
        )
        review = [
            f"Class: {selected_class.class_id}",
            f"Activity: {title}",
            f"Activity ID: {activity_id}",
            f"Type: {activity_type}",
            f"Scoring: {orientation}",
            f"First Session: {session_label or session_id}",
        ]
        if focus_ids:
            review.append(f"Focus Standards: {len(focus_ids)}")
        actor = confirm_actor_write(
            "Create an Activity",
            "CREATE",
            tuple(review),
            state=state,
            legacy_confirm=confirm_write,
        )
        if actor is None:
            return
        result = create_activity_context(
            CreateActivityContextRequest(
                class_id=selected_class.class_id,
                activity_id=activity_id,
                title=title,
                activity_type=activity_type,
                scoring_orientation=orientation,
                session_id=session_id,
                actor=actor,
                description=description,
                standards_profile_id=profile_id,
                focus_standard_ids=focus_ids,
                session_label=session_label,
            ),
            standards_library=library,
        )
        lines = []
        if result.commit.workspace_created:
            lines.append("Created the Paper Data Suite workspace.")
        lines.extend(
            (
                "Activity created.",
                f"Activity: {result.activity_id}",
                f"First Session: {result.first_session_id}",
                f"Snapshot: {result.commit.snapshot_revision}",
            )
        )
        show_result("Activity Result", tuple(lines))
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except ConcordStoragePartialSuccessError as error:
        show_partial_success(error)
    except Exception as error:
        show_result("Activity Error", (str(error),))


def _copy_title(source_title: str) -> TextUpdate:
    while True:
        clear_screen()
        print_menu_header("Copy Activity Title")
        print(f"Source: {source_title}")
        print()
        print("1. Keep source title")
        print("2. Replace title")
        print_navigation()
        print()
        raw = input("Select an option: ").strip()
        navigation = parse_menu_navigation(raw)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Copy Activity Title Help")
            print("Keep the source title as a reviewed copied value, or replace it.")
            print("Either choice affects only the new Activity.")
            print()
            pause_for_user()
            continue
        if navigation is NavigationChoice.BACK:
            raise CancelMenuAction
        if raw == "1":
            return UNSET
        if raw == "2":
            replacement = prompt_text(
                "Copy Activity Title",
                "New title",
                help_text=(
                    "Enter the starting teacher-facing title for the new Activity."
                ),
            )
            assert replacement is not None
            return replacement
        print(navigation_hint_with_help())
        pause_for_user()


def _copy_description(source_description: str | None) -> OptionalTextUpdate:
    while True:
        clear_screen()
        print_menu_header("Copy Activity Description")
        source_label = source_description if source_description is not None else "-"
        print(f"Source: {source_label}")
        print()
        print("1. Keep source description")
        print("2. Replace description")
        print("3. Clear description")
        print_navigation()
        print()
        raw = input("Select an option: ").strip()
        navigation = parse_menu_navigation(raw)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Copy Activity Description Help")
            print("Choose whether the new Activity starts with the source description,")
            print("a replacement, or no description. The source is never changed.")
            print()
            pause_for_user()
            continue
        if navigation is NavigationChoice.BACK:
            raise CancelMenuAction
        if raw == "1":
            return UNSET
        if raw == "2":
            replacement = prompt_text(
                "Copy Activity Description",
                "New description",
                help_text="Enter the starting description for the new Activity.",
            )
            assert replacement is not None
            return replacement
        if raw == "3":
            return None
        print(navigation_hint_with_help())
        pause_for_user()


def _copy_review_lines(
    prepared: PreparedActivityCopy,
    *,
    standards_library: StandardsLibrary | None = None,
) -> tuple[str, ...]:
    privacy = (
        prepared.privacy_policy.classification
        if prepared.privacy_policy is not None
        else "none"
    )
    description = prepared.description if prepared.description is not None else "-"
    lines = [
        f"Source: {prepared.source_class_id}/{prepared.source_activity_id}",
        f"Source status (not copied): {prepared.source_status}",
        f"Target: {prepared.target_class_id}/{prepared.target_activity_id}",
        f"Title: {prepared.title}",
        f"Description: {description}",
        f"Type / scoring: {prepared.activity_type} / {prepared.scoring_orientation}",
        f"Target privacy: {privacy}",
        f"First Session: {prepared.first_session_label or prepared.first_session_id}",
    ]
    if prepared.standards_profile_id is not None:
        profile = resolve_profile_display(
            prepared.standards_profile_id,
            standards_library,
        )
        lines.append(f"Standards profile: {profile.label}")
        lines.append("Focus Standards (ordered):")
        lines.extend(
            (
                f"  {index}. "
                f"{resolve_standard_display(standard_id, standards_library).label}"
            )
            for index, standard_id in enumerate(
                prepared.focus_standard_ids,
                start=1,
            )
        )
    for diagnostic in prepared.diagnostics:
        lines.append(f"Notice: {diagnostic.message}")
    lines.extend(
        (
            "NOT COPIED: source Sessions/Groups/Memberships/GroupPlans/signals/roles",
            "NOT COPIED: Packets/Artifacts/routes/scans/evidence/reviews/moderation",
            "NOT COPIED: Criterion Sets/Scales/Scores/publications/history/provenance",
            f"Review digest: {prepared.review_digest}",
        )
    )
    return tuple(lines)


def _confirm_copy(lines: tuple[str, ...]) -> bool:
    while True:
        clear_screen()
        print_menu_header("Copy an Activity")
        for line in lines:
            print(line)
        print()
        print(
            "Type COPY exactly to create the independent Activity, or Enter to cancel."
        )
        print_navigation()
        print()
        raw = input("Confirmation: ").strip()
        navigation = parse_menu_navigation(raw)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Copy an Activity Help")
            print("COPY creates a new draft Activity and one fresh planned Session.")
            print("It does not clone prior classroom state or history.")
            print()
            pause_for_user()
            continue
        if navigation is NavigationChoice.BACK or not raw:
            return False
        if raw == "COPY":
            return True
        print("Type uppercase COPY exactly, or use H, B, M, or Q.")
        pause_for_user()


def _copy_activity(state: MenuSessionContext) -> None:
    try:
        root = resolve_read_workspace_root()
        if root is None:
            show_result(
                "Copy an Activity",
                ("The Paper Data Suite workspace does not exist yet.",),
            )
            return
        classes = list_available_classes(root)
        activities = list_activities(workspace_root=root)
        if not classes or not activities:
            show_result(
                "Copy an Activity",
                ("An existing Core class and source Concord Activity are required.",),
            )
            return
        source = select_one(
            "Copy Source Activity",
            activities,
            tuple(
                f"{item.title} ({item.class_id} / {item.activity_id}) - {item.status}"
                for item in activities
            ),
            help_text=(
                "Choose the exact canonical Activity whose configuration "
                "starts the copy."
            ),
        )
        detail = show_activity(source.class_id, source.activity_id, workspace_root=root)
        target_class = choose_class(classes)
        target_id = prompt_text(
            "Copy an Activity",
            "New Activity ID",
            help_text="Choose a fresh class-qualified Activity ID for the target.",
            default=slug_identifier(f"{source.activity_id}-copy", "activity-copy"),
        )
        assert target_id is not None
        title = _copy_title(detail.summary.title)
        description = _copy_description(detail.description)
        session_id = prompt_text(
            "Copy an Activity",
            "First Session ID",
            help_text="The copied Activity receives one fresh planned Session.",
            default=slug_identifier(f"{target_id}-session-1", "session-1"),
        )
        assert session_id is not None
        session_label = prompt_text(
            "Copy an Activity",
            "First Session label",
            help_text="Optional target-only label; no source Session label is copied.",
            optional=True,
        )
        library = load_menu_standards_library()
        prepare_request = PrepareActivityCopyRequest(
            source_class_id=source.class_id,
            source_activity_id=source.activity_id,
            target_class_id=target_class.class_id,
            target_activity_id=target_id,
            first_session_id=session_id,
            title=title,
            description=description,
            first_session_label=session_label,
        )
        prepared = prepare_activity_copy(
            prepare_request,
            workspace_root=root,
            standards_library=library,
        )
        actor = confirm_actor_write(
            "Copy an Activity",
            "COPY",
            _copy_review_lines(prepared, standards_library=library),
            state=state,
            legacy_confirm=lambda _title, _expected, lines: _confirm_copy(tuple(lines)),
        )
        if actor is None:
            return
        result = copy_activity(
            CopyActivityRequest(
                source_class_id=prepare_request.source_class_id,
                source_activity_id=prepare_request.source_activity_id,
                target_class_id=prepare_request.target_class_id,
                target_activity_id=prepare_request.target_activity_id,
                first_session_id=prepare_request.first_session_id,
                actor=actor,
                review_digest=prepared.review_digest,
                title=prepare_request.title,
                description=prepare_request.description,
                first_session_label=prepare_request.first_session_label,
            ),
            workspace_root=root,
            standards_library=library,
        )
        show_result(
            "Activity Copy Result",
            (
                "Independent draft Activity created.",
                f"Activity: {result.activity_id}",
                f"First Session: {result.first_session_id}",
                f"Snapshot: {result.commit.snapshot_revision}",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except ConcordStoragePartialSuccessError as error:
        show_partial_success(error)
    except Exception as error:
        show_result("Activity Copy Error", (str(error),))


def _update_activity_field(
    activity: ActivitySummary,
    state: MenuSessionContext,
    field: str,
) -> None:
    root: Path | None = None
    try:
        root = resolve_read_workspace_root()
        if root is None:
            raise ConcordWorkflowError(
                "The Activity workspace is unavailable. No Activity was updated."
            )
        detail = show_activity(
            activity.class_id, activity.activity_id, workspace_root=root
        )
        current = detail.summary
        values: dict[str, object] = {
            "class_id": current.class_id,
            "activity_id": current.activity_id,
            "expected_snapshot_revision": current.snapshot_revision,
        }
        library: StandardsLibrary | None = None
        change = field.replace("_", " ").title()
        if field == "title":
            value = prompt_text(
                "Edit Activity",
                "Title",
                help_text="Change only the teacher-facing Activity title.",
                default=current.title,
            )
            assert value is not None
            values["title"] = value
        elif field == "description":
            values["description"] = prompt_text(
                "Edit Activity",
                "Description",
                help_text="Change or add the short Activity description.",
                default=detail.description,
                optional=True,
            )
        elif field == "status":
            value = _choose_activity_status(current)
            if value == current.status:
                show_result(
                    "Activity Result",
                    (
                        "No changes were needed.",
                        f"Activity: {current.activity_id}",
                        f"Status remains: {current.status}",
                        f"Snapshot: {current.snapshot_revision}",
                    ),
                )
                return
            values["status"] = value
        elif field == "activity_type":
            values["activity_type"] = _choose_activity_type()
        elif field == "scoring_orientation":
            orientation = _choose_scoring_orientation()
            library, profile_id, focus_ids = _standards_selection(
                orientation, workspace_root=root
            )
            values["scoring_orientation"] = orientation
            values["standards_profile_id"] = profile_id
            values["focus_standard_ids"] = focus_ids
        else:
            raise ConcordWorkflowError(f"Unsupported Activity edit field: {field}")
        review_lines = [
            f"Activity: {current.title} ({current.activity_id})",
            f"Class: {current.class_id}",
            f"Snapshot: {current.snapshot_revision}",
            f"Change: {change}",
        ]
        if field == "status":
            review_lines.extend(
                (
                    f"Current status: {current.status}",
                    f"Requested status: {values['status']}",
                    "No packets, returned evidence, Scores, Grades, or "
                    "publications are created by this status change.",
                )
            )
        actor = confirm_actor_write(
            "Edit Activity",
            "UPDATE",
            tuple(review_lines),
            state=state,
            legacy_confirm=confirm_write,
        )
        if actor is None:
            return
        values["actor"] = actor
        # The Activity's orientation is not the whole standards contract:
        # historical standard-backed Criteria or Scores still need Core authority.
        # Read the *verified structural* snapshot after confirmation. The
        # canonical mutator remains responsible for its own CAS/write guards.
        context = _load_activity_context(
            current.class_id, current.activity_id, workspace_root=root
        )
        if context.root.resolve(strict=True) != root.resolve(strict=True):
            raise ConcordWorkflowError(
                "The Activity workspace changed while verifying this edit. "
                "Reopen it and retry. No Activity was updated."
            )
        if context.snapshot_revision != current.snapshot_revision:
            raise ConcordWorkflowError(
                "This Activity changed before the edit was saved. "
                "Reopen it and retry. No Activity was updated."
            )
        history_uses_standards = any(
            item.criterion_kind == "standard_backed" for item in context.graph.criteria
        ) or any(
            item.score_kind == "standard_backed" for item in context.graph.score_records
        )
        needs_standards = (
            current.scoring_orientation in {"standards_based", "mixed"}
            or values.get("scoring_orientation") in {"standards_based", "mixed"}
            or history_uses_standards
        )
        if needs_standards:
            # The library is loaded from the SAME workspace that supplied the
            # verified structural snapshot, never guessed from cached labels.
            library = load_menu_standards_library(root)
            if library is None:
                raise ConcordWorkflowError(
                    "The current Activity requires the Core Standards Library. "
                    "Restore it in the current workspace and retry. "
                    "No Activity was updated."
                )
        result = update_activity(
            UpdateActivityRequest(**values),  # type: ignore[arg-type]
            workspace_root=root,
            standards_library=library,
        )
        receipt_lines = [
            "No changes were needed." if result.commit.no_op else "Activity saved.",
            f"Activity: {result.activity_id}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ]
        if field == "status":
            receipt_lines.append(f"Status: {current.status} -> {values['status']}")
        show_result("Activity Result", tuple(receipt_lines))
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS):
        raise
    except Exception as error:
        handle_write_error(
            error,
            reload=lambda: show_activity(
                activity.class_id, activity.activity_id, workspace_root=root
            ),
            error_title="Activity Error",
        )


def _edit_activity(activity: ActivitySummary, state: MenuSessionContext) -> None:
    while True:
        clear_screen()
        print_menu_header(
            "Edit Activity", context_line=activity_context_label(activity.title)
        )
        print("1. Title")
        print("2. Description")
        print("3. Status")
        print("4. Activity type")
        print("5. Scoring orientation / Focus Standards")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _activity_help()
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            _update_activity_field(activity, state, "title")
            return
        elif choice == "2":
            _update_activity_field(activity, state, "description")
            return
        elif choice == "3":
            _update_activity_field(activity, state, "status")
            return
        elif choice == "4":
            _update_activity_field(activity, state, "activity_type")
            return
        elif choice == "5":
            _update_activity_field(activity, state, "scoring_orientation")
            return
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def _task_help(
    title: str, lines: tuple[str, ...], *, context_line: str | None = None
) -> None:
    clear_screen()
    print_menu_header(f"{title} Help", context_line=context_line)
    for line in lines:
        print(line)
    print()
    pause_for_user()


def _task_header(title: str, activity: ActivitySummary) -> None:
    clear_screen()
    print_menu_header(title, context_line=activity_context_label(activity.title))


def _launch_roles_and_responsibilities_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        _task_header("Roles and Responsibilities", activity)
        print("1. Who has which role?")
        print("2. What does each person need to do?")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _task_help(
                "Roles and Responsibilities",
                (
                    "Roles describe who is serving in a classroom role.",
                    "Responsibilities describe what someone is expected to do.",
                ),
                context_line=activity_context_label(activity.title),
            )
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            launch_role_menu(activity, state)
        elif choice == "2":
            launch_responsibility_menu(activity, state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def launch_plan_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Open the teacher-facing planning area for one Activity."""
    while True:
        _task_header("Plan", activity)
        print("1. Continue classroom setup")
        print("2. Sessions")
        print("3. Student groups")
        print("4. Roles and responsibilities")
        print("5. Assessment setup")
        print("6. Edit Activity")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _task_help(
                "Plan",
                (
                    "Plan how this Activity will work.",
                    "Set up sessions, student groups, classroom roles,",
                    "responsibilities, and assessment before recording Scores.",
                ),
                context_line=activity_context_label(activity.title),
            )
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            launch_guided_setup_for_activity(activity, state)
        elif choice == "2":
            launch_session_menu(activity, state)
        elif choice == "3":
            launch_group_menu(activity, state)
        elif choice == "4":
            _launch_roles_and_responsibilities_menu(activity, state)
        elif choice == "5":
            launch_assessment_setup_menu(activity, state)
        elif choice == "6":
            _edit_activity(activity, state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def launch_prepare_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Open the teacher-facing classroom-material preparation area."""
    while True:
        _task_header("Prepare", activity)
        print("1. Prepare classroom materials")
        print("2. View prepared materials")
        print("3. Manage saved materials")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _task_help(
                "Prepare",
                (
                    "Choose and prepare printable classroom materials.",
                    "View what is ready without exposing routing or storage details.",
                    "Manage reusable Packets and Templates when needed.",
                ),
                context_line=activity_context_label(activity.title),
            )
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            launch_classroom_materials_menu(activity, state)
        elif choice == "2":
            launch_prepared_materials_menu(activity, state)
        elif choice == "3":
            launch_manage_saved_materials_menu(state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def launch_collect_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Open the teacher-facing returned-work collection area."""
    launch_collect_work_menu(activity, state)


def launch_review_task_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Open the teacher-facing evidence Review area."""
    launch_review_work_menu(activity, state)


def launch_score_task_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Open the teacher-facing Score area."""
    launch_score_menu(activity, state)


def launch_share_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Open the teacher-facing sharing area."""
    launch_share_results_menu(activity, state)


def launch_activity_attention_action(
    activity: ActivitySummary,
    state: MenuSessionContext,
    action_id: str,
) -> None:
    """Route one stable Concord attention action into an existing #66 task."""
    if action_id == "open_activity_plan":
        launch_plan_menu(activity, state)
    elif action_id == "open_activity_prepare":
        launch_prepare_menu(activity, state)
    elif action_id == "open_activity_collect":
        launch_collect_menu(activity, state)
    elif action_id == "open_activity_review":
        launch_review_task_menu(activity, state)
    elif action_id == "open_activity_score":
        launch_score_task_menu(activity, state)
    elif action_id == "open_activity_share":
        launch_share_menu(activity, state)
    else:
        raise ConcordWorkflowError(f"Unsupported Concord attention action: {action_id}")


def launch_advanced_open_activity_tools_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Preserve the pre-#66 exact opened-Activity tools."""
    while True:
        refreshed = False
        try:
            activity = show_activity(activity.class_id, activity.activity_id).summary
            refreshed = True
        except ConcordWorkflowError:
            pass
        clear_screen()
        print_menu_header(
            "Advanced Activity Tools",
            context_line=activity_context_label(activity.title),
        )
        if not refreshed:
            print("Activity context could not be refreshed; selection is unverified.")
        print(f"Class: {activity.class_id}")
        print(f"Status: {activity.status}")
        print()
        print("1. View Activity summary")
        print("2. View collaboration counts")
        print("3. Sessions")
        print("4. Groups and participants")
        print("5. Roles")
        print("6. Responsibilities")
        print("7. Artifact Pages")
        print("8. Scoring")
        print("9. Publication")
        print("10. Edit Activity")
        print("11. Prepare / Generate Packet")
        print("12. Continue Classroom Setup")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _activity_help()
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            _print_summary(activity)
        elif choice == "2":
            _read_context_counts(activity)
        elif choice == "3":
            launch_session_menu(activity, state)
        elif choice == "4":
            launch_group_menu(activity, state)
        elif choice == "5":
            launch_role_menu(activity, state)
        elif choice == "6":
            launch_responsibility_menu(activity, state)
        elif choice == "7":
            launch_artifact_page_menu(activity, state)
        elif choice == "8":
            launch_scoring_menu(activity, state)
        elif choice == "9":
            launch_publication_menu(activity, state)
        elif choice == "10":
            _edit_activity(activity, state)
        elif choice == "11":
            launch_packet_generation_menu(activity, state)
        elif choice == "12":
            launch_guided_setup_for_activity(activity, state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def launch_activity_context_menu(
    activity: ActivitySummary,
    state: MenuSessionContext | None = None,
) -> None:
    """Open one Activity around teacher tasks instead of record families."""
    session_state = new_menu_session() if state is None else state
    while True:
        read_context = None
        refreshed = False
        try:
            read_context = _load_activity_context(
                activity.class_id,
                activity.activity_id,
            )
            activity = activity_summary_from_context(read_context)
            refreshed = True
        except ConcordWorkflowError:
            pass
        clear_screen()
        context_line = activity_context_label(activity.title)
        print_menu_header("Activity Tasks", context_line=context_line)
        if not refreshed:
            print("Activity context could not be refreshed; selection is unverified.")
            print()
        try:
            if read_context is None:
                loaded_attention = inspect_activity_attention(
                    activity.class_id,
                    activity.activity_id,
                )
            else:
                loaded_attention = _inspect_activity_attention_from_context(
                    read_context
                )
        except Exception:
            attention = None
            print("Attention: unavailable")
            print()
        else:
            attention = loaded_attention
            print_activity_attention_summary(loaded_attention)
        print("1. Plan")
        print("2. Prepare")
        print("3. Collect")
        print("4. Review")
        print("5. Score")
        print("6. Share")
        print("7. Advanced Activity tools")
        print("R. Before class - lesson readiness (read-only)")
        print("D. All attention categories (read-only)")
        if attention is not None and attention.next_item is not None:
            print("A. Open next action")
        notes = notes_boundary() if refreshed and read_context is not None else None
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        if (
            notes is not None
            and read_context is not None
            and notes.handle(
                choice,
                session_state,
                expected_root=read_context.root,
                class_id=activity.class_id,
                activity_id=activity.activity_id,
            )
        ):
            # No pending student, Score, roster or Standards selection exists
            # here. Reload the exact Activity and class; downstream actions
            # must acquire their own current authority and reviewed state.
            try:
                current = _load_activity_context(
                    activity.class_id, activity.activity_id
                )
                if current.root != read_context.root:
                    raise ConcordWorkflowError("Workspace changed.")
                require_core_class(current.root, activity.class_id)
                activity = activity_summary_from_context(current)
            except (ConcordWorkflowError, ConcordStorageError, WorkspaceRootError):
                show_result(
                    "Activity Context",
                    ("Activity context is no longer available. Reopen the Activity.",),
                )
                return
            continue
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _task_help(
                "Activity",
                (
                    "Plan how the Activity will work.",
                    "Prepare classroom materials.",
                    "Collect returned work.",
                    "Review evidence and moderation.",
                    "Score teacher-approved judgments.",
                    "Share results deliberately.",
                    "Advanced tools preserve exact record-level operations.",
                ),
                context_line=(
                    context_line if refreshed else "Activity context unverified"
                ),
            )
        elif navigation is NavigationChoice.BACK:
            return
        elif choice.casefold() == "r":
            launch_activity_prelesson_readiness(read_context)
        elif choice.casefold() == "d":
            launch_activity_attention_details(attention)
        elif (
            choice.casefold() == "a"
            and attention is not None
            and attention.next_item is not None
        ):
            launch_activity_attention_action(
                activity,
                session_state,
                attention.next_item.action_id,
            )
        elif choice == "1":
            launch_plan_menu(activity, session_state)
        elif choice == "2":
            launch_prepare_menu(activity, session_state)
        elif choice == "3":
            launch_collect_menu(activity, session_state)
        elif choice == "4":
            launch_review_task_menu(activity, session_state)
        elif choice == "5":
            launch_score_task_menu(activity, session_state)
        elif choice == "6":
            launch_share_menu(activity, session_state)
        elif choice == "7":
            launch_advanced_open_activity_tools_menu(activity, session_state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def _openable_after_storage_failure(
    root: Path, classes: tuple[ClassSummary, ...],
) -> tuple[tuple[ActivitySummary, ...], tuple[str, ...]]:
    """Isolate unreadable Activities for this picker only; report every omission."""
    from concord.menu_recovery import _existing_work

    available: list[ActivitySummary] = []
    unavailable: list[str] = []
    for classroom in classes:
        for work in _existing_work(root, classroom.class_id):
            try:
                available.append(show_activity(
                    work.class_id, work.work_id, workspace_root=root,
                ).summary)
            except (ConcordStorageError, ConcordWorkflowError):
                unavailable.append(f"{work.class_id} / {work.work_id}")
    return tuple(available), tuple(unavailable)


def select_activity() -> ActivitySummary | None:
    """Select one Activity from a paginated compact list."""
    unavailable: tuple[str, ...] = ()
    try:
        root = resolve_read_workspace_root()
        classes: tuple[ClassSummary, ...]
        if root is None:
            clear_screen()
            print_menu_header("Open an Activity")
            print("The Paper Data Suite workspace does not exist yet.")
            print()
            pause_for_user()
            return None
        classes = list_available_classes(root)
        if not classes:
            clear_screen()
            print_menu_header("Open an Activity")
            print("No classes are available yet.")
            print()
            print("Create or import the class and roster through Paper Data Suite,")
            print("then return here.")
            print()
            pause_for_user()
            return None
        try:
            activities = list_activities(workspace_root=root)
        except (ConcordStorageError, ConcordWorkflowError):
            activities, unavailable = _openable_after_storage_failure(root, classes)
    except (ConcordStorageError, ConcordWorkflowError, WorkspaceRootError) as error:
        clear_screen()
        print_menu_header("Open an Activity")
        print(f"Activities could not be loaded: {error}")
        print()
        pause_for_user()
        return None
    if not activities:
        clear_screen()
        print_menu_header("Open an Activity")
        print("No Concord Activities are available yet.")
        if unavailable:
            print("Unavailable Activities (use Storage Recovery):")
            for item in unavailable:
                print(f"  {item}")
        print()
        pause_for_user()
        return None

    page_index = 0
    while True:
        clear_screen()
        print_menu_header("Open an Activity")
        if unavailable:
            print("Unavailable Activities (use Storage Recovery):")
            for item in unavailable:
                print(f"  {item}")
            print()
        page = page_items(activities, page_index)
        for index, activity in enumerate(page, start=1):
            print(
                f"{index}. {activity.title} "
                f"({activity.class_id} / {activity.activity_id}) - {activity.status}"
            )
        pages = page_count(len(activities))
        if pages > 1:
            print()
            print(f"Page {page_index + 1} of {pages}")
            if page_index + 1 < pages:
                print("N. Next page")
            if page_index > 0:
                print("P. Previous page")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _selection_help()
            continue
        if navigation is NavigationChoice.BACK:
            return None
        normalized = choice.casefold()
        if normalized == "n" and page_index + 1 < pages:
            page_index += 1
            continue
        if normalized == "p" and page_index > 0:
            page_index -= 1
            continue
        if choice.isdigit():
            selected = int(choice)
            if 1 <= selected <= len(page):
                return page[selected - 1]
        print(_selection_hint(page_index, pages))
        pause_for_user()


def launch_advanced_activity_tools_menu(
    state: MenuSessionContext | None = None,
) -> None:
    """Run Activity creation, listing, and open-Activity workflows."""
    session_state = new_menu_session() if state is None else state
    while True:
        clear_screen()
        print_menu_header("Activity Management")
        print("1. Create an Activity")
        print("2. Copy an Activity")
        print("3. List Activities")
        print("4. Open an Activity")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            _activity_help()
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            _create_activity(session_state)
        elif choice == "2":
            _copy_activity(session_state)
        elif choice == "3":
            activity = select_activity()
            if activity is not None:
                _print_summary(activity)
        elif choice == "4":
            activity = select_activity()
            if activity is not None:
                launch_activity_context_menu(activity, session_state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def launch_activity_management_menu(
    state: MenuSessionContext | None = None,
) -> None:
    """Offer the guided teacher path before exact Activity tools."""
    session_state = new_menu_session() if state is None else state
    while True:
        clear_screen()
        print_menu_header("Activity Management")
        print("1. Create Classroom Activity")
        print("2. Continue setup for an Activity")
        print("3. Advanced Activity tools")
        print("A. Attention needed")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            clear_screen()
            print_menu_header("Classroom Activity Help")
            print("Create Classroom Activity guides the normal setup path.")
            print("Continue setup resumes from the Activity's current saved state.")
            print("Advanced tools keep exact creation, copy, and inspection controls.")
            print()
            pause_for_user()
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            launch_guided_activity_menu(session_state)
        elif choice == "2":
            launch_guided_continue_setup(session_state)
        elif choice == "3":
            launch_advanced_activity_tools_menu(session_state)
        elif choice.casefold() == "a":
            launch_activity_attention_discovery(
                session_state,
                route_action=launch_activity_attention_action,
            )
        else:
            print(navigation_hint_with_help())
            pause_for_user()
