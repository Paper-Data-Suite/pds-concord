"""Teacher-facing Artifact, Page, assembly, Author, and Subject workflows."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from concord.menu_actor_action import confirm_actor_write
from concord.menu_artifact_write_context import (
    ArtifactWriteContext,
    artifact_write_kwargs,
    begin_artifact_write_context,
    revalidate_artifact_write_context,
)
from concord.menu_context import CancelMenuAction, MenuSessionContext
from concord.menu_navigation import (
    ConcordMenuChoice,
    NavigationChoice,
    QuitPDS,
    ReturnToMainMenu,
    navigation_hint_with_help,
    parse_menu_navigation,
)
from concord.menu_prompts import (
    choose_student,
    choose_students,
    confirm_write,
    handle_write_error,
    prompt_positive_int,
    prompt_text,
    select_many,
    select_one,
    show_result,
)
from concord.menu_scan import launch_scan_routing_menu
from concord.menu_teacher_history import (
    distinguish_equal_labels,
    teacher_recorded_instant,
)
from concord.menu_ui import (
    activity_context_label,
    clear_screen,
    pause_for_user,
    print_menu_header,
    print_navigation,
)
from concord.models import (
    ActorReference,
    ConcordRecordReference,
    CorePublicationReference,
    EvidenceReference,
    ParticipantReference,
    PrivacyPolicy,
    SubjectReference,
)
from concord.routing.rendering import (
    RenderArtifactPagesRequest,
    RenderPartialSuccessError,
    render_artifact_pages,
)
from concord.workflows import (
    ActivitySummary,
    AddArtifactAuthorRequest,
    AddArtifactAuthorsRequest,
    AddArtifactSubjectRequest,
    AddArtifactSubjectsRequest,
    ArtifactAttributionReview,
    ArtifactAuthorSummary,
    ArtifactRoutineReviewValues,
    ArtifactSubjectSummary,
    BatchConfirmArtifactAttributionRequest,
    ConcordWorkflowConflictError,
    ConcordWorkflowNotFoundError,
    ConcordWorkflowOpenError,
    ConcordWorkflowValidationError,
    ReplaceArtifactAuthorRequest,
    ReplaceArtifactSubjectRequest,
    UpdateArtifactAuthorRequest,
    UpdateArtifactSubjectRequest,
    add_artifact_author,
    add_artifact_authors,
    add_artifact_subject,
    add_artifact_subjects,
    batch_confirm_artifact_attribution,
    inspect_artifact_attribution_review,
    inspect_artifact_routine_review,
    inspect_next_artifact_review,
    list_artifact_authors,
    list_artifact_subjects,
    list_artifacts,
    list_groups,
    list_sessions,
    open_returned_artifact_evidence,
    record_routine_artifact_review,
    replace_artifact_author,
    replace_artifact_subject,
    resolve_read_workspace_root,
    routine_qualified_review_values,
    routine_ready_review_values,
    show_activity,
    show_artifact,
    show_artifact_author,
    show_artifact_subject,
    update_artifact_author,
    update_artifact_subject,
)
from concord.workflows.artifact import (
    ArtifactSummary,
    list_artifact_scan_occurrences,
)
from concord.workflows.artifact_assembly import (
    ArtifactAssemblyAmbiguityError,
    ArtifactAssemblyError,
    ArtifactAssemblyIncompleteError,
    ArtifactAssemblyIntegrityError,
    ArtifactAssemblyNotFoundError,
    AssembleArtifactRequest,
    AssemblyPageSelection,
    assemble_returned_artifact,
)
from concord.workflows.artifact_page import (
    ArtifactPagePlan,
    ArtifactRoutePreparationPartialSuccessError,
    PrepareArtifactPagesRequest,
    list_artifact_pages,
    prepare_artifact_pages,
)
from concord.workflows.artifact_review import (
    AddArtifactReviewRequest,
    ArtifactReviewSummary,
    ReplaceArtifactReviewRequest,
    add_artifact_review,
    current_artifact_review,
    list_artifact_reviews,
    replace_artifact_review,
    show_artifact_review,
)
from concord.workflows.context import actor_reference
from concord.workflows.moderation import (
    AddModerationRecordRequest,
    ModerationSummary,
    ReplaceModerationRecordRequest,
    add_moderation_record,
    list_applicable_moderation_records,
    list_moderation_records,
    replace_moderation_record,
    show_moderation_record,
)
from concord.workflows.returned_assembly_versions import (
    VerifiedAssemblyVersion,
    list_verified_assembly_versions,
)
from concord.workflows.teacher_artifact_choices import (
    TeacherArtifactChoice,
    list_teacher_artifact_choices,
)
from concord.workflows.teacher_collection_overview import (
    inspect_teacher_collection_overview,
)
from concord.workflows.teacher_evidence_chronology import (
    display_recorded_time,
    instant,
    occurrence_labels,
    ordered_occurrences,
)


def _latest(activity: ActivitySummary) -> ActivitySummary:
    return show_activity(activity.class_id, activity.activity_id).summary


def _handle_error(
    activity: ActivitySummary,
    error: Exception,
    *,
    title: str = "Artifact Page Error",
) -> None:
    if isinstance(error, ArtifactRoutePreparationPartialSuccessError):
        result = error.result
        show_result(
            "Artifact Preparation Partial Success",
            (
                "Artifact/Page snapshot was published.",
                f"Snapshot: {result.commit.snapshot_revision}",
                f"Snapshot SHA-256: {result.commit.snapshot_sha256}",
                f"Routes verified: {result.routes_verified}/{result.routes_expected}",
                "Review canonical routes before retrying preparation.",
            ),
        )
        return
    if isinstance(error, RenderPartialSuccessError):
        show_result(
            "Artifact Render Partial Success",
            (
                "Rendered output is installed and durable.",
                f"Output: {error.output_path.name}",
                "Canonical lifecycle update is incomplete.",
                "Review canonical state before retrying rendering.",
            ),
        )
        return
    handle_write_error(
        error,
        reload=lambda: _latest(activity),
        error_title=title,
    )


def _prepare(activity: ActivitySummary, state: MenuSessionContext) -> None:
    artifact_id = prompt_text(
        "Prepare Artifact Pages",
        "Artifact Instance ID",
        help_text="Enter a durable synthetic identifier for this physical page set.",
    )
    template_id = prompt_text(
        "Prepare Artifact Pages",
        "Template version ID",
        help_text="Identify the template version used for this page set.",
    )
    count = prompt_positive_int(
        "Prepare Artifact Pages",
        "Physical page count",
        help_text="Each physical page receives its own durable route.",
        default=1,
    )
    assert artifact_id is not None and template_id is not None
    actor = confirm_actor_write(
        "Prepare Artifact Pages",
        "CREATE",
        (f"Activity: {activity.title}", f"Artifact: {artifact_id}", f"Pages: {count}"),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    result = prepare_artifact_pages(
        PrepareArtifactPagesRequest(
            class_id=activity.class_id,
            activity_id=activity.activity_id,
            artifact_instance_id=artifact_id,
            template_version_id=template_id,
            artifact_category="student_work",
            expected_snapshot_revision=activity.snapshot_revision,
            actor=actor,
            pages=tuple(
                ArtifactPagePlan(page_number=index) for index in range(1, count + 1)
            ),
            privacy_policy=PrivacyPolicy(classification="teacher_restricted"),
        )
    )
    show_result(
        "Artifact Pages Prepared",
        (
            f"Artifact: {result.artifact_instance_id}",
            f"Routes verified: {result.routes_verified}/{result.routes_expected}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _list_pages(activity: ActivitySummary) -> None:
    pages = list_artifact_pages(activity.class_id, activity.activity_id)
    if not pages:
        show_result("Artifact Pages", ("No Artifact Pages have been prepared.",))
        return
    labels = distinguish_equal_labels(
        tuple(
            f"Page {item.page_number} - {item.page_status.replace('_', ' ')}"
            for item in pages
        ),
        noun="page choice",
    )
    page = select_one(
        "Artifact Pages",
        pages,
        labels,
        help_text="Choose an exact Page; matching numbers may be separate work.",
    )
    show_result(
        "Artifact Page Detail",
        (
            f"Page: {page.page_number}",
            f"Status: {page.page_status.replace('_', ' ')}",
            f"Route prepared: {'yes' if page.route_id else 'not yet'}",
            "The exact Page and route references remain preserved.",
        ),
    )


def _list(activity: ActivitySummary) -> None:
    """Preserve the issue #27 private page-list helper contract."""
    _list_pages(activity)


def _render(activity: ActivitySummary, state: MenuSessionContext) -> None:
    artifact_id = prompt_text(
        "Render Artifact Pages",
        "Artifact Instance ID",
        help_text="Enter an already prepared Artifact Instance ID.",
    )
    assert artifact_id is not None
    actor = confirm_actor_write(
        "Render Artifact Pages",
        "RENDER",
        (f"Activity: {activity.title}", f"Artifact: {artifact_id}"),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    result = render_artifact_pages(
        RenderArtifactPagesRequest(
            class_id=activity.class_id,
            activity_id=activity.activity_id,
            artifact_instance_id=artifact_id,
            expected_snapshot_revision=activity.snapshot_revision,
            actor=actor,
        )
    )
    show_result(
        "Artifact Pages Rendered",
        (
            f"Artifact: {result.artifact_instance_id}",
            f"Pages: {result.page_count}",
            f"Output: {result.output_path.name}",
        ),
    )


def _choose_artifact_choice(
    activity: ActivitySummary,
    *,
    title: str,
    write_context: ArtifactWriteContext | None = None,
) -> TeacherArtifactChoice:
    if write_context is None:
        choices = list_teacher_artifact_choices(activity.class_id, activity.activity_id)
    else:
        choices = list_teacher_artifact_choices(
            activity.class_id,
            activity.activity_id,
            workspace_root=write_context.root,
            standards_library=write_context.standards_library,
            expected_snapshot_revision=write_context.snapshot_revision,
        )
    return select_one(
        title,
        choices,
        tuple(item.label for item in choices),
        help_text=(
            "Choose the correct Group, Session and returned-work status. "
            "Work copy numbers distinguish identical labels, not chronology."
        ),
    )


def _choose_artifact(
    activity: ActivitySummary,
    *,
    title: str,
    write_context: ArtifactWriteContext | None = None,
) -> ArtifactSummary:
    """Keep existing callers' exact, typed Artifact identity contract."""
    return _choose_artifact_choice(
        activity, title=title, write_context=write_context
    ).summary


def _list_artifacts(activity: ActivitySummary) -> None:
    choice = _choose_artifact_choice(activity, title="Artifacts")
    artifact = choice.summary
    detail = show_artifact(
        activity.class_id,
        activity.activity_id,
        artifact.artifact_instance_id,
    )
    item = detail.summary
    if item.snapshot_revision != artifact.snapshot_revision:
        raise ConcordWorkflowConflictError(
            "The selected work changed. Refresh and choose it again."
        )
    show_result(
        "Artifact Detail",
        (
            f"Work: {choice.label}",
            f"Category: {item.artifact_category}",
            f"Status: {item.artifact_status}",
            (
                "Returned required pages: "
                f"{item.returned_required_page_count}/"
                f"{item.required_return_page_count}"
            ),
            f"Authors: {item.current_author_count}",
            f"Subjects: {item.current_subject_count}",
            f"Session: {choice.session_label}",
            f"Group: {choice.group_label}",
            f"Privacy: {detail.privacy_classification}",
        ),
    )


def _assembly_selections(
    activity: ActivitySummary,
    artifact: ArtifactSummary,
) -> tuple[AssemblyPageSelection, ...]:
    occurrences = list_artifact_scan_occurrences(
        activity.class_id,
        activity.activity_id,
        artifact.artifact_instance_id,
    )
    grouped = defaultdict(list)
    for item in occurrences:
        grouped[item.artifact_page_id].append(item)
    selections = []
    for page_id, candidates in grouped.items():
        if len(candidates) < 2:
            continue
        ordered = ordered_occurrences(tuple(candidates))
        selected = select_one(
            f"Choose Returned Occurrence - Page {ordered[0].logical_page_number}",
            ordered,
            occurrence_labels(ordered),
            help_text=(
                "Several retained physical occurrences exist for this Artifact Page. "
                "Choose the exact occurrence for this assembly only. "
                "Routed time is not necessarily physical scan time. "
                "Equal recorded times do not establish which scan is newer."
            ),
        )
        selections.append(
            AssemblyPageSelection(
                artifact_page_id=page_id,
                scan_reference_id=selected.scan_reference_id,
            )
        )
    return tuple(selections)


def _open_returned_work_failure_lines(error: Exception) -> tuple[str, ...]:
    if isinstance(error, ArtifactAssemblyNotFoundError):
        return (
            "This exact returned work has not been assembled yet. "
            "Use Assemble returned work first.",
        )
    if isinstance(error, ArtifactAssemblyIncompleteError):
        return (
            "Returned work is not ready to open yet. Wait until all required "
            "returned pages are available, then assemble the work.",
        )
    if isinstance(error, ArtifactAssemblyAmbiguityError):
        return (
            "The available returned occurrences changed. Choose the exact "
            "returned occurrence again.",
        )
    if isinstance(error, ArtifactAssemblyIntegrityError):
        return (
            "This returned work needs recovery before it can be opened. "
            "Reassemble the exact returned work after resolving the evidence issue.",
        )
    if isinstance(error, ConcordWorkflowConflictError):
        return (
            "Returned work changed while it was being opened. "
            "Try opening the returned work again.",
        )
    if isinstance(error, ConcordWorkflowOpenError):
        return (
            "The returned work was verified, but the system could not open it "
            "with the default PDF application.",
        )
    if isinstance(error, ConcordWorkflowNotFoundError):
        return (
            "The selected returned work is no longer available. Refresh and try again.",
        )
    if isinstance(error, ArtifactAssemblyError):
        return ("This Artifact has no return-expected evidence to open.",)
    return ("Returned work could not be opened safely. No workflow state was changed.",)


def open_returned_work(activity: ActivitySummary) -> None:
    """Open one exact existing returned Artifact without changing workflow state."""
    try:
        current = _latest(activity)
        choice = _choose_artifact_choice(current, title="Open Returned Work")
        artifact = choice.summary
        selections = _assembly_selections(current, artifact)
        open_returned_artifact_evidence(
            current.class_id,
            current.activity_id,
            artifact.artifact_instance_id,
            selections=selections,
            expected_snapshot_revision=current.snapshot_revision,
        )
        show_result(
            "Returned Work Viewer Requested",
            (
                f"Selected work: {choice.label}",
                "Requested opening in your default PDF viewer.",
                "This does not prove the viewer displayed the PDF.",
                "Opening did not Review, Moderate, or Score the work.",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
        raise
    except Exception as error:
        show_result(
            "Open Returned Work",
            _open_returned_work_failure_lines(error),
        )


def _saved_assembly_version_labels(
    versions: tuple[VerifiedAssemblyVersion, ...],
) -> tuple[str, ...]:
    """Disambiguate verified history without inventing a scan or assembly order.

    Different precise creation instants may still DISPLAY as the same minute.
    Stable copy numbers distinguish identical labels, never claim chronology.
    """
    timestamps = [instant(item.assembled_at) for item in versions]
    labels: list[str] = []
    for item in versions:
        when = display_recorded_time(item.assembled_at)
        tied = timestamps.count(instant(item.assembled_at)) > 1
        order_note = (
            "same recorded time; order uncertain"
            if tied
            else "recorded assembly creation time"
        )
        attention = {
            "newer": " | Newer routed evidence available",
            "additional_uncertain": (" | Additional evidence; chronology uncertain"),
            "none": "",
        }[item.newer_evidence_status]
        labels.append(
            f"Assembled {when} ({order_note}) | {item.page_count} pages{attention}"
        )
    return distinguish_equal_labels(tuple(labels), noun="saved copy")


def open_verified_assembly_version(activity: ActivitySummary) -> None:
    """Choose and open one previously assembled, still-verified PDF version."""
    try:
        current = _latest(activity)
        choice = _choose_artifact_choice(current, title="Assembly Version History")
        artifact = choice.summary
        versions = list_verified_assembly_versions(
            current.class_id,
            current.activity_id,
            artifact.artifact_instance_id,
            expected_snapshot_revision=current.snapshot_revision,
        )
        if not versions:
            show_result(
                "Assembly Version History",
                (
                    f"Selected work: {choice.label}",
                    "No previously assembled version is available.",
                    "Choose Assemble returned work to create an exact version.",
                ),
            )
            return
        labels = _saved_assembly_version_labels(versions)
        selected = select_one(
            "Open a Verified Assembly Version",
            versions,
            labels,
            help_text=(
                "Choose one exact verified older or newer assembly. "
                "Assembly-created time is not scan-routed time. "
                "This does not establish which version was reviewed or scored."
            ),
        )
        selected_index = next(
            (index for index, version in enumerate(versions) if version is selected),
            None,
        )
        if selected_index is None:
            raise ConcordWorkflowConflictError(
                "Verified assembly selection changed. Refresh and choose it again."
            )
        # Core's safe local opener runs only after the exact lineage, canonical
        # snapshot, retained sources, manifest and PDF hash are verified AGAIN.
        open_returned_artifact_evidence(
            current.class_id,
            current.activity_id,
            artifact.artifact_instance_id,
            selections=selected.selections,
            expected_snapshot_revision=current.snapshot_revision,
        )
        show_result(
            "Assembly Version Viewer Requested",
            (
                f"Selected work: {choice.label}",
                f"Saved version: {labels[selected_index]}",
                (
                    "Recorded assembly creation: "
                    f"{display_recorded_time(selected.assembled_at)}"
                ),
                f"Pages: {selected.page_count}",
                "Requested opening of this exact assembly in the default PDF viewer.",
                "Viewer display cannot be confirmed automatically.",
                "This did not change Review, Moderation, or Score state.",
                "Historical Review/Score assembly basis is not established here.",
            ),
        )
    except CancelMenuAction:
        return
    except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
        raise
    except Exception as error:
        show_result(
            "Assembly Version History",
            _open_returned_work_failure_lines(error),
        )


def _assembly_preflight_ready(
    activity: ActivitySummary,
    choice: TeacherArtifactChoice,
) -> bool:
    """Reject non-actionable assembly before occurrence or actor prompts.

    The overview is read from one current canonical Activity snapshot; this is
    a preflight, not a writer authorization or a durable readiness record.
    The assembly writer still revalidates its own exact evidence and snapshot.
    """
    overview = inspect_teacher_collection_overview(
        activity.class_id,
        activity.activity_id,
        expected_snapshot_revision=activity.snapshot_revision,
    )
    item = next(
        (
            entry
            for entry in overview.items
            if entry.artifact_instance_id == choice.summary.artifact_instance_id
        ),
        None,
    )
    if item is None:
        raise ConcordWorkflowConflictError(
            "Selected returned work changed. Refresh and choose it again."
        )
    if item.stage in {"ready_to_assemble", "choose_occurrences", "assembled"}:
        return True
    show_result(
        "Assemble Returned Work — Not Ready",
        (
            f"Work: {choice.label}",
            f"Stage: {item.stage_label}",
            f"Routed returned pages: {item.routed_return_pages}/"
            f"{item.required_return_pages}",
            f"Next: {item.next_action}.",
            "Printing and distribution are not tracked.",
            "No assembly or evidence change was attempted.",
        ),
    )
    return False


def _assemble(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    choice = _choose_artifact_choice(current, title="Assemble Returned Artifact")
    artifact = choice.summary
    if not _assembly_preflight_ready(current, choice):
        return
    selections = _assembly_selections(current, artifact)
    actor = confirm_actor_write(
        "Assemble Returned Artifact",
        "ASSEMBLE",
        (
            f"Activity: {current.title}",
            f"Work: {choice.label}",
            f"Exact occurrence selections: {len(selections)}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    result = assemble_returned_artifact(
        AssembleArtifactRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_instance_id=artifact.artifact_instance_id,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
            selections=selections,
        )
    )
    show_result(
        "Returned Artifact Assembled",
        (
            f"Work: {choice.label}",
            f"Pages: {result.page_count}",
            (
                "Existing exact assembly verified and reused."
                if result.reused
                else "New exact assembly created and verified."
            ),
            "The original scan evidence was not changed.",
            "To view this verified PDF, choose O. Open returned work.",
            "Assembly did not request a PDF viewer or record Review or Score.",
        ),
    )


def _require_workspace() -> Path:
    root = resolve_read_workspace_root()
    if root is None:
        raise ValueError("The Paper Data Suite workspace is unavailable.")
    return root


def _author_status() -> str:
    values = ("proposed", "confirmed", "disputed", "unknown")
    return select_one(
        "Author Attribution Status",
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text="Choose the current state of this explicit authorship claim.",
    )


def _choose_student_author_mode() -> str:
    values = (
        "individual_author",
        "co_author",
        "observer",
        "recorder",
        "recorder_for_group",
    )
    return select_one(
        "Authorship Mode",
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text="Authorship describes how this person produced or represented work.",
    )


def _representation_status() -> str:
    values = (
        "individual_view",
        "recorder_summary",
        "majority_position",
        "unanimous_position",
        "multiple_named_positions",
        "no_consensus",
        "not_applicable",
    )
    return select_one(
        "Representation Status",
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text="Describe what the recorder's work represents for the Group.",
    )


def _choose_author_semantics(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> tuple[
    ParticipantReference | ActorReference | ConcordRecordReference | None,
    str,
    str,
    str,
    str | None,
    str | None,
    str | None,
]:
    kinds = (
        "student",
        "collective_group",
        "current_teacher",
        "authorized_adult",
        "unknown",
    )
    kind = select_one(
        "Who Completed or Produced This Artifact?",
        kinds,
        (
            "Student",
            "Collective Group",
            "Current teacher",
            "Other authorized adult",
            "Unknown",
        ),
        help_text=(
            "Choose explicit authorship. Routing, Group Membership, and Role "
            "Assignment do not establish authorship."
        ),
    )
    if kind == "unknown":
        return None, "unknown", "unknown", "unknown", None, None, None
    if kind == "current_teacher":
        return (
            actor_reference(state.require_actor()),
            "teacher_author",
            _author_status(),
            "teacher",
            None,
            None,
            None,
        )
    if kind == "authorized_adult":
        actor_id = prompt_text(
            "Authorized Adult Author",
            "Actor ID",
            help_text="Enter the durable authorized-adult Actor identifier.",
        )
        owner = prompt_text(
            "Authorized Adult Author",
            "Owning system",
            help_text="Enter the lowercase system that owns this Actor identity.",
            default="concord",
        )
        label = prompt_text(
            "Authorized Adult Author",
            "Display label",
            help_text="Optional display-label snapshot for teacher presentation.",
            optional=True,
        )
        assert actor_id is not None and owner is not None
        return (
            ActorReference(
                actor_kind="authorized_adult",
                actor_id=actor_id,
                owning_system=owner,
                display_label_snapshot=label,
            ),
            "authorized_adult_author",
            _author_status(),
            "teacher",
            None,
            None,
            None,
        )
    if kind == "collective_group":
        groups = list_groups(activity.class_id, activity.activity_id)
        group = select_one(
            "Collective Group Author",
            groups,
            [f"{item.label} ({item.group_id})" for item in groups],
            help_text="A Group Author remains a Group identity, never a fake student.",
        )
        return (
            ConcordRecordReference(record_kind="group", record_id=group.group_id),
            "collective_group_author",
            _author_status(),
            "teacher",
            None,
            None,
            None,
        )

    student = choose_student(_require_workspace(), activity.class_id)
    reference = ParticipantReference(
        participant_kind="core_student",
        participant_id=student.student_id,
        owning_system="core",
    )
    mode = _choose_student_author_mode()
    represented_group_id = None
    representation_status = None
    if mode == "recorder_for_group":
        groups = list_groups(activity.class_id, activity.activity_id)
        group = select_one(
            "Represented Group",
            groups,
            [f"{item.label} ({item.group_id})" for item in groups],
            help_text="The recorder and represented Group remain separate identities.",
        )
        represented_group_id = group.group_id
        representation_status = _representation_status()
    role_assignment_id = prompt_text(
        "Author Role Context",
        "Role Assignment ID",
        help_text=(
            "Optional existing Role Assignment providing context. "
            "The Role does not create or prove authorship."
        ),
        optional=True,
    )
    return (
        reference,
        mode,
        _author_status(),
        "teacher",
        represented_group_id,
        role_assignment_id,
        representation_status,
    )


def _author_label(item: ArtifactAuthorSummary) -> str:
    relation = item.reference_display_label or "Unknown"
    state = "current" if item.is_current else "historical"
    return (
        f"{relation} - {item.authorship_mode.replace('_', ' ')} - "
        f"{item.attribution_status} [{state}]"
    )


def _choose_author(
    activity: ActivitySummary,
    *,
    include_historical: bool = False,
    title: str,
    write_context: ArtifactWriteContext | None = None,
) -> ArtifactAuthorSummary:
    if write_context is None:
        items = list_artifact_authors(
            activity.class_id,
            activity.activity_id,
            include_historical=include_historical,
        )
    else:
        items = list_artifact_authors(
            activity.class_id,
            activity.activity_id,
            include_historical=include_historical,
            workspace_root=write_context.root,
            standards_library=write_context.standards_library,
        )
    return select_one(
        title,
        items,
        [_author_label(item) for item in items],
        help_text=(
            "Choose the explicit Artifact Author association to inspect or change."
        ),
    )


def _show_author(activity: ActivitySummary, *, historical: bool) -> None:
    selected = _choose_author(
        activity,
        include_historical=historical,
        title="Artifact Authors" if not historical else "Artifact Author History",
    )
    item = show_artifact_author(
        activity.class_id,
        activity.activity_id,
        selected.artifact_author_id,
    )
    show_result(
        "Artifact Author Detail",
        (
            f"Artifact: {item.artifact_instance_id}",
            f"Completed by: {item.reference_display_label or 'Unknown'}",
            f"Authorship mode: {item.authorship_mode}",
            f"Attribution status: {item.attribution_status}",
            f"Represents: {item.represented_group_id or '-'}",
            f"Role context: {item.role_assignment_id or '-'}",
            f"Current: {'yes' if item.is_current else 'no'}",
        ),
    )


def _author_identity_review(
    reference: ParticipantReference | ActorReference | ConcordRecordReference | None,
    mode: str,
) -> tuple[str, ...]:
    """Name an adult Author separately from the action's recorded-by actor."""
    if mode not in {"teacher_author", "authorized_adult_author"}:
        return ()
    if not isinstance(reference, ActorReference):
        raise ConcordWorkflowValidationError(
            "The selected adult Author reference changed before confirmation."
        )
    return (
        f"Recorded Author: {reference.display_label_snapshot or reference.actor_id}",
        f"Author Actor ID: {reference.actor_id}",
        "A temporary Recorded by choice does not change this Author.",
    )


def _add_author(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Add Artifact Author"
    )
    artifact = _choose_artifact(
        current, title="Add Artifact Author", write_context=write_preview
    )
    author_id = prompt_text(
        "Add Artifact Author",
        "Artifact Author ID",
        help_text="Use an opaque durable association identifier.",
        default=f"author_{uuid4().hex}",
    )
    assert author_id is not None
    (
        reference,
        mode,
        status,
        source,
        group_id,
        role_id,
        representation,
    ) = _choose_author_semantics(current, state)
    actor = confirm_actor_write(
        "Add Artifact Author",
        "ADD",
        (
            f"Work: {artifact.artifact_status.replace('_', ' ')}",
            f"Authorship mode: {mode}",
            *_author_identity_review(reference, mode),
            f"Attribution status: {status}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Add Artifact Author",
        expected_snapshot_revision=current.snapshot_revision,
    )
    add_artifact_author(
        AddArtifactAuthorRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_instance_id=artifact.artifact_instance_id,
            artifact_author_id=author_id,
            author_reference=reference,
            authorship_mode=mode,
            attribution_status=status,
            attribution_source=source,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
            represented_group_id=group_id,
            role_assignment_id=role_id,
            representation_status=representation,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Author Added",
        (
            "Author association saved.",
            "Use Author list to inspect its current status.",
        ),
    )


def _update_author(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Update Artifact Author"
    )
    selected = _choose_author(
        current, title="Update Artifact Author", write_context=write_preview
    )
    status = _author_status()
    actor = confirm_actor_write(
        "Update Artifact Author",
        "UPDATE",
        (
            (
                "Completed by: "
                f"{selected.reference_display_label or 'Participant not recorded'}"
            ),
            f"New attribution status: {status}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Update Artifact Author",
        expected_snapshot_revision=current.snapshot_revision,
    )
    update_artifact_author(
        UpdateArtifactAuthorRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_author_id=selected.artifact_author_id,
            attribution_status=status,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Author Updated",
        (
            "Author attribution status updated.",
            "The previous relationship remains auditable.",
        ),
    )


def _correct_author(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Correct Artifact Author"
    )
    selected = _choose_author(
        current, title="Correct Artifact Author", write_context=write_preview
    )
    replacement_id = prompt_text(
        "Correct Artifact Author",
        "Replacement Artifact Author ID",
        help_text="Create a new durable successor association.",
        default=f"author_{uuid4().hex}",
    )
    correction_id = prompt_text(
        "Correct Artifact Author",
        "Correction ID",
        help_text="Create an auditable correction identity.",
        default=f"correction_{uuid4().hex}",
    )
    reason = prompt_text(
        "Correct Artifact Author",
        "Reason",
        help_text="Briefly state why the predecessor attribution is being corrected.",
    )
    assert replacement_id is not None
    assert correction_id is not None
    assert reason is not None
    (
        reference,
        mode,
        status,
        source,
        group_id,
        role_id,
        representation,
    ) = _choose_author_semantics(current, state)
    actor = confirm_actor_write(
        "Correct Artifact Author",
        "CORRECT",
        (
            f"Predecessor: {selected.artifact_author_id}",
            f"Replacement: {replacement_id}",
            f"New authorship mode: {mode}",
            *_author_identity_review(reference, mode),
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Correct Artifact Author",
        expected_snapshot_revision=current.snapshot_revision,
    )
    replace_artifact_author(
        ReplaceArtifactAuthorRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_author_id=selected.artifact_author_id,
            replacement_artifact_author_id=replacement_id,
            correction_id=correction_id,
            reason=reason,
            author_reference=reference,
            authorship_mode=mode,
            attribution_status=status,
            attribution_source=source,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
            represented_group_id=group_id,
            role_assignment_id=role_id,
            representation_status=representation,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Author Corrected",
        (
            "A corrected Author association was saved.",
            "The preceding association remains in history.",
        ),
    )


def _launch_author_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        clear_screen()
        print_menu_header("Artifact Authors")
        print("1. List / inspect current Authors")
        print("2. Add Author")
        print("3. Update attribution status")
        print("4. Correct / replace Author")
        print("5. View Author history")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Artifact Author Help",
                    (
                        "Authors identify who produced, recorded, or represented work.",
                        (
                            "Routing, Membership, and Role context do not establish "
                            "authorship."
                        ),
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _show_author(activity, historical=False)
            elif choice == "2":
                _add_author(activity, state)
            elif choice == "3":
                _update_author(activity, state)
            elif choice == "4":
                _correct_author(activity, state)
            elif choice == "5":
                _show_author(activity, historical=True)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Artifact Author Error")


def _subject_status() -> str:
    values = ("proposed", "confirmed", "disputed", "unresolved")
    return select_one(
        "Subject Confirmation Status",
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text="Choose the current state of this explicit Subject association.",
    )


def _choose_subject_semantics(
    activity: ActivitySummary,
) -> tuple[SubjectReference, str, str, str, str | None]:
    kinds = (
        "core_student",
        "concord_group",
        "concord_session",
        "concord_activity",
        "concord_artifact_instance",
        "external_record",
    )
    kind = select_one(
        "What Does This Artifact Concern?",
        kinds,
        (
            "Student",
            "Group",
            "Session",
            "Activity",
            "Another Artifact",
            "External record",
        ),
        help_text=(
            "Subject identity is independent from authorship, routing, and "
            "Score targets."
        ),
    )
    default_role = "general_subject"
    criterion_id = None
    if kind == "core_student":
        student = choose_student(_require_workspace(), activity.class_id)
        reference = SubjectReference(
            subject_kind=kind,
            subject_id=student.student_id,
            owning_system="core",
        )
        default_role = "observed_participant"
    elif kind == "concord_group":
        groups = list_groups(activity.class_id, activity.activity_id)
        group = select_one(
            "Artifact Concerns Group",
            groups,
            [f"{item.label} ({item.group_id})" for item in groups],
            help_text="Choose the exact Group this Artifact concerns.",
        )
        reference = SubjectReference(
            subject_kind=kind,
            subject_id=group.group_id,
            owning_system="concord",
        )
        default_role = "represented_group"
    elif kind == "concord_session":
        sessions = list_sessions(activity.class_id, activity.activity_id)
        session = select_one(
            "Artifact Concerns Session",
            sessions,
            [
                f"{item.label or item.session_id} ({item.session_id})"
                for item in sessions
            ],
            help_text="Choose the exact Session this Artifact concerns.",
        )
        reference = SubjectReference(
            subject_kind=kind,
            subject_id=session.session_id,
            owning_system="concord",
        )
        default_role = "session_context"
    elif kind == "concord_activity":
        reference = SubjectReference(
            subject_kind=kind,
            subject_id=activity.activity_id,
            owning_system="concord",
        )
        default_role = "activity_context"
    elif kind == "concord_artifact_instance":
        artifact = _choose_artifact(activity, title="Artifact Subject")
        reference = SubjectReference(
            subject_kind=kind,
            subject_id=artifact.artifact_instance_id,
            owning_system="concord",
        )
        default_role = "evaluated_artifact"
    else:
        subject_id = prompt_text(
            "External Artifact Subject",
            "External record ID",
            help_text="Enter the durable source-system record identifier.",
        )
        owner = prompt_text(
            "External Artifact Subject",
            "Owning system",
            help_text="Enter the lowercase source-system identifier.",
        )
        contract = prompt_text(
            "External Artifact Subject",
            "Contract version",
            help_text="Optional source-system contract/version identifier.",
            optional=True,
        )
        assert subject_id is not None and owner is not None
        reference = SubjectReference(
            subject_kind=kind,
            subject_id=subject_id,
            owning_system=owner,
            contract_version=contract,
        )
    role = prompt_text(
        "Artifact Subject Role",
        "Subject role",
        help_text=(
            "Use the built-in relationship or an approved namespace-qualified "
            "extension."
        ),
        default=default_role,
    )
    criterion_id = prompt_text(
        "Artifact Subject Criterion Context",
        "Criterion ID",
        help_text=(
            "Optional existing Criterion context only. This does not create a Score."
        ),
        optional=True,
    )
    assert role is not None
    return reference, role, _subject_status(), "teacher", criterion_id


def _subject_label(item: ArtifactSubjectSummary) -> str:
    label = item.reference_display_label or item.subject_reference.subject_id
    state = "current" if item.is_current else "historical"
    return (
        f"{label} - {item.subject_role.replace('_', ' ')} - "
        f"{item.confirmation_status} [{state}]"
    )


def _choose_subject(
    activity: ActivitySummary,
    *,
    include_historical: bool = False,
    title: str,
    write_context: ArtifactWriteContext | None = None,
) -> ArtifactSubjectSummary:
    if write_context is None:
        items = list_artifact_subjects(
            activity.class_id,
            activity.activity_id,
            include_historical=include_historical,
        )
    else:
        items = list_artifact_subjects(
            activity.class_id,
            activity.activity_id,
            include_historical=include_historical,
            workspace_root=write_context.root,
            standards_library=write_context.standards_library,
        )
    return select_one(
        title,
        items,
        [_subject_label(item) for item in items],
        help_text=(
            "Choose the explicit Artifact Subject association to inspect or change."
        ),
    )


def _show_subject(activity: ActivitySummary, *, historical: bool) -> None:
    selected = _choose_subject(
        activity,
        include_historical=historical,
        title="Artifact Subjects" if not historical else "Artifact Subject History",
    )
    item = show_artifact_subject(
        activity.class_id,
        activity.activity_id,
        selected.artifact_subject_id,
    )
    show_result(
        "Artifact Subject Detail",
        (
            f"Artifact: {item.artifact_instance_id}",
            (
                "Artifact concerns: "
                f"{item.reference_display_label or item.subject_reference.subject_id}"
            ),
            f"Subject kind: {item.subject_reference.subject_kind}",
            f"Subject role: {item.subject_role}",
            f"Confirmation: {item.confirmation_status}",
            f"Criterion context: {item.criterion_id or '-'}",
            f"Current: {'yes' if item.is_current else 'no'}",
        ),
    )


def _add_subject(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Add Artifact Subject"
    )
    artifact = _choose_artifact(
        current, title="Add Artifact Subject", write_context=write_preview
    )
    subject_id = prompt_text(
        "Add Artifact Subject",
        "Artifact Subject ID",
        help_text="Use an opaque durable association identifier.",
        default=f"subject_{uuid4().hex}",
    )
    assert subject_id is not None
    reference, role, status, source, criterion_id = _choose_subject_semantics(current)
    actor = confirm_actor_write(
        "Add Artifact Subject",
        "ADD",
        (
            f"Work: {artifact.artifact_status.replace('_', ' ')}",
            f"Subject kind: {reference.subject_kind}",
            f"Subject role: {role}",
            f"Confirmation: {status}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Add Artifact Subject",
        expected_snapshot_revision=current.snapshot_revision,
    )
    add_artifact_subject(
        AddArtifactSubjectRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_instance_id=artifact.artifact_instance_id,
            artifact_subject_id=subject_id,
            subject_reference=reference,
            subject_role=role,
            confirmation_status=status,
            assignment_source=source,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
            criterion_id=criterion_id,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Subject Added",
        (
            "Subject association saved.",
            "Use Subject list to inspect its current status.",
        ),
    )


def _update_subject(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Update Artifact Subject"
    )
    selected = _choose_subject(
        current, title="Update Artifact Subject", write_context=write_preview
    )
    status = _subject_status()
    actor = confirm_actor_write(
        "Update Artifact Subject",
        "UPDATE",
        (
            f"Subject: {selected.reference_display_label or 'Subject not recorded'}",
            f"New confirmation status: {status}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Update Artifact Subject",
        expected_snapshot_revision=current.snapshot_revision,
    )
    update_artifact_subject(
        UpdateArtifactSubjectRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_subject_id=selected.artifact_subject_id,
            confirmation_status=status,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Subject Updated",
        (
            "Subject confirmation status updated.",
            "The previous relationship remains auditable.",
        ),
    )


def _correct_subject(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Correct Artifact Subject"
    )
    selected = _choose_subject(
        current, title="Correct Artifact Subject", write_context=write_preview
    )
    replacement_id = prompt_text(
        "Correct Artifact Subject",
        "Replacement Artifact Subject ID",
        help_text="Create a new durable successor association.",
        default=f"subject_{uuid4().hex}",
    )
    correction_id = prompt_text(
        "Correct Artifact Subject",
        "Correction ID",
        help_text="Create an auditable correction identity.",
        default=f"correction_{uuid4().hex}",
    )
    reason = prompt_text(
        "Correct Artifact Subject",
        "Reason",
        help_text="Briefly state why the predecessor Subject is being corrected.",
    )
    assert replacement_id is not None
    assert correction_id is not None
    assert reason is not None
    reference, role, status, source, criterion_id = _choose_subject_semantics(current)
    actor = confirm_actor_write(
        "Correct Artifact Subject",
        "CORRECT",
        (
            f"Predecessor: {selected.artifact_subject_id}",
            f"Replacement: {replacement_id}",
            f"New Subject kind: {reference.subject_kind}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Correct Artifact Subject",
        expected_snapshot_revision=current.snapshot_revision,
    )
    replace_artifact_subject(
        ReplaceArtifactSubjectRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_subject_id=selected.artifact_subject_id,
            replacement_artifact_subject_id=replacement_id,
            correction_id=correction_id,
            reason=reason,
            subject_reference=reference,
            subject_role=role,
            confirmation_status=status,
            assignment_source=source,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
            criterion_id=criterion_id,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Subject Corrected",
        (
            "A corrected Subject association was saved.",
            "The preceding association remains in history.",
        ),
    )


def _launch_subject_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        clear_screen()
        print_menu_header("Artifact Subjects")
        print("1. List / inspect current Subjects")
        print("2. Add Subject")
        print("3. Update confirmation status")
        print("4. Correct / replace Subject")
        print("5. View Subject history")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Artifact Subject Help",
                    (
                        "Subjects identify whom or what the Artifact concerns.",
                        "Subjects do not establish authorship or a Score target.",
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _show_subject(activity, historical=False)
            elif choice == "2":
                _add_subject(activity, state)
            elif choice == "3":
                _update_subject(activity, state)
            elif choice == "4":
                _correct_subject(activity, state)
            elif choice == "5":
                _show_subject(activity, historical=True)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Artifact Subject Error")


def _review_choice(title: str, values: tuple[str, ...], help_text: str) -> str:
    return select_one(
        title,
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text=help_text,
    )


def _review_values() -> tuple[
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str | None,
    PrivacyPolicy,
]:
    readability = _review_choice(
        "Review Readability",
        ("readable", "partially_readable", "unreadable", "not_reviewed"),
        "Record the human readability judgment; Concord does not infer it.",
    )
    completeness = _review_choice(
        "Review Page Completeness",
        ("complete", "partially_complete", "incomplete", "not_reviewed"),
        "Judge evidence completeness independently from Artifact return status.",
    )
    filing = _review_choice(
        "Review Filing",
        ("correct", "misfiled", "duplicate", "unresolved", "not_reviewed"),
        "Review may flag filing without rerouting or rewriting evidence.",
    )
    author = _review_choice(
        "Review Author Attribution",
        ("confirmed", "qualified", "disputed", "unknown", "not_reviewed"),
        "Review attribution without editing the explicit Author relationship.",
    )
    subject = _review_choice(
        "Review Subject Attribution",
        ("confirmed", "qualified", "disputed", "unresolved", "not_reviewed"),
        "Review Subject attribution without editing the Subject relationship.",
    )
    privacy = _review_choice(
        "Review Evidence Privacy",
        (
            "teacher_restricted",
            "teacher_and_subjects",
            "group_and_teacher",
            "classroom_shared",
        ),
        "Judge the evidence privacy classification explicitly.",
    )
    relevance = _review_choice(
        "Review Relevance",
        ("relevant", "partially_relevant", "not_relevant", "not_reviewed"),
        "Record whether the evidence is relevant to its intended use.",
    )
    moderation = _review_choice(
        "Review Moderation Requirement",
        ("required", "not_required", "completed"),
        "Review may require Moderation but does not create it automatically.",
    )
    readiness = _review_choice(
        "Review Scoring Readiness",
        ("ready", "ready_with_qualification", "not_ready"),
        "Readiness only permits later consideration; it does not create a Score.",
    )
    outcome = _review_choice(
        "Review Outcome",
        (
            "ready",
            "ready_with_qualification",
            "incomplete",
            "unreadable",
            "misrouted",
            "duplicate",
            "awaiting_correction",
            "awaiting_additional_evidence",
            "moderation_required",
            "not_suitable_for_scoring",
        ),
        "Choose the overall human Review outcome.",
    )
    notes = prompt_text(
        "Review Notes",
        "Notes",
        help_text="Record a concise Review explanation when useful.",
        optional=outcome != "ready_with_qualification",
    )
    review_privacy = _review_choice(
        "Review Record Privacy",
        (
            "teacher_restricted",
            "teacher_and_subjects",
            "group_and_teacher",
            "classroom_shared",
        ),
        "This protects the Review record itself, independently from the evidence.",
    )
    return (
        readability,
        completeness,
        filing,
        author,
        subject,
        privacy,
        relevance,
        moderation,
        readiness,
        outcome,
        notes,
        PrivacyPolicy(classification=review_privacy),
    )


def _review_label(item: ArtifactReviewSummary) -> str:
    state = "current" if item.is_current else "historical"
    return (
        f"{teacher_recorded_instant(item.reviewed_at, kind='Reviewed')} - "
        f"{item.review_outcome.replace('_', ' ')} - "
        f"{item.scoring_readiness.replace('_', ' ')} [{state}]"
    )


def _show_review_detail(item: ArtifactReviewSummary) -> None:
    show_result(
        "Artifact Review Detail",
        (
            f"Reviewer: {item.reviewer_display_label or 'Not recorded'}",
            "Exact reviewed scan version not recorded in Review metadata.",
            f"Reviewed at: {item.reviewed_at}",
            f"Readability: {item.readability_judgment}",
            f"Page completeness: {item.page_completeness_judgment}",
            f"Filing: {item.filing_judgment}",
            f"Author judgment: {item.author_judgment}",
            f"Subject judgment: {item.subject_judgment}",
            f"Privacy judgment: {item.privacy_judgment}",
            f"Relevance: {item.relevance_judgment}",
            f"Moderation: {item.moderation_requirement}",
            f"Scoring readiness: {item.scoring_readiness}",
            f"Outcome: {item.review_outcome}",
            f"Notes: {item.notes or '-'}",
            f"Review privacy: {item.privacy_policy.classification}",
            f"Current: {'yes' if item.is_current else 'no'}",
        ),
    )


def _view_current_review(activity: ActivitySummary) -> None:
    artifact = _choose_artifact(activity, title="View Current Artifact Review")
    item = current_artifact_review(
        activity.class_id,
        activity.activity_id,
        artifact.artifact_instance_id,
    )
    if item is None:
        show_result(
            "Artifact Review",
            ("The selected work has no current Review.",),
        )
        return
    _show_review_detail(item)


def _view_review_history(activity: ActivitySummary) -> None:
    items = list_artifact_reviews(
        activity.class_id,
        activity.activity_id,
        include_historical=True,
    )
    selected = select_one(
        "Artifact Review History",
        items,
        distinguish_equal_labels(
            tuple(_review_label(item) for item in items),
            noun="Review choice",
        ),
        help_text="Choose an exact preserved Review record to inspect.",
    )
    _show_review_detail(
        show_artifact_review(
            activity.class_id,
            activity.activity_id,
            selected.artifact_review_id,
        )
    )


def _open_selected_returned_work(
    activity: ActivitySummary,
    artifact: ArtifactSummary,
) -> bool:
    """Open the already-selected Artifact evidence without changing selection."""
    try:
        selections = _assembly_selections(activity, artifact)
        open_returned_artifact_evidence(
            activity.class_id,
            activity.activity_id,
            artifact.artifact_instance_id,
            selections=selections,
            expected_snapshot_revision=activity.snapshot_revision,
        )
    except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
        raise
    except Exception as error:
        show_result(
            "Open Returned Work",
            _open_returned_work_failure_lines(error),
        )
        return False

    show_result(
        "Returned Work Opened",
        (
            "Returned work opened in your default PDF viewer.",
            "Opening this evidence did not Review, Moderate, or Score the work.",
            "Return here after inspecting the work to continue this Review.",
        ),
    )
    return True


def _open_selected_returned_work_by_id(
    activity: ActivitySummary,
    artifact_instance_id: str,
) -> bool:
    matches = tuple(
        item
        for item in list_artifacts(activity.class_id, activity.activity_id)
        if item.artifact_instance_id == artifact_instance_id
    )
    if not matches:
        raise ConcordWorkflowNotFoundError(
            "The selected Artifact is no longer available."
        )
    if len(matches) != 1:
        raise ConcordWorkflowConflictError(
            "The selected Artifact is not unique in the current Activity."
        )
    return _open_selected_returned_work(activity, matches[0])


def _score_selected_artifact(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    from concord.menu_artifact_scoring import launch_selected_artifact_scoring

    current = _latest(activity)
    artifact = _choose_artifact(current, title="Score this work")
    launch_selected_artifact_scoring(
        current,
        artifact.artifact_instance_id,
        state,
        open_selected_work=_open_selected_returned_work_by_id,
    )


def _routine_review_value_lines(
    values: ArtifactRoutineReviewValues,
) -> tuple[str, ...]:
    return (
        f"Readability: {values.readability_judgment}",
        f"Page completeness: {values.page_completeness_judgment}",
        f"Filing: {values.filing_judgment}",
        f"Author judgment: {values.author_judgment}",
        f"Subject judgment: {values.subject_judgment}",
        f"Evidence privacy: {values.privacy_judgment}",
        f"Relevance: {values.relevance_judgment}",
        f"Moderation requirement: {values.moderation_requirement}",
        f"Scoring readiness: {values.scoring_readiness}",
        f"Outcome: {values.review_outcome}",
        f"Notes: {values.notes or '-'}",
        f"Review privacy: {values.privacy_policy.classification}",
    )


def _quick_review_selected(
    current: ActivitySummary,
    artifact: ArtifactSummary,
    state: MenuSessionContext,
) -> bool:
    write_preview = begin_artifact_write_context(
        current, operation="Quick Artifact Review"
    )
    if artifact.snapshot_revision != write_preview.snapshot_revision:
        raise ConcordWorkflowConflictError(
            "Selected Artifact changed after its Activity was read."
        )
    evidence_action = select_one(
        "Quick Artifact Review - Evidence",
        ("open", "continue"),
        ("Open returned work", "Continue without opening"),
        help_text=(
            "Open the exact returned evidence for this selected Artifact, or "
            "continue if you have already inspected it."
        ),
    )
    if evidence_action == "open" and not _open_selected_returned_work(
        current,
        artifact,
    ):
        return False

    context = inspect_artifact_routine_review(
        current.class_id,
        current.activity_id,
        artifact.artifact_instance_id,
        workspace_root=write_preview.root,
    )
    if (
        context.snapshot_revision != write_preview.snapshot_revision
        or context.snapshot_sha256 != write_preview.snapshot_sha256
    ):
        raise ConcordWorkflowConflictError(
            "Quick Review context changed after the Activity was selected."
        )

    if not context.eligibility.quick_review_eligible:
        reasons = context.eligibility.exception_reasons or (
            "This Artifact requires Detailed Review.",
        )
        show_result(
            "Quick Artifact Review",
            (
                f"Artifact: {artifact.artifact_instance_id}",
                "Quick Review is not available for this Artifact.",
                *reasons,
                "Use Detailed Review to record the explicit exception judgment.",
            ),
        )
        return False

    mode = select_one(
        "Quick Artifact Review",
        ("ready", "ready_with_qualification"),
        ("Ready for scoring", "Ready with qualification"),
        help_text=(
            "Choose the explicit routine Review profile. "
            "Detailed Review remains available for any exception."
        ),
    )
    if mode == "ready":
        values = routine_ready_review_values()
    else:
        notes = prompt_text(
            "Quick Artifact Review",
            "Qualification note",
            help_text=(
                "State the qualification that should travel with this otherwise "
                "routine ready Review."
            ),
        )
        assert notes is not None
        values = routine_qualified_review_values(notes)

    preview = (
        f"Artifact: {artifact.artifact_instance_id}",
        f"Inspected snapshot: {context.snapshot_revision}",
        f"Snapshot SHA-256: {context.snapshot_sha256}",
        *_routine_review_value_lines(values),
    )
    actor = confirm_actor_write(
        "Quick Artifact Review",
        "REVIEW",
        preview,
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return False

    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Quick Artifact Review",
        expected_snapshot_revision=context.snapshot_revision,
    )
    result = record_routine_artifact_review(
        context,
        values,
        actor=actor,
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Review Recorded",
        (
            f"Artifact: {artifact.artifact_instance_id}",
            f"Review: {result.artifact_review_id}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )
    return True


def _quick_review(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    artifact = _choose_artifact(current, title="Quick Artifact Review")
    _quick_review_selected(current, artifact, state)


def _record_review_selected(
    current: ActivitySummary,
    artifact: ArtifactSummary,
    state: MenuSessionContext,
) -> bool:
    write_preview = begin_artifact_write_context(
        current, operation="Record Artifact Review"
    )
    if artifact.snapshot_revision != write_preview.snapshot_revision:
        raise ConcordWorkflowConflictError(
            "Selected Artifact changed after its Activity was read."
        )
    detail = show_artifact(
        current.class_id,
        current.activity_id,
        artifact.artifact_instance_id,
        **artifact_write_kwargs(write_preview),
    )
    show_result(
        "Artifact Review Context",
        (
            f"Artifact: {artifact.artifact_instance_id}",
            f"Status: {artifact.artifact_status}",
            (
                "Returned required pages: "
                f"{artifact.returned_required_page_count}/"
                f"{artifact.required_return_page_count}"
            ),
            f"Current Authors: {artifact.current_author_count}",
            f"Current Subjects: {artifact.current_subject_count}",
            f"Artifact privacy: {detail.privacy_classification}",
            "These facts are context only; Review judgments remain explicit.",
        ),
    )
    review_id = prompt_text(
        "Record Artifact Review",
        "Artifact Review ID",
        help_text="Use an opaque durable Review identifier.",
        default=f"review_{uuid4().hex}",
    )
    assert review_id is not None
    (
        readability,
        completeness,
        filing,
        author,
        subject,
        privacy,
        relevance,
        moderation,
        readiness,
        outcome,
        notes,
        review_privacy,
    ) = _review_values()
    actor = confirm_actor_write(
        "Record Artifact Review",
        "REVIEW",
        (
            f"Artifact: {artifact.artifact_instance_id}",
            f"Outcome: {outcome}",
            f"Scoring readiness: {readiness}",
            f"Moderation requirement: {moderation}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return False
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Record Artifact Review",
        expected_snapshot_revision=current.snapshot_revision,
    )
    result = add_artifact_review(
        AddArtifactReviewRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_instance_id=artifact.artifact_instance_id,
            artifact_review_id=review_id,
            readability_judgment=readability,
            page_completeness_judgment=completeness,
            filing_judgment=filing,
            author_judgment=author,
            subject_judgment=subject,
            privacy_judgment=privacy,
            relevance_judgment=relevance,
            moderation_requirement=moderation,
            scoring_readiness=readiness,
            review_outcome=outcome,
            notes=notes,
            privacy_policy=review_privacy,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Review Recorded",
        (
            f"Review: {result.artifact_review_id}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )
    return True


def _record_review(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Record Artifact Review"
    )
    artifact = _choose_artifact(
        current, title="Record Artifact Review", write_context=write_preview
    )
    _record_review_selected(current, artifact, state)


def _review_next_artifact_summary(
    activity: ActivitySummary,
    artifact_instance_id: str,
) -> ArtifactSummary:
    """Preserve the exact-selection contract used by earlier Review-next flows."""
    matches = tuple(
        item
        for item in list_artifacts(activity.class_id, activity.activity_id)
        if item.artifact_instance_id == artifact_instance_id
    )
    if not matches:
        raise ConcordWorkflowNotFoundError(
            "The next work awaiting Review is no longer available."
        )
    if len(matches) != 1:
        raise ConcordWorkflowConflictError(
            "The next work awaiting Review is not unique."
        )
    return matches[0]


def _review_next_artifact_choice(
    activity: ActivitySummary,
    artifact_instance_id: str,
) -> TeacherArtifactChoice:
    """Select exact Review-next work from one canonical teacher projection."""
    choices = list_teacher_artifact_choices(
        activity.class_id,
        activity.activity_id,
        expected_snapshot_revision=activity.snapshot_revision,
    )
    matches = tuple(
        item
        for item in choices
        if item.summary.artifact_instance_id == artifact_instance_id
    )
    if not matches:
        raise ConcordWorkflowNotFoundError(
            "The next work awaiting Review is no longer available."
        )
    if len(matches) != 1:
        raise ConcordWorkflowConflictError(
            "The next work awaiting Review is not unique."
        )
    choice = matches[0]
    if choice.summary.snapshot_revision != activity.snapshot_revision:
        raise ConcordWorkflowConflictError(
            "Returned-work context changed. Refresh and select it again."
        )
    return choice


def _review_next(activity: ActivitySummary, state: MenuSessionContext) -> None:
    while True:
        current = _latest(activity)
        next_item = inspect_next_artifact_review(
            current.class_id,
            current.activity_id,
        )
        if next_item is None:
            show_result(
                "Review Next",
                ("No assembled Artifact is currently awaiting its first Review.",),
            )
            return

        choice = _review_next_artifact_choice(
            current,
            next_item.artifact.artifact_instance_id,
        )
        artifact = choice.summary
        context = inspect_artifact_routine_review(
            current.class_id,
            current.activity_id,
            artifact.artifact_instance_id,
        )

        if context.eligibility.quick_review_eligible:
            committed = _quick_review_selected(current, artifact, state)
        else:
            reasons = context.eligibility.exception_reasons or (
                "This Artifact requires Detailed Review.",
            )
            show_result(
                "Review Next",
                (
                    f"Selected work: {choice.label}",
                    "This next first-Review Artifact requires Detailed Review.",
                    *reasons,
                    "It will not be skipped.",
                ),
            )
            evidence_action = select_one(
                "Detailed Review - Evidence",
                ("open", "continue"),
                ("Open returned work", "Continue without opening"),
                help_text=(
                    "Open the exact returned evidence for this selected Artifact, "
                    "or continue if you have already inspected it."
                ),
            )
            if evidence_action == "open" and not _open_selected_returned_work(
                current,
                artifact,
            ):
                return
            committed = _record_review_selected(current, artifact, state)

        if not committed:
            return


def _replace_review(activity: ActivitySummary, state: MenuSessionContext) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Revise Artifact Review"
    )
    items = list_artifact_reviews(
        current.class_id,
        current.activity_id,
        include_historical=False,
        **artifact_write_kwargs(write_preview),
    )
    predecessor = select_one(
        "Revise Current Artifact Review",
        items,
        [_review_label(item) for item in items],
        help_text="Only a current Review head may receive a successor.",
    )
    if predecessor.snapshot_revision != write_preview.snapshot_revision:
        raise ConcordWorkflowConflictError(
            "Selected Review changed while choosing its successor."
        )
    replacement_id = prompt_text(
        "Revise Artifact Review",
        "Replacement Review ID",
        help_text="Create a new opaque durable Review successor identifier.",
        default=f"review_{uuid4().hex}",
    )
    correction_id = prompt_text(
        "Revise Artifact Review",
        "Correction ID",
        help_text="Create the audit record that connects predecessor and successor.",
        default=f"correction_{uuid4().hex}",
    )
    reason = prompt_text(
        "Revise Artifact Review",
        "Reason",
        help_text="State why a successor Review is being recorded.",
    )
    assert replacement_id is not None
    assert correction_id is not None
    assert reason is not None
    (
        readability,
        completeness,
        filing,
        author,
        subject,
        privacy,
        relevance,
        moderation,
        readiness,
        outcome,
        notes,
        review_privacy,
    ) = _review_values()
    actor = confirm_actor_write(
        "Revise Artifact Review",
        "REVISE",
        (
            f"Predecessor: {predecessor.artifact_review_id}",
            f"Successor: {replacement_id}",
            f"Outcome: {outcome}",
            f"Moderation requirement: {moderation}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Revise Artifact Review",
        expected_snapshot_revision=current.snapshot_revision,
    )
    result = replace_artifact_review(
        ReplaceArtifactReviewRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_review_id=predecessor.artifact_review_id,
            replacement_artifact_review_id=replacement_id,
            correction_id=correction_id,
            reason=reason,
            readability_judgment=readability,
            page_completeness_judgment=completeness,
            filing_judgment=filing,
            author_judgment=author,
            subject_judgment=subject,
            privacy_judgment=privacy,
            relevance_judgment=relevance,
            moderation_requirement=moderation,
            scoring_readiness=readiness,
            review_outcome=outcome,
            notes=notes,
            privacy_policy=review_privacy,
            correction_privacy_policy=PrivacyPolicy(
                classification="teacher_restricted"
            ),
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Review Revised",
        (
            f"Successor: {result.artifact_review_id}",
            f"Correction: {correction_id}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _launch_review_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        clear_screen()
        print_menu_header("Artifact Review")
        print("1. View current Review")
        print("2. View Review history")
        print("3. Quick Review")
        print("4. Review next")
        print("5. Detailed Review")
        print("6. Record successor / corrected Review")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Artifact Review Help",
                    (
                        "Review records explicit human evidence-readiness judgments.",
                        (
                            "Returned evidence is not automatically reviewed "
                            "or score-ready."
                        ),
                        (
                            "Review does not rewrite evidence, Authors, Subjects, "
                            "or Scores."
                        ),
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _view_current_review(activity)
            elif choice == "2":
                _view_review_history(activity)
            elif choice == "3":
                _quick_review(activity, state)
            elif choice == "4":
                _review_next(activity, state)
            elif choice == "5":
                _record_review(activity, state)
            elif choice == "6":
                _replace_review(activity, state)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Artifact Review Error")


def _evidence_requirement() -> str:
    return select_one(
        "Evidence Moderation Requirement",
        ("not_required", "required"),
        ("Not required by the evidence reference", "Required"),
        help_text=(
            "This flag is explicit evidence metadata. Current Artifact Review "
            "requirements remain independently effective."
        ),
    )


def _choose_moderation_evidence(
    activity: ActivitySummary,
    *,
    write_context: ArtifactWriteContext | None = None,
) -> EvidenceReference:
    kind = select_one(
        "Moderation Evidence",
        ("artifact", "page", "external"),
        ("Artifact Instance", "Artifact Page", "External evidence"),
        help_text="Choose the exact immutable evidence relationship to moderate.",
    )
    requirement = _evidence_requirement()
    if kind == "artifact":
        artifact = _choose_artifact(
            activity,
            title="Moderation Artifact Evidence",
            write_context=write_context,
        )
        return EvidenceReference(
            evidence_kind="artifact_instance",
            owning_system="concord",
            record_id=artifact.artifact_instance_id,
            moderation_requirement=requirement,
        )
    if kind == "page":
        pages = list_artifact_pages(
            activity.class_id,
            activity.activity_id,
            workspace_root=write_context.root if write_context else None,
        )
        page = select_one(
            "Moderation Artifact Page Evidence",
            pages,
            [
                f"{item.artifact_page_id} - page {item.page_number} "
                f"[{item.page_status}]"
                for item in pages
            ],
            help_text="Choose the exact Artifact Page evidence record.",
        )
        return EvidenceReference(
            evidence_kind="artifact_page",
            owning_system="concord",
            record_id=page.artifact_page_id,
            moderation_requirement=requirement,
        )

    evidence_kind = select_one(
        "External Evidence Type",
        ("scoreform_result", "quillan_response", "external_record"),
        ("ScoreForm result", "Quillan response", "External record"),
        help_text="Concord references external evidence without importing its package.",
    )
    owner = prompt_text(
        "External Moderation Evidence",
        "Owning system",
        help_text="Enter the lowercase source-system identifier.",
    )
    record_id = prompt_text(
        "External Moderation Evidence",
        "Record ID",
        help_text="Enter the exact source-system evidence record identifier.",
    )
    contract = prompt_text(
        "External Moderation Evidence",
        "Contract version",
        help_text="Optional immutable evidence contract/version identifier.",
        optional=True,
    )
    lineage_kind = select_one(
        "External Evidence Lineage",
        ("version", "publication"),
        ("Exact immutable source version", "Core Publication reference"),
        help_text="External evidence must preserve immutable source lineage.",
    )
    immutable_version = None
    publication = None
    if lineage_kind == "version":
        immutable_version = prompt_text(
            "External Evidence Lineage",
            "Immutable source version",
            help_text=(
                "Enter the exact immutable source revision, never latest/current."
            ),
        )
    else:
        publication_id = prompt_text(
            "External Evidence Lineage",
            "Core Publication ID",
            help_text="Enter the exact Core Publication Record identifier.",
        )
        schema_version = prompt_text(
            "External Evidence Lineage",
            "Publication schema version",
            help_text="Optional exact publication schema version.",
            optional=True,
        )
        assert publication_id is not None
        publication = CorePublicationReference(
            publication_id=publication_id,
            publication_schema_version=schema_version,
        )
    assert owner is not None and record_id is not None
    return EvidenceReference(
        evidence_kind=evidence_kind,
        owning_system=owner,
        record_id=record_id,
        contract_version=contract,
        source_publication_reference=publication,
        immutable_source_version=immutable_version,
        moderation_requirement=requirement,
    )


def _choose_moderation_subjects(
    activity: ActivitySummary,
    *,
    write_context: ArtifactWriteContext | None = None,
) -> tuple[SubjectReference, ...]:
    kind = select_one(
        "Moderation Subject Scope",
        (
            "general",
            "students",
            "group",
            "session",
            "activity",
            "artifact",
            "external",
        ),
        (
            "General evidence decision - no Subject scope",
            "One or more students",
            "Group",
            "Session",
            "Activity",
            "Artifact",
            "External record",
        ),
        help_text=(
            "Subject scope is explicit and is never inferred from Authors, "
            "Artifact Subjects, or Group Membership."
        ),
    )
    if kind == "general":
        return ()
    if kind == "students":
        students = choose_students(
            write_context.root if write_context else _require_workspace(),
            activity.class_id,
        )
        return tuple(
            SubjectReference(
                subject_kind="core_student",
                subject_id=student.student_id,
                owning_system="core",
            )
            for student in students
        )
    if kind == "group":
        groups = list_groups(
            activity.class_id,
            activity.activity_id,
            workspace_root=write_context.root if write_context else None,
        )
        group = select_one(
            "Moderation Group Scope",
            groups,
            [f"{item.label} ({item.group_id})" for item in groups],
            help_text="Choose the exact Concord Group scope.",
        )
        return (
            SubjectReference(
                subject_kind="concord_group",
                subject_id=group.group_id,
                owning_system="concord",
            ),
        )
    if kind == "session":
        sessions = list_sessions(
            activity.class_id,
            activity.activity_id,
            workspace_root=write_context.root if write_context else None,
        )
        session = select_one(
            "Moderation Session Scope",
            sessions,
            [
                f"{item.label or item.session_id} ({item.session_id})"
                for item in sessions
            ],
            help_text="Choose the exact Concord Session scope.",
        )
        return (
            SubjectReference(
                subject_kind="concord_session",
                subject_id=session.session_id,
                owning_system="concord",
            ),
        )
    if kind == "activity":
        return (
            SubjectReference(
                subject_kind="concord_activity",
                subject_id=activity.activity_id,
                owning_system="concord",
            ),
        )
    if kind == "artifact":
        artifact = _choose_artifact(
            activity,
            title="Moderation Artifact Subject Scope",
            write_context=write_context,
        )
        return (
            SubjectReference(
                subject_kind="concord_artifact_instance",
                subject_id=artifact.artifact_instance_id,
                owning_system="concord",
            ),
        )
    subject_id = prompt_text(
        "External Moderation Subject",
        "External record ID",
        help_text="Enter the exact external Subject identifier.",
    )
    owner = prompt_text(
        "External Moderation Subject",
        "Owning system",
        help_text="Enter the lowercase external owning system.",
    )
    contract = prompt_text(
        "External Moderation Subject",
        "Contract version",
        help_text="Optional external Subject contract/version.",
        optional=True,
    )
    assert subject_id is not None and owner is not None
    return (
        SubjectReference(
            subject_kind="external_record",
            subject_id=subject_id,
            owning_system=owner,
            contract_version=contract,
        ),
    )


def _moderation_values() -> tuple[str, str, str, str | None, PrivacyPolicy]:
    status = select_one(
        "Moderation Status",
        (
            "accepted",
            "accepted_with_qualification",
            "insufficient",
            "disputed",
            "rejected",
            "not_used_for_scoring",
        ),
        (
            "Accepted",
            "Accepted with qualification",
            "Insufficient",
            "Disputed",
            "Rejected",
            "Not used for scoring",
        ),
        help_text="Record the human reliability/fairness decision.",
    )
    permitted_use = select_one(
        "Moderation Permitted Use",
        (
            "support_group_score",
            "support_named_subject",
            "corroborate_only",
            "formative_only",
            "not_independently_determine_score",
            "not_be_used_for_scoring",
        ),
        (
            "Support Group Score",
            "Support named Subject",
            "Corroborate only",
            "Formative only",
            "May not independently determine Score",
            "Must not be used for scoring",
        ),
        help_text="Permission limits later evidence use; it does not create a Score.",
    )
    rationale = prompt_text(
        "Moderation Rationale",
        "Rationale",
        help_text="Record the explicit human reason for this Moderation decision.",
    )
    qualification = prompt_text(
        "Moderation Qualification",
        "Qualification",
        help_text="Required for accepted-with-qualification; optional otherwise.",
        optional=status != "accepted_with_qualification",
    )
    privacy = select_one(
        "Moderation Record Privacy",
        (
            "teacher_restricted",
            "teacher_and_subjects",
            "group_and_teacher",
            "classroom_shared",
        ),
        (
            "Teacher restricted",
            "Teacher and Subjects",
            "Group and teacher",
            "Classroom shared",
        ),
        help_text="Moderation privacy is independent from the evidence privacy.",
    )
    assert rationale is not None
    return (
        status,
        permitted_use,
        rationale,
        qualification,
        PrivacyPolicy(classification=privacy),
    )


def _moderation_label(item: ModerationSummary) -> str:
    evidence = item.evidence_reference
    state = "current" if item.is_current else "historical"
    return (
        f"{teacher_recorded_instant(item.moderated_at, kind='Moderated')} - "
        f"{evidence.evidence_kind.replace('_', ' ')} evidence - "
        f"{item.status.replace('_', ' ')} - {item.permitted_use} [{state}]"
    )


def _show_moderation(activity: ActivitySummary) -> None:
    items = list_moderation_records(
        activity.class_id,
        activity.activity_id,
        include_historical=True,
    )
    selected = select_one(
        "Moderation Decisions",
        items,
        distinguish_equal_labels(
            tuple(_moderation_label(item) for item in items),
            noun="Moderation choice",
        ),
        help_text="Choose one exact Moderation decision to inspect.",
    )
    detail = show_moderation_record(
        activity.class_id,
        activity.activity_id,
        selected.moderation_record_id,
    )
    item = detail.summary
    evidence = item.evidence_reference
    show_result(
        "Moderation Detail",
        (
            f"Decision: {item.status.replace('_', ' ')}",
            (
                "Evidence: "
                f"{evidence.evidence_kind.replace('_', ' ')} "
                f"(source: {evidence.owning_system})"
            ),
            (
                "Subject scope: "
                + (
                    ", ".join(
                        subject.subject_kind.replace("_", " ")
                        for subject in item.target_subject_references
                    )
                    or "general"
                )
            ),
            f"Status: {item.status}",
            f"Permitted use: {item.permitted_use}",
            f"Qualification: {item.qualification or '-'}",
            f"Rationale: {detail.rationale}",
            f"Privacy: {item.privacy_policy.classification}",
            f"Current: {'yes' if item.is_current else 'no'}",
        ),
    )


def _record_moderation(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(current, operation="Record Moderation")
    evidence = _choose_moderation_evidence(current, write_context=write_preview)
    subjects = _choose_moderation_subjects(current, write_context=write_preview)
    moderation_id = prompt_text(
        "Record Moderation",
        "Moderation Record ID",
        help_text="Use an opaque durable Moderation identifier.",
        default=f"moderation_{uuid4().hex}",
    )
    assert moderation_id is not None
    status, permitted_use, rationale, qualification, privacy = _moderation_values()
    actor = confirm_actor_write(
        "Record Moderation",
        "MODERATE",
        (
            (
                "Evidence: "
                f"{evidence.owning_system}:{evidence.evidence_kind}:"
                f"{evidence.record_id}"
            ),
            f"Subject scope count: {len(subjects)}",
            f"Status: {status}",
            f"Permitted use: {permitted_use}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Record Moderation",
        expected_snapshot_revision=current.snapshot_revision,
    )
    result = add_moderation_record(
        AddModerationRecordRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            moderation_record_id=moderation_id,
            target_evidence_reference=evidence,
            target_subject_references=subjects,
            status=status,
            permitted_use=permitted_use,
            rationale=rationale,
            qualification=qualification,
            privacy_policy=privacy,
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Moderation Recorded",
        (
            f"Moderation: {result.moderation_record_id}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _replace_moderation(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(current, operation="Revise Moderation")
    items = list_moderation_records(
        current.class_id,
        current.activity_id,
        include_historical=False,
        **artifact_write_kwargs(write_preview),
    )
    predecessor = select_one(
        "Revise Current Moderation",
        items,
        distinguish_equal_labels(
            tuple(_moderation_label(item) for item in items),
            noun="Moderation choice",
        ),
        help_text=(
            "Revision preserves the predecessor's exact evidence and Subject scope."
        ),
    )
    if predecessor.snapshot_revision != write_preview.snapshot_revision:
        raise ConcordWorkflowConflictError(
            "Selected Moderation changed while choosing its successor."
        )
    replacement_id = prompt_text(
        "Revise Moderation",
        "Replacement Moderation ID",
        help_text="Create a new opaque durable successor identifier.",
        default=f"moderation_{uuid4().hex}",
    )
    correction_id = prompt_text(
        "Revise Moderation",
        "Correction ID",
        help_text="Create the audit record connecting predecessor and successor.",
        default=f"correction_{uuid4().hex}",
    )
    reason = prompt_text(
        "Revise Moderation",
        "Reason",
        help_text="State why the Moderation decision is being revised.",
    )
    assert replacement_id is not None
    assert correction_id is not None
    assert reason is not None
    status, permitted_use, rationale, qualification, privacy = _moderation_values()
    actor = confirm_actor_write(
        "Revise Moderation",
        "REVISE",
        (
            f"Predecessor: {predecessor.moderation_record_id}",
            f"Successor: {replacement_id}",
            "Evidence and Subject scope: preserved exactly",
            f"New status: {status}",
            f"New permitted use: {permitted_use}",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return
    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Revise Moderation",
        expected_snapshot_revision=current.snapshot_revision,
    )
    result = replace_moderation_record(
        ReplaceModerationRecordRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            moderation_record_id=predecessor.moderation_record_id,
            replacement_moderation_record_id=replacement_id,
            correction_id=correction_id,
            reason=reason,
            target_evidence_reference=predecessor.evidence_reference,
            target_subject_references=predecessor.target_subject_references,
            status=status,
            permitted_use=permitted_use,
            rationale=rationale,
            qualification=qualification,
            privacy_policy=privacy,
            correction_privacy_policy=PrivacyPolicy(
                classification="teacher_restricted"
            ),
            expected_snapshot_revision=current.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Moderation Revised",
        (
            f"Successor: {result.moderation_record_id}",
            f"Correction: {correction_id}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _view_applicable_moderation(activity: ActivitySummary) -> None:
    evidence = _choose_moderation_evidence(activity)
    subjects = _choose_moderation_subjects(activity)
    items = list_applicable_moderation_records(
        activity.class_id,
        activity.activity_id,
        evidence,
        subject_context=subjects,
    )
    if not items:
        show_result(
            "Applicable Moderation",
            ("No current Moderation decisions apply to this exact evidence/scope.",),
        )
        return
    selected = select_one(
        "Applicable Moderation",
        items,
        distinguish_equal_labels(
            tuple(_moderation_label(item) for item in items),
            noun="Moderation choice",
        ),
        help_text=(
            "All applicable current decisions are returned; Concord does not "
            "choose one by timestamp or ID."
        ),
    )
    show_result(
        "Applicable Moderation Decision",
        (
            f"Moderation: {selected.moderation_record_id}",
            f"Status: {selected.status}",
            f"Permitted use: {selected.permitted_use}",
            f"Qualification: {selected.qualification or '-'}",
            "Rationale is available only through explicit Moderation detail.",
        ),
    )


def _launch_moderation_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        clear_screen()
        print_menu_header("Evidence Moderation")
        print("1. List / inspect Moderation decisions")
        print("2. Record Moderation")
        print("3. Record successor / revised Moderation")
        print("4. Find decisions applicable to evidence")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Moderation Help",
                    (
                        "Moderation judges reliability, fairness, and permitted use.",
                        (
                            "It does not choose a Criterion, Score target, Score, "
                            "or Grade."
                        ),
                        "Subject scope is explicit and never inferred from Authors.",
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _show_moderation(activity)
            elif choice == "2":
                _record_moderation(activity, state)
            elif choice == "3":
                _replace_moderation(activity, state)
            elif choice == "4":
                _view_applicable_moderation(activity)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Moderation Error")


@dataclass(frozen=True, slots=True)
class _AttributionProposalChoice:
    relationship_kind: str
    association_id: str
    display_label: str


def _attribution_teacher_labels(
    review: ArtifactAttributionReview,
) -> tuple[str, ...]:
    """Human labels disambiguated by display order, never by assumed recency.

    IDs remain in the typed review and exact confirmation requests, not in
    ordinary teacher-facing choice labels or headings.
    """
    labels = tuple(
        getattr(group, "teacher_work_label", None) or "Work requiring attribution"
        for group in review.artifacts
    )
    return distinguish_equal_labels(labels, noun="work")


def _attribution_proposal_choices(
    review: ArtifactAttributionReview,
) -> tuple[_AttributionProposalChoice, ...]:
    author_ids = set(review.candidate_author_ids)
    subject_ids = set(review.candidate_subject_ids)
    choices: list[_AttributionProposalChoice] = []
    for group, work_label in zip(
        review.artifacts, _attribution_teacher_labels(review), strict=True
    ):
        for author in group.authors:
            if (
                author.disposition != "candidate"
                or author.artifact_author_id not in author_ids
            ):
                continue
            label = author.reference_display_label or "Unknown"
            choices.append(
                _AttributionProposalChoice(
                    relationship_kind="author",
                    association_id=author.artifact_author_id,
                    display_label=(
                        f"{work_label} - Completed by {label} "
                        f"({author.authorship_mode.replace('_', ' ')})"
                    ),
                )
            )
        for subject in group.subjects:
            if (
                subject.disposition != "candidate"
                or subject.artifact_subject_id not in subject_ids
            ):
                continue
            label = subject.reference_display_label or "Unlabeled subject"
            choices.append(
                _AttributionProposalChoice(
                    relationship_kind="subject",
                    association_id=subject.artifact_subject_id,
                    display_label=(
                        f"{work_label} - Concerns {label} "
                        f"({subject.subject_role.replace('_', ' ')})"
                    ),
                )
            )
    return tuple(choices)


def _select_attribution_proposals(
    review: ArtifactAttributionReview,
) -> tuple[_AttributionProposalChoice, ...]:
    choices = _attribution_proposal_choices(review)
    if not choices:
        raise ConcordWorkflowValidationError(
            "No straightforward attribution proposals are available to select."
        )
    return select_many(
        "Select Attribution Proposals",
        choices,
        [item.display_label for item in choices],
        help_text=(
            "Select one or more displayed Author or Subject proposals. "
            "Only the selected relationships will be confirmed."
        ),
    )


def _commit_attribution_confirmation(
    activity: ActivitySummary,
    review: ArtifactAttributionReview,
    state: MenuSessionContext,
    *,
    artifact_author_ids: tuple[str, ...],
    artifact_subject_ids: tuple[str, ...],
    unselected_candidate_count: int,
) -> None:
    if not artifact_author_ids and not artifact_subject_ids:
        show_result(
            "Confirm Attribution",
            ("No attribution proposals were selected.",),
        )
        return

    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Confirm Attribution"
    )
    if (
        review.class_id != current.class_id
        or review.activity_id != current.activity_id
        or review.snapshot_revision != write_preview.snapshot_revision
        or review.snapshot_sha256 != write_preview.snapshot_sha256
    ):
        raise ConcordWorkflowConflictError(
            "Attribution review changed since selection. "
            "Reopen the review before confirming."
        )

    actor = confirm_actor_write(
        "Confirm Attribution",
        "CONFIRM",
        (
            f"Authors to confirm: {len(artifact_author_ids)}",
            f"Subjects to confirm: {len(artifact_subject_ids)}",
            (
                "Other straightforward proposals not selected: "
                f"{unselected_candidate_count}"
            ),
            f"Excluded for individual attention: {review.exception_count}",
            "No Author or Subject identity or relationship meaning will change.",
            "Only confirmation status will change.",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return

    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Confirm Attribution",
        expected_snapshot_revision=review.snapshot_revision,
    )
    result = batch_confirm_artifact_attribution(
        BatchConfirmArtifactAttributionRequest(
            class_id=activity.class_id,
            activity_id=activity.activity_id,
            artifact_author_ids=artifact_author_ids,
            artifact_subject_ids=artifact_subject_ids,
            expected_snapshot_revision=review.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Attribution Confirmed",
        (
            f"Authors confirmed: {result.confirmed_author_count}",
            f"Subjects confirmed: {result.confirmed_subject_count}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _confirm_selected_straightforward_attribution(
    activity: ActivitySummary,
    review: ArtifactAttributionReview,
    state: MenuSessionContext,
) -> None:
    if review.candidate_count == 0:
        show_result(
            "Select Attribution Proposals",
            ("There are no straightforward proposals available to select.",),
        )
        return

    selected = _select_attribution_proposals(review)
    artifact_author_ids = tuple(
        item.association_id for item in selected if item.relationship_kind == "author"
    )
    artifact_subject_ids = tuple(
        item.association_id for item in selected if item.relationship_kind == "subject"
    )
    _commit_attribution_confirmation(
        activity,
        review,
        state,
        artifact_author_ids=artifact_author_ids,
        artifact_subject_ids=artifact_subject_ids,
        unselected_candidate_count=review.candidate_count - len(selected),
    )


def _routine_multi_author_mode() -> str:
    values = (
        "individual_author",
        "co_author",
        "observer",
        "recorder",
    )
    return select_one(
        "Shared Authorship Mode",
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text=(
            "Every selected student receives this same straightforward "
            "Author relationship. Use Advanced tools for heterogeneous or "
            "Group-representation semantics."
        ),
    )


def _routine_multi_subject_role() -> str:
    values = ("observed_participant", "general_subject")
    return select_one(
        "Shared Subject Role",
        values,
        tuple(item.replace("_", " ").title() for item in values),
        help_text=(
            "Every selected student receives this same Subject relationship. "
            "Use Advanced tools for Group, Session, Activity, Artifact, or "
            "external-record Subjects."
        ),
    )


def _routine_add_status(*, relationship: str) -> str:
    values = ("proposed", "confirmed")
    return select_one(
        f"{relationship} Status",
        values,
        tuple(item.title() for item in values),
        help_text=(
            "Routine multi-add creates one shared straightforward state. "
            "Disputed, unresolved, or unknown cases belong in individual review."
        ),
    )


def _add_multiple_authors(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Add Several Artifact Authors"
    )
    artifact = _choose_artifact(
        current, title="Add Several Artifact Authors", write_context=write_preview
    )
    students = choose_students(write_preview.root, current.class_id)
    mode = _routine_multi_author_mode()
    status = _routine_add_status(relationship="Author Attribution")
    actor = confirm_actor_write(
        "Add Several Artifact Authors",
        "ADD",
        (
            f"Artifact: {artifact.artifact_instance_id}",
            f"Students selected: {len(students)}",
            f"Shared authorship mode: {mode.replace('_', ' ')}",
            f"Shared attribution status: {status}",
            "All selected students receive the same Author semantics.",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return

    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Add Several Artifact Authors",
        expected_snapshot_revision=artifact.snapshot_revision,
    )
    result = add_artifact_authors(
        AddArtifactAuthorsRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_instance_id=artifact.artifact_instance_id,
            student_ids=tuple(item.student_id for item in students),
            authorship_mode=mode,
            attribution_status=status,
            attribution_source="teacher",
            expected_snapshot_revision=artifact.snapshot_revision,
            actor=actor,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Authors Added",
        (
            f"Authors added: {len(result.artifact_author_ids)}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _add_multiple_subjects(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    current = _latest(activity)
    write_preview = begin_artifact_write_context(
        current, operation="Add Several Artifact Subjects"
    )
    artifact = _choose_artifact(
        current, title="Add Several Artifact Subjects", write_context=write_preview
    )
    students = choose_students(write_preview.root, current.class_id)
    role = _routine_multi_subject_role()
    status = _routine_add_status(relationship="Subject Confirmation")
    criterion_id = prompt_text(
        "Shared Subject Criterion Context",
        "Criterion ID",
        help_text=(
            "Optional existing Criterion context shared by every selected "
            "student. This does not create a Score."
        ),
        optional=True,
    )
    actor = confirm_actor_write(
        "Add Several Artifact Subjects",
        "ADD",
        (
            f"Artifact: {artifact.artifact_instance_id}",
            f"Students selected: {len(students)}",
            f"Shared Subject role: {role.replace('_', ' ')}",
            f"Shared confirmation status: {status}",
            f"Shared Criterion context: {criterion_id or '-'}",
            "All selected students receive the same Subject semantics.",
        ),
        state=state,
        legacy_confirm=confirm_write,
    )
    if actor is None:
        return

    write_context = revalidate_artifact_write_context(
        write_preview,
        operation="Add Several Artifact Subjects",
        expected_snapshot_revision=artifact.snapshot_revision,
    )
    result = add_artifact_subjects(
        AddArtifactSubjectsRequest(
            class_id=current.class_id,
            activity_id=current.activity_id,
            artifact_instance_id=artifact.artifact_instance_id,
            student_ids=tuple(item.student_id for item in students),
            subject_role=role,
            confirmation_status=status,
            assignment_source="teacher",
            expected_snapshot_revision=artifact.snapshot_revision,
            actor=actor,
            criterion_id=criterion_id,
        ),
        **artifact_write_kwargs(write_context),
    )
    show_result(
        "Artifact Subjects Added",
        (
            f"Subjects added: {len(result.artifact_subject_ids)}",
            f"Snapshot: {result.commit.snapshot_revision}",
        ),
    )


def _launch_multi_add_attribution_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        clear_screen()
        print_menu_header("Create Several Attribution Relationships")
        print("1. Add several student Authors")
        print("2. Add several student Subjects")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Create Several Attribution Relationships Help",
                    (
                        "Use this only when several students share the same "
                        "straightforward relationship semantics.",
                        "Authors and Subjects remain separate durable relationships.",
                        (
                            "Use Advanced attribution tools for heterogeneous, "
                            "Group-representation, teacher/adult, or non-student "
                            "Subject cases."
                        ),
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _add_multiple_authors(activity, state)
            elif choice == "2":
                _add_multiple_subjects(activity, state)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Attribution Multi-Add Error")


def _print_attribution_review(
    activity: ActivitySummary,
    review: ArtifactAttributionReview,
) -> None:
    clear_screen()
    print_menu_header(
        "Review Attribution", context_line=activity_context_label(activity.title)
    )
    print("Needs confirmation:")
    print(f"  Authors: {len(review.candidate_author_ids)}")
    print(f"  Subjects: {len(review.candidate_subject_ids)}")
    print()
    print(f"Needs individual attention: {review.exception_count}")
    print(f"Already confirmed: {review.confirmed_relationship_count}")
    if not review.artifacts:
        print()
        print("No current attribution requires teacher attention.")
    for group, work_label in zip(
        review.artifacts, _attribution_teacher_labels(review), strict=True
    ):
        print()
        print(f"Work: {work_label}")
        for author in group.authors:
            label = author.reference_display_label or "Unknown"
            suffix = (
                "candidate"
                if author.disposition == "candidate"
                else "individual review"
            )
            print(f"  Completed by: {label} [{author.attribution_status}; {suffix}]")
            if author.exception_code == "return_evidence_pending":
                print(
                    "    Waiting for complete routed paper; "
                    "use Collect R then S before confirming."
                )
            if author.represented_group_id is not None:
                print("    Represents an explicit Group (details in Advanced tools).")
        for subject in group.subjects:
            label = subject.reference_display_label or "Unlabeled subject"
            suffix = (
                "candidate"
                if subject.disposition == "candidate"
                else "individual review"
            )
            print(f"  Concerns: {label} [{subject.confirmation_status}; {suffix}]")
            if subject.exception_code == "return_evidence_pending":
                print(
                    "    Waiting for complete routed paper; "
                    "use Collect R then S before confirming."
                )
    print()
    print("A. Confirm all straightforward proposals")
    print("S. Select multiple proposals")
    print("C. Create several relationships")
    print("E. Review / edit attribution in Advanced tools")
    print("R. Route or review scans (shared workspace)")
    print("T. Collection status (read-only)")
    print_navigation()
    print()


def _confirm_all_straightforward_attribution(
    activity: ActivitySummary,
    review: ArtifactAttributionReview,
    state: MenuSessionContext,
) -> None:
    if review.candidate_count == 0:
        show_result(
            "Confirm Attribution",
            (
                "There are no straightforward proposed relationships to confirm.",
                (
                    "Disputed, unresolved, or invalid relationships require "
                    "individual review."
                ),
            ),
        )
        return

    _commit_attribution_confirmation(
        activity,
        review,
        state,
        artifact_author_ids=review.candidate_author_ids,
        artifact_subject_ids=review.candidate_subject_ids,
        unselected_candidate_count=0,
    )


def _launch_advanced_attribution_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        clear_screen()
        print_menu_header("Advanced Attribution Tools")
        print("1. Authors")
        print("2. Subjects")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        if navigation is ConcordMenuChoice.HELP:
            show_result(
                "Advanced Attribution Help",
                (
                    "Use these tools for adding, correcting, or inspecting "
                    "individual Author and Subject relationships.",
                    "Routine proposed confirmations belong in Review attribution.",
                ),
            )
        elif navigation is NavigationChoice.BACK:
            return
        elif choice == "1":
            _launch_author_menu(activity, state)
        elif choice == "2":
            _launch_subject_menu(activity, state)
        else:
            print(navigation_hint_with_help())
            pause_for_user()


def _launch_attribution_review_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    while True:
        try:
            review = inspect_artifact_attribution_review(
                activity.class_id,
                activity.activity_id,
            )
            _print_attribution_review(activity, review)
            choice = input("Select an option: ").strip()
            navigation = parse_menu_navigation(choice)
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Review Attribution Help",
                    (
                        "A proposed relationship is confirmable only when both "
                        "semantic checks and required routed returns pass.",
                        "Waiting for paper? Back to Collect, use R to route or "
                        "review scans, then S to refresh collection status.",
                        "Disputed, unresolved, unknown, or invalid relationships "
                        "stay visible for individual review.",
                        (
                            "Create several relationships is for homogeneous "
                            "Core-student Authors or Subjects on one Artifact."
                        ),
                        "Author and Subject remain separate relationships.",
                        "In this menu, R opens Scan Routing and T shows Collection "
                        "Status; neither action confirms attribution.",
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice.casefold() == "a":
                _confirm_all_straightforward_attribution(
                    activity,
                    review,
                    state,
                )
            elif choice.casefold() == "s":
                _confirm_selected_straightforward_attribution(
                    activity,
                    review,
                    state,
                )
            elif choice.casefold() == "c":
                _launch_multi_add_attribution_menu(activity, state)
            elif choice.casefold() == "r":
                launch_scan_routing_menu(state)
            elif choice.casefold() == "t":
                _show_collection_status(activity)
            elif choice.casefold() == "e":
                _launch_advanced_attribution_menu(activity, state)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except ConcordWorkflowConflictError:
            show_result(
                "Review Attribution Changed",
                (
                    "Attribution changed while you were reviewing it.",
                    "Review the current attribution before confirming again.",
                ),
            )
        except Exception as error:
            _handle_error(activity, error, title="Attribution Review Error")


def _show_collection_status(activity: ActivitySummary) -> None:
    """One read-only, snapshot-checked view of exact routed return progress."""
    current = _latest(activity)
    overview = inspect_teacher_collection_overview(
        current.class_id,
        current.activity_id,
        expected_snapshot_revision=current.snapshot_revision,
    )
    if not overview.items:
        show_result(
            "Collection Status",
            (
                "No Artifact work is recorded for this Activity.",
                "Prepare materials first; no returned work is inferred.",
                "Printing and classroom distribution are not tracked here.",
            ),
        )
        return

    labels = tuple(
        f"{item.label} | routed {item.routed_return_pages}/"
        f"{item.required_return_pages} | {item.stage_label}"
        for item in overview.items
    )
    chosen = select_one(
        "Collection Status — Choose Work",
        overview.items,
        labels,
        help_text=(
            "Routed pages come from current PDS2 Scan References, not generated "
            "page status. Printing/distribution is not tracked. "
            "This view does not confirm authorship, Review or Score."
        ),
    )
    show_result(
        "Collection Status",
        (
            f"Work: {chosen.label}",
            f"Routed returned pages: {chosen.routed_return_pages}/"
            f"{chosen.required_return_pages}",
            f"Routed occurrences: {chosen.routed_occurrences}",
            f"Stage: {chosen.stage_label}",
            chosen.attribution_note,
            "Printing/distribution: not tracked.",
            f"Next: {chosen.next_action}.",
            "Reading this status does not assemble, Review or Score work.",
        ),
    )


def _continue_collect_to_review(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Reopen current Review context; handoff itself records no judgment.

    No durable wizard/continuation state is created. Child B returns to Collect;
    Core-owned M/Q navigation continues to the top-level owner.
    """
    current = _latest(activity)
    if (
        current.class_id != activity.class_id
        or current.activity_id != activity.activity_id
    ):
        raise ConcordWorkflowConflictError(
            "Selected Activity changed. Reopen Collect before continuing to Review."
        )
    launch_review_work_menu(current, state)


def launch_collect_work_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Work with returned evidence without entering Review or scoring."""
    while True:
        clear_screen()
        print_menu_header(
            "Collect", context_line=activity_context_label(activity.title)
        )
        print("1. View returned work")
        print("2. Assemble returned work")
        print("3. Review attribution")
        print("4. Advanced attribution tools")
        print("O. Open returned work")
        print("V. Open a verified saved assembly version")
        print("S. Collection status (read-only)")
        print("R. Route or review scans (shared PDS workspace)")
        print("N. Continue to Review (no automatic Review)")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                clear_screen()
                print_menu_header(
                    "Collect Help", context_line=activity_context_label(activity.title)
                )
                print("Use Collect for work that has come back from students.")
                print("Assembly joins returned pages into the intended work.")
                print("Review attribution confirms straightforward proposals together.")
                print("Authors and Subjects remain separate relationships underneath.")
                print("Advanced attribution tools preserve individual management.")
                print("Collect does not Review, Moderate, or Score the work.")
                print(
                    "Route or review scans uses the shared PDS workspace. "
                    "PDS2 QR codes may route to other Activities or modules."
                )
                print("Only verified routes establish returned Artifact evidence.")
                print("Use S. Collection status after routing to refresh page counts.")
                print(
                    "Use N. Continue to Review to open the separate Review menu. "
                    "Nothing is reviewed automatically; B returns to Collect."
                )
                print(
                    "Open returned work uses your normal PDF viewer and "
                    "changes no state."
                )
                print()
                pause_for_user()
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _list_artifacts(activity)
            elif choice == "2":
                _assemble(activity, state)
            elif choice == "3":
                _launch_attribution_review_menu(activity, state)
            elif choice == "4":
                _launch_advanced_attribution_menu(activity, state)
            elif choice.upper() == "O":
                open_returned_work(activity)
            elif choice.upper() == "V":
                open_verified_assembly_version(activity)
            elif choice.casefold() == "s":
                _show_collection_status(activity)
            elif choice.casefold() == "r":
                launch_scan_routing_menu(state)
            elif choice.casefold() == "n":
                _continue_collect_to_review(activity, state)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Collect Error")


def launch_review_work_menu(
    activity: ActivitySummary,
    state: MenuSessionContext,
) -> None:
    """Review collected evidence without recording Scores."""
    while True:
        clear_screen()
        print_menu_header("Review", context_line=activity_context_label(activity.title))
        print("1. Review collected work")
        print("2. Moderation")
        print("3. Score this work")
        print("O. Open returned work")
        print("V. Open a verified saved assembly version")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                clear_screen()
                print_menu_header(
                    "Review Help", context_line=activity_context_label(activity.title)
                )
                print("Review records explicit human evidence-readiness judgments.")
                print(
                    "Moderation is a separate reliability and permitted-use decision."
                )
                print("Neither Review nor Moderation creates a Score.")
                print(
                    "Score this work starts from one explicitly selected reviewed "
                    "Artifact and keeps the Score judgment explicit."
                )
                print(
                    "Open returned work uses your normal PDF viewer and "
                    "records no Review."
                )
                print()
                pause_for_user()
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _launch_review_menu(activity, state)
            elif choice == "2":
                _launch_moderation_menu(activity, state)
            elif choice == "3":
                _score_selected_artifact(activity, state)
            elif choice.upper() == "O":
                open_returned_work(activity)
            elif choice.upper() == "V":
                open_verified_assembly_version(activity)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            continue
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error, title="Review Error")


def launch_artifact_page_menu(
    activity: ActivitySummary, state: MenuSessionContext
) -> None:
    while True:
        clear_screen()
        print_menu_header(
            "Artifact Pages", context_line=activity_context_label(activity.title)
        )
        print("1. Prepare Artifact Pages")
        print("2. List / inspect Artifact Pages")
        print("3. Render prepared pages")
        print("4. List / inspect Artifacts")
        print("5. Assemble returned Artifact")
        print("6. Authors")
        print("7. Subjects")
        print("8. Review")
        print("9. Moderation")
        print_navigation()
        print()
        choice = input("Select an option: ").strip()
        navigation = parse_menu_navigation(choice)
        try:
            if navigation is ConcordMenuChoice.HELP:
                show_result(
                    "Artifact Help",
                    (
                        "Pages carry routes; Artifacts collect physical page evidence.",
                        (
                            "Authors and Subjects remain explicit independent "
                            "relationships."
                        ),
                    ),
                )
            elif navigation is NavigationChoice.BACK:
                return
            elif choice == "1":
                _prepare(activity, state)
                return
            elif choice == "2":
                _list_pages(activity)
            elif choice == "3":
                _render(activity, state)
                return
            elif choice == "4":
                _list_artifacts(activity)
            elif choice == "5":
                _assemble(activity, state)
                return
            elif choice == "6":
                _launch_author_menu(activity, state)
            elif choice == "7":
                _launch_subject_menu(activity, state)
            elif choice == "8":
                _launch_review_menu(activity, state)
            elif choice == "9":
                _launch_moderation_menu(activity, state)
            else:
                print(navigation_hint_with_help())
                pause_for_user()
        except CancelMenuAction:
            return
        except (ReturnToMainMenu, QuitPDS, KeyboardInterrupt, EOFError):
            raise
        except Exception as error:
            _handle_error(activity, error)
            return


__all__ = [
    "launch_artifact_page_menu",
    "launch_collect_work_menu",
    "launch_review_work_menu",
    "open_returned_work",
]
