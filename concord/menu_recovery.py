"""Explicit teacher recovery workflow; never repair on discovery or inspection."""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

from pds_core.identifiers import validate_identifier
from pds_core.routes import module_work_collection_dir
from pds_core.routing_models import ModuleWorkRef
from pds_core.standards import StandardsLibrary
from pds_core.workspace import WorkspaceRootError, resolve_workspace_root

from concord.menu_context import CancelMenuAction, MenuSessionContext
from concord.menu_navigation import (
    ConcordMenuChoice,
    NavigationChoice,
    parse_menu_navigation,
)
from concord.menu_prompts import (
    choose_class,
    load_menu_standards_library,
    prompt_text,
    select_one,
    show_result,
    show_result_with_details,
    show_technical_details,
    storage_recovery_guidance,
)
from concord.menu_ui import clear_screen, print_menu_header, print_navigation
from concord.storage_errors import ConcordStorageError
from concord.storage_recovered_draft import (
    create_recovered_draft,
    prepare_recovered_draft,
)
from concord.storage_recovery_bundle import (
    ReviewBundle,
    admit_exported_review,
    complete_exported_prefix_repair,
    export_review_bundle,
    load_review_bundle,
    prepare_exported_prefix_repair,
)
from concord.storage_recovery_diagnostics import _safe_ancestors, _unsafe
from concord.storage_recovery_disposition import (
    RecoveryDisposition,
    inspect_recovery_disposition,
)
from concord.storage_recovery_guard import RecoveryGuardBusy, RecoveryGuardUnavailable
from concord.storage_recovery_journal import Filesystem, RecoveryApproval
from concord.storage_recovery_plan import RecoveryPlan, RecoveryPlanBlocked
from concord.storage_recovery_prefix import PrefixRepair, complete_prefix_repair
from concord.storage_recovery_retained import (
    load_retained_admission,
    resume_retained_recovery,
)
from concord.workflows.context import list_available_classes
from concord.workflows.errors import ConcordWorkflowError

_CUSTODY = (
    "Before continuing: close other apps that can change this Activity.",
    "Stop file sync (including OneDrive) and access from other devices.",
    "Use only a local drive. Do not continue if you cannot confirm this.",
    "You are confirming these conditions; Concord cannot verify them.",
)


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _existing_work(root: Path, class_id: str) -> tuple[ModuleWorkRef, ...]:
    """Discover exact work directories without reading marker/Activity records."""
    collection = module_work_collection_dir(root, class_id, "concord")
    _safe_ancestors(collection)
    try:
        children = tuple(collection.iterdir())
    except FileNotFoundError:
        return ()
    works: list[ModuleWorkRef] = []
    for entry in children:
        # Unsafe or non-directory entries cannot become selectable work.
        if _unsafe(entry.lstat()) or not entry.is_dir():
            raise RecoveryPlanBlocked("recovery.menu.unsupported_collection")
        work = ModuleWorkRef(
            module_id="concord", class_id=class_id, work_id=entry.name,
        )
        validate_identifier(entry.name, "work_id")
        _require(entry.name.isprintable(), "recovery.menu.invalid_work")
        works.append(work)
    return tuple(sorted(works, key=lambda item: item.work_id))


def _display(value: str | Path) -> str:
    text = str(value)
    return text if text.isprintable() else ascii(text)


def _context(root: Path, work: ModuleWorkRef) -> tuple[str, ...]:
    return (
        f"Workspace: {_display(root)}",
        f"Class: {work.class_id}",
        f"Activity ID: {work.work_id}",
    )


def _saved_work(reviewed: RecoveryDisposition) -> str:
    observed = reviewed.observation
    if not observed.stable_observation or reviewed.kind == "retry_observation":
        return "Saved work: Could not complete a reliable check."
    if observed.closure_status == "verified":
        return (
            "Saved work: Saved records verified "
            f"(revision {observed.current_revision})."
        )
    if reviewed.plan is not None and reviewed.plan.current_revision is None:
        return "Saved work: No saved revision was established by this recovery review."
    if observed.closure_status == "empty":
        return "Saved work: No saved revision was found."
    return "Saved work: Integrity could not be confirmed."


def _summary(reviewed: RecoveryDisposition) -> tuple[str, ...]:
    """Explain the observed state without exposing implementation vocabulary."""
    messages = {
        "no_interruption_observed": (
            "No interrupted save was found.",
            "No recovery is needed for the state inspected.",
            "Return to the Main Menu. This check does not guarantee "
            "that changes can be saved.",
        ),
        "review_plan": (
            "Files from a save need checking.",
            "Concord found a possible recovery procedure, but another app may "
            "still be saving this Activity.",
            "Close other apps, pause sync and check again. "
            "Then choose Save Recovery Review if still offered.",
        ),
        "review_retained": (
            "An approved recovery is waiting to finish.",
            "Concord has checked the saved recovery instructions.",
            "Review and finish recovery before trying the classroom operation again.",
        ),
        "review_prefix": (
            "An incomplete recovery file was found.",
            "Concord can finish writing this file after confirming safe access.",
            "Review and repair that file first; finishing recovery is a separate step.",
        ),
        "review_bundle": (
            "A previous recovery needs its original review file.",
            "Concord cannot verify the saved approval without that file.",
            "Choose Open Review File and locate the folder where you saved the review.",
        ),
        "standards_required": (
            "The Standards library is needed for this check.",
            "Missing Standards information does not mean records are damaged.",
            "Restore access to the applicable Standards library, then inspect again.",
        ),
        "retry_observation": (
            "The storage check could not be completed reliably.",
            "Files may have changed while Concord was inspecting them.",
            "Close other apps, stop sync and access from other devices; "
            "then inspect again.",
        ),
        "operator_required": (
            "Recovery cannot safely proceed yet.",
            "Concord has not found enough information to repair this Activity.",
            "Choose 1 for steps you can take without changing your saved work.",
        ),
    }
    status, problem, next_step = messages[reviewed.kind]
    if (reviewed.kind == "review_plan" and reviewed.plan is not None
            and reviewed.plan.mode == "pointer_cleanup"):
        status = "Files left over from saving were found."
        problem = (
            "Your saved records were verified. Concord can move these leftover "
            "files into a recovery archive without changing your saved records."
        )
    if reviewed.kind == "operator_required":
        problem = {
            "transaction_unproven": (
                "Concord found a notice left by an app that was saving this Activity. "
                "It cannot tell whether the app finished or is still using the files."
            ),
            "unsupported_namespace": (
                "Concord found files or folders it cannot safely inspect."
            ),
            "committed_history_unverified": (
                "Concord could not verify the saved record history."
            ),
            "catalog_fence": (
                "Another save may be using the Activity list. "
                "Concord cannot safely update that list yet."
            ),
            "guard_unavailable": (
                "Concord cannot confirm that two apps will not save over each other."
            ),
            "unexplained_material": (
                "Concord found files it cannot safely associate with a save."
            ),
            "initial_state_unproven": (
                "Concord cannot establish whether an earlier save exists."
            ),
            "pending_evidence_unproven": (
                "Concord cannot verify the incomplete recovery files."
            ),
        }.get(reviewed.reason, problem)
    if _draft_available(reviewed):
        next_step = "Choose 5 to see whether a new draft can be created safely."
    return (
        _saved_work(reviewed),
        f"Status: {status}",
        problem,
        "",
        "What should I do?",
        next_step,
    )


def _next_steps(reviewed: RecoveryDisposition) -> tuple[str, ...]:
    """Offer concrete troubleshooting without unsupported repair."""
    stop_other_access = (
        "1. Close other Concord and Paper Data Suite windows on this computer.",
        "2. Close any copies on other computers using this workspace.",
        "3. Pause file sync (for example, OneDrive) on every affected device.",
        "4. Return here and choose R to check again.",
    )
    if reviewed.kind == "operator_required":
        if _draft_available(reviewed):
            return (
                "1. Keep the original Activity and its files unchanged.",
                "2. Choose 5 to check for a complete setup for a new draft.",
                "3. Review the proposed setup before creating the draft.",
                "A draft does not establish whether the original save finished.",
                "If the setup cannot be verified, keep all files and backups.",
            )
        if reviewed.reason in {
            "transaction_unproven", "catalog_fence", "guard_unavailable",
            "unsupported_namespace",
        }:
            return (
                *stop_other_access,
                "If the warning remains, Concord cannot safely repair it here.",
                "Keep your saved work and any backup copies. Do not delete files.",
                "Use T only if someone helping you needs the technical details.",
            )
        if reviewed.reason == "pending_evidence_unproven":
            return (
                "1. Look for the review file you saved before starting recovery.",
                "2. Keep that file and the Activity folder unchanged.",
                "3. Choose R to check again after closing other apps and pausing sync.",
                "If recovery is still blocked, the original files must be examined.",
            )
        return (
            "1. Check that you selected the intended class, Activity and workspace.",
            "2. Look for a known-good backup from before the failed save.",
            "3. Keep both the current workspace and backup unchanged.",
            "Do not replace current files or choose a newer file by date alone.",
            "Concord cannot safely restore a backup from this screen.",
        )
    if reviewed.kind == "retry_observation":
        return stop_other_access
    if reviewed.kind == "review_plan":
        return (
            *stop_other_access,
            "5. If still offered, choose 2 to save a review in a private local folder.",
            "6. Choose 3 to open and approve the review, then 4 to finish recovery.",
            "Check the Activity before repeating the classroom operation.",
        )
    if reviewed.kind == "review_bundle":
        return (
            "1. Choose 3 and enter the folder where you saved the review.",
            "2. Choose a matching review from the list, newest first.",
            "3. Follow the repair instructions if the review is accepted.",
            "If the file is missing, look in your other private review folders.",
        )
    if reviewed.kind == "review_prefix":
        return (
            "1. Choose 4 to repair the incomplete recovery file.",
            "2. Read the result. Your approved recovery still needs to finish.",
            "3. Choose 4 again when Finish Approved Recovery is shown.",
        )
    if reviewed.kind == "review_retained":
        return (
            "1. Choose 4 to review and finish the approved recovery.",
            "2. Check the saved Activity before repeating the classroom operation.",
        )
    if reviewed.kind == "standards_required":
        return (
            "1. Return to the Main Menu and check Workspace Settings.",
            "2. Make sure this workspace's original Standards library is available.",
            "3. Return to Storage Recovery and check again.",
            "Do not substitute an unrelated Standards library.",
        )
    return ("Return to the Main Menu. No recovery action is needed for this check.",)


def _plan_lines(plan: RecoveryPlan) -> tuple[str, ...]:
    revision = (
        f"Saved revision to retain: {plan.current_revision}"
        if plan.current_revision is not None
        else "No saved revision was established by this plan."
    )
    return (
        revision,
        "Recovery protects verified saved records and keeps recovery evidence.",
        "Original recovery plan:",
        f"Files to preserve: {sum(a.kind == 'preserve_file' for a in plan.actions)}",
        "Storage protections to resolve: "
        f"{sum(a.kind == 'finalize_fence' for a in plan.actions)}",
        "Empty folders to remove: "
        f"{sum(a.kind == 'remove_empty_directory' for a in plan.actions)}",
    )


def _plan_details(plan: RecoveryPlan) -> tuple[str, ...]:
    return (
        f"Mode: {plan.mode}",
        f"Plan SHA-256: {plan.sha256}",
        f"Snapshot SHA-256: {plan.current_snapshot_sha256 or 'none'}",
        *(f"{action.kind}: {_display(action.source)} -> "
          f"{_display(action.destination or 'empty directory')}"
          for action in plan.actions),
        *(f"{e.classification}: {_display(e.relative_path)} "
          f"| bytes={e.byte_size} | SHA-256={e.sha256 or 'none'}"
          for e in plan.entries),
    )


def confirm_write(
    title: str,
    expected: str,
    lines: tuple[str, ...],
    technical_details: tuple[str, ...],
) -> bool:
    """Recovery-specific confirmation; exact evidence remains available."""
    while True:
        clear_screen()
        print_menu_header(title)
        for line in lines:
            print(line)
        print()
        print("T. Advanced technical details (for support)")
        print(f"Type {expected} to confirm, or press Enter to cancel.")
        print_navigation()
        raw = input("Confirmation: ").strip()
        navigation = parse_menu_navigation(raw)
        if navigation is ConcordMenuChoice.HELP:
            show_result("Recovery Confirmation Help", (
                "Check the Activity, saved-work status and action shown.",
                "Confirm only if you understand the action and can stop other access.",
                "Press Enter at confirmation to cancel without taking that action.",
            ))
            continue
        if navigation is NavigationChoice.BACK:
            return False
        if raw.casefold() == "t":
            show_technical_details("Advanced Recovery Diagnostics", technical_details)
            continue
        return raw.casefold() == expected.casefold()


def _prefix_details(prefix: PrefixRepair) -> tuple[str, ...]:
    return (
        f"Artifact: {prefix.relative_path}",
        f"Existing bytes: {prefix.prefix_size}; SHA-256: {prefix.prefix_sha256}",
        f"Complete bytes: {prefix.expected_size}; SHA-256: {prefix.expected_sha256}",
        f"Repair SHA-256: {prefix.sha256}",
    )


def _inspect(root: Path, work: ModuleWorkRef) -> tuple[
    RecoveryDisposition, StandardsLibrary | None
]:
    result = inspect_recovery_disposition(root, work)
    if result.kind == "standards_required":
        library = load_menu_standards_library(root)
        if library is not None:
            return inspect_recovery_disposition(
                root, work, standards_library=library,
            ), library
    return result, None


def _actor(state: MenuSessionContext) -> str:
    actor = state.require_actor()
    _require(
        actor.actor_kind == "authorized_adult",
        "recovery.menu.adult_attribution_required",
    )
    return actor.actor_id


def _current(
    root: Path, work: ModuleWorkRef, state: MenuSessionContext,
    actor: str, reviewed: RecoveryDisposition,
) -> StandardsLibrary | None:
    _require(resolve_workspace_root() == root, "recovery.menu.workspace_changed")
    _require(_actor(state) == actor, "recovery.menu.actor_changed")
    actual, library = _inspect(root, work)
    _require(actual == reviewed, "recovery.menu.review_changed")
    return library


def _filesystem() -> Filesystem | None:
    expected: Filesystem
    if sys.platform == "win32":
        expected = "ntfs"
        drive_help = (
            "In Windows, right-click the drive in File Explorer, then Properties."
        )
    elif sys.platform == "linux":
        expected = "ext4"
        drive_help = "In Linux, check the workspace drive with the Disks utility."
    else:
        return None
    entered = prompt_text(
        "Confirm Local Drive", f"Type {expected.upper()} to confirm the drive type",
        help_text="NTFS and ext4 describe how local drives store files.",
        optional=True,
        intro_lines=(
            "Check the drive where this Activity is stored, not just your computer.",
            drive_help,
            *_CUSTODY,
        ),
    )
    return expected if entered is not None and entered.casefold() == expected else None


def _export(
    root: Path, work: ModuleWorkRef, state: MenuSessionContext,
    reviewed: RecoveryDisposition,
) -> None:
    plan = reviewed.plan
    if plan is None:
        raise RecoveryPlanBlocked("recovery.menu.plan_required")
    actor = _actor(state)
    filesystem = _filesystem()
    if filesystem is None:
        return
    raw = prompt_text(
        "Save Recovery Review", "Existing private local folder outside workspace",
        help_text="The folder must exist and must not be synchronized or shared.",
        optional=True,
    )
    if raw is None:
        return
    directory = Path(raw).expanduser()
    if not confirm_write(
        "Save Recovery Review", "SAVE REVIEW",
        (*_context(root, work), *_plan_lines(plan), f"Actor: {actor}",
         f"Local drive type: {filesystem}", f"Save to: {_display(directory)}",
         "This saves a review file only. It does not start recovery.",
         *_CUSTODY),
        _plan_details(plan),
    ):
        return
    library = _current(root, work, state, actor, reviewed)
    approval = RecoveryApproval(plan.sha256, actor, True, True, filesystem)
    path = export_review_bundle(
        root, plan, approval, directory, standards_library=library,
    )
    show_result("Review File Saved", (
        f"File: {_display(path)}", "Review saved. Recovery has not been approved.",
        "Recovery has not started. Choose Open Review File to approve it.",
        "Keep this private file until recovery is complete.",
    ))


def _choose_review(
    root: Path, work: ModuleWorkRef, reviewed: RecoveryDisposition,
    library: StandardsLibrary | None, actor: str, location: Path,
) -> tuple[Path, ReviewBundle] | None:
    """Inspect only the selected folder; dates never authorize recovery."""
    _require(location.is_absolute(), "recovery.menu.absolute_review_location")
    _safe_ancestors(location.parent)
    _require(not _unsafe(location.lstat()), "recovery.menu.unsafe_review_location")
    if not location.is_dir():
        return location, load_review_bundle(root, work, location)
    _safe_ancestors(location)
    _require(
        not location.resolve(strict=True).is_relative_to(root.resolve(strict=True)),
        "recovery.menu.review_folder_outside_workspace",
    )
    matches: list[tuple[int, Path, ReviewBundle]] = []
    for path in location.glob("Concord-Recovery-*.review.json"):
        try:
            before = path.lstat()
            if _unsafe(before):
                continue
            bundle = load_review_bundle(root, work, path)
            if bundle.approval.actor != actor:
                continue
            if reviewed.kind == "review_plan":
                if bundle.plan != reviewed.plan:
                    continue
            elif reviewed.kind == "review_bundle":
                prepare_exported_prefix_repair(
                    root, work, path, standards_library=library,
                )
            else:
                continue
            if load_review_bundle(root, work, path) != bundle:
                continue
            matches.append((before.st_mtime_ns, path, bundle))
        except (ConcordStorageError, OSError, ValueError):
            continue
    if not matches:
        show_result("No Matching Review Found", (
            "No usable review for this Activity was found in that folder.",
            "Check the folder where you originally saved the review.",
            "No Activity files were changed. Do not rename or edit review files.",
        ))
        return None
    matches.sort(key=lambda item: (-item[0], item[1].name))
    choices = tuple(matches)
    labels = [
        f"{datetime.fromtimestamp(stamp / 1_000_000_000):%Y-%m-%d %H:%M:%S}"
        f" | Saved revision: {bundle.plan.current_revision or 'none'}"
        f" | {_display(path.name)}"
        for stamp, path, bundle in choices
    ]
    _, path, bundle = select_one(
        "Choose a Matching Recovery Review", choices, labels,
        help_text="Choose the review you recognize. Dates do not establish safety.",
        intro_lines=(
            "These files match the Activity and the recovery being reviewed.",
            "Listed by last-modified date and time, newest first.",
            "Choose the review you recognize; Concord checks it again before use.",
        ),
    )
    _require(load_review_bundle(root, work, path) == bundle,
             "recovery.menu.selected_review_changed")
    return path, bundle


def _open_bundle(
    root: Path, work: ModuleWorkRef, state: MenuSessionContext,
    reviewed: RecoveryDisposition, library: StandardsLibrary | None,
) -> None:
    raw = prompt_text(
        "Find Your Recovery Review", "Folder or exact review file path",
        help_text="Enter the private folder where you saved the recovery review.",
        optional=True,
        intro_lines=(
            "Concord can find matching recovery reviews for this Activity.",
            "Enter the folder you saved the review in, or its exact file path.",
            "Use a private local folder outside the workspace.",
        ),
    )
    if raw is None:
        return
    actor = _actor(state)
    selected = _choose_review(
        root, work, reviewed, library, actor, Path(raw).expanduser(),
    )
    if selected is None:
        return
    path, bundle = selected
    plan = bundle.plan
    _require(actor == bundle.approval.actor, "recovery.menu.actor_mismatch")
    common = (
        *_context(root, work), *_plan_lines(plan), f"Actor: {actor}",
        f"Local drive type to confirm: {bundle.approval.filesystem}", *_CUSTODY,
    )
    if reviewed.kind == "review_plan":
        _require(plan == reviewed.plan, "recovery.menu.bundle_plan_changed")
        if not confirm_write(
            "Approve Recovery", "APPROVE RECOVERY",
            (*common, "Record approval only. This does not run recovery."),
            (*_plan_details(plan), f"Bundle SHA-256: {bundle.bundle_sha256}"),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        admit_exported_review(
            root, work, path, reviewed_bundle_sha256=bundle.bundle_sha256,
            actor=actor, exclusive_local_custody=True, standards_library=library,
        )
        show_result("Recovery Approved", (
            "Approval saved. Recovery is waiting to be run.",
            "Choose Finish Approved Recovery when ready. No original files removed.",
        ))
    elif reviewed.kind == "review_bundle":
        prefix = prepare_exported_prefix_repair(
            root, work, path, standards_library=library,
        )
        if not confirm_write(
            "Repair Incomplete Approval", "REPAIR FILE",
            (*common, "Repair the incomplete approval file only. Recovery waits."),
            (*_plan_details(plan), f"Bundle SHA-256: {bundle.bundle_sha256}",
             *_prefix_details(prefix)),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        complete_exported_prefix_repair(
            root, work, path, prefix, reviewed_bundle_sha256=bundle.bundle_sha256,
            reviewed_repair_sha256=prefix.sha256, actor=actor,
            exclusive_local_custody=True, standards_library=library,
        )
        show_result("Incomplete File Repaired", (
            "Incomplete file repaired; recovery remains pending.",
            "Review the updated status before choosing Finish Approved Recovery.",
        ))


def _retained(
    root: Path, work: ModuleWorkRef, state: MenuSessionContext,
    reviewed: RecoveryDisposition,
) -> None:
    retained = load_retained_admission(root, work)
    plan, approval = retained.plan, retained.approval
    _require(plan == reviewed.plan, "recovery.menu.retained_plan_changed")
    actor = _actor(state)
    _require(actor == approval.actor, "recovery.menu.actor_mismatch")
    common = (
        *_context(root, work), *_plan_lines(plan), f"Actor: {actor}",
        f"Local drive type to confirm: {approval.filesystem}", *_CUSTODY,
    )
    if reviewed.kind == "review_prefix":
        prefix = reviewed.prefix
        if prefix is None:
            raise RecoveryPlanBlocked("recovery.menu.prefix_required")
        if not confirm_write(
            "Repair Incomplete Recovery File", "REPAIR FILE",
            (*common, "Repair only the incomplete file. Recovery stays pending."),
            (*_plan_details(plan), *_prefix_details(prefix)),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        complete_prefix_repair(
            root, plan, approval, prefix, reviewed_repair_sha256=prefix.sha256,
            standards_library=library,
        )
        show_result("Incomplete File Repaired", (
            "Incomplete file repaired; recovery remains pending.",
            "Review the updated status before choosing Finish Approved Recovery.",
        ))
    elif reviewed.kind == "review_retained":
        if not confirm_write(
            "Finish Approved Recovery", "FINISH RECOVERY",
            (*common, "Keep recovery evidence and protect verified saved work.",
             "Finish the approved recovery and save a record of the result.",
             "This does not repeat the interrupted classroom operation."),
            _plan_details(plan),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        result = resume_retained_recovery(
            root, work, reviewed_plan_sha256=plan.sha256, actor=actor,
            exclusive_local_custody=True, standards_library=library,
        )
        show_result_with_details("Recovery Completed", (
            "Approved recovery finished. A recovery receipt was saved.",
            "No classroom action was retried.",
            "Return to the Activity and check its saved state before trying again.",
            "The Activity index may need a separate rebuild.",
        ), (
            f"Verified receipt SHA-256: {result.completion_sha256}",
            f"Archive: {result.archive_relative_path}",
        ))


def _draft_available(reviewed: RecoveryDisposition) -> bool:
    return (
        reviewed.kind == "operator_required"
        and reviewed.reason == "initial_state_unproven"
        and reviewed.observation.transaction_phase == "publication_attempted"
    )


def _review_draft(
    root: Path, work: ModuleWorkRef, state: MenuSessionContext,
    reviewed: RecoveryDisposition,
) -> None:
    actor = _actor(state)
    library = load_menu_standards_library(root)
    try:
        draft = prepare_recovered_draft(
            root, work, actor, standards_library=library,
        )
    except RecoveryPlanBlocked:
        show_result("Recovered Draft Unavailable", (
            "Concord could not verify a complete first Activity and Session setup.",
            "If Standards were used, restore the original Standards library.",
            "Keep the original Activity unchanged. Do not delete any files.",
        ))
        return
    filesystem = _filesystem()
    if filesystem is None:
        return
    if not confirm_write(
        "Create a Recovered Draft", "CREATE DRAFT",
        (*_context(root, work),
         "Concord verified a complete first Activity and Session setup.",
         "It cannot confirm that the original save finished.",
         f"New Activity: {_display(draft.activity.title)}",
         f"New Activity ID: {draft.target.work_id}",
         f"First Session: {_display(draft.session.label or 'Session 1')}",
         f"Description: {_display(draft.activity.description or '(none)')}",
         f"Activity type: {draft.activity.activity_type}",
         f"Scoring: {draft.activity.scoring_orientation}",
         f"Standards profile: {draft.activity.standards_profile_id or '(none)'}",
         "Focus Standards: "
         + (", ".join(draft.activity.focus_standard_ids) or "(none)"),
         "The new Activity is a teacher-restricted draft with a planned Session.",
         "No old schedules, notes, external links or operating history are copied.",
         "The original Activity and all of its files stay unchanged.",
         "Check the new draft before using it. This is not a backup restore.",
         *_CUSTODY),
        (f"Review SHA-256: {draft.sha256}",
         f"Source evidence SHA-256: {draft.source_evidence_sha256}",
         f"Candidate snapshot SHA-256: {draft.source_snapshot_sha256}",
         f"Actor: {actor}"),
    ):
        return
    _current(root, work, state, actor, reviewed)
    library = load_menu_standards_library(root)
    approval = RecoveryApproval(draft.sha256, actor, True, True, filesystem)
    try:
        result = create_recovered_draft(
            root, draft, approval, standards_library=library,
        )
    except (ConcordStorageError, OSError, ValueError):
        show_result("Recovered Draft Not Confirmed", (
            "Concord could not confirm that the new draft was created.",
            f"Check Activity ID: {draft.target.work_id}",
            "If that Activity exists, inspect it in Storage Recovery before retrying.",
            "If it does not exist, return here and review the draft again.",
            "Do not delete either Activity or any recovery files.",
        ))
        return
    show_result_with_details("Recovered Draft Available", (
        "Concord found the previously created draft."
        if result.already_created else "Concord created a new independent draft.",
        "The original save is still unverified and its files are unchanged.",
        f"Open an Activity: {_display(draft.activity.title)}",
        f"Activity ID: {result.target.work_id}",
        "Check the setup before planning or collecting classroom work.",
    ), (f"Review SHA-256: {result.review_sha256}",
        f"First saved snapshot SHA-256: {result.initial_snapshot_sha256}"))


def _show_work(root: Path, work: ModuleWorkRef, state: MenuSessionContext) -> None:
    while True:
        reviewed, library = _inspect(root, work)
        clear_screen()
        print_menu_header("Storage Recovery")
        for line in _context(root, work):
            print(line)
        print()
        for line in _summary(reviewed):
            print(line)
        print()
        print("1. Show me what to do next (read-only)")
        if reviewed.kind == "review_plan":
            print("2. Save Recovery Review")
        if reviewed.kind in {"review_plan", "review_bundle"}:
            print("3. Open Review File")
        if reviewed.kind == "review_retained":
            print("4. Finish Approved Recovery")
        elif reviewed.kind == "review_prefix":
            print("4. Repair Incomplete Recovery File")
        if _draft_available(reviewed):
            print("5. Review a possible recovered draft")
        print("R. Check again (read-only)")
        print("T. Advanced technical details (for support)")
        print_navigation()
        raw = input("Select an option: ").strip()
        nav = parse_menu_navigation(raw)
        if nav is NavigationChoice.BACK:
            return
        try:
            if nav is ConcordMenuChoice.HELP:
                show_result("Storage Recovery Help", (
                    "Looking at the summary does not change your saved work.",
                    "Only supported recovery actions are shown for this Activity.",
                    "Stop other apps, sync and other-device access before recovery.",
                    "Choose 1 for steps that fit the current recovery condition.",
                    "Concord does not restore backups or retry classroom work here.",
                ))
            elif raw == "1":
                show_result("What To Do Next", _next_steps(reviewed))
            elif raw.casefold() == "r":
                continue
            elif raw.casefold() == "t":
                show_technical_details("Advanced Recovery Diagnostics", (
                    *_context(root, work),
                    f"Closure: {reviewed.observation.closure_status}",
                    f"Transaction: {reviewed.observation.transaction_phase}",
                    f"Reason: {reviewed.reason}",
                    f"Disposition: {reviewed.kind}",
                    reviewed.guidance,
                    "Private information. Share only with authorized support.",
                    *reviewed.observation.blockers,
                    *(f"{e.classification}: {_display(e.relative_path)} "
                      f"| bytes={e.byte_size} | SHA-256={e.sha256 or 'none'}"
                      for e in reviewed.observation.entries),
                    *(_plan_details(reviewed.plan) if reviewed.plan else ()),
                    *(_prefix_details(reviewed.prefix) if reviewed.prefix else ()),
                    *(f"{a.status}: {_display(a.source)}"
                      for a in (reviewed.restart.actions if reviewed.restart else ())),
                ))
            elif raw == "2" and reviewed.kind == "review_plan":
                _export(root, work, state, reviewed)
            elif raw == "3" and reviewed.kind in {"review_plan", "review_bundle"}:
                _open_bundle(root, work, state, reviewed, library)
            elif raw == "4" and reviewed.kind in {"review_retained", "review_prefix"}:
                _retained(root, work, state, reviewed)
            elif raw == "5" and _draft_available(reviewed):
                _review_draft(root, work, state, reviewed)
        except CancelMenuAction as error:
            if str(error):
                show_result("Recovery Cancelled", (
                    "Concord could not confirm who is approving this recovery.",
                    "Return to the Main Menu and review option 8, Teacher Settings.",
                    "No recovery action was approved in this review.",
                ))
            return
        except (RecoveryGuardBusy, RecoveryGuardUnavailable) as error:
            translated = storage_recovery_guidance(error)
            assert translated is not None
            show_result(*translated)
            return
        except (ConcordStorageError, WorkspaceRootError, OSError, ValueError):
            # A failed recovery may already have durable partial effects.
            show_result("Recovery Action Not Completed", (
                "Concord could not confirm that recovery finished.",
                "Some recovery steps may already have been saved.",
                "Inspect again before continuing. Do not delete files.",
            ))
            return
        # A changed selection must not redirect or continue the review.
        if resolve_workspace_root() != root:
            return


def launch_recovery_menu(state: MenuSessionContext) -> None:
    """Enter explicitly from main menu, including work lacking a readable marker."""
    try:
        root = resolve_workspace_root()
        _safe_ancestors(root)
        if not root.is_dir():
            show_result("Storage Recovery", ("No existing workspace was found.",))
            return
        classes = list_available_classes(root)
        if not classes:
            show_result("Storage Recovery", ("No existing Core classes found.",))
            return
        selected = choose_class(classes)
        works = _existing_work(root, selected.class_id)
        if not works:
            show_result("Storage Recovery", ("No existing Concord work found.",))
            return
        work = select_one(
            "Choose Activity for Recovery", works, [item.work_id for item in works],
            help_text="Activity IDs remain available even if the name cannot be read.",
            intro_lines=(f"Workspace: {_display(root)}", f"Class: {selected.class_id}"),
        )
        _require(resolve_workspace_root() == root, "recovery.menu.workspace_changed")
        _show_work(root, work, state)
    except CancelMenuAction:
        return
    except (ConcordStorageError, ConcordWorkflowError, WorkspaceRootError,
            OSError, ValueError):
        show_result("Storage Recovery Unavailable", (
            "Concord could not safely inspect the selected Activity or workspace.",
            "Check Workspace Settings and the selected Activity. Do not delete files.",
        ))
