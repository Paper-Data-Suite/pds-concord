"""Explicit teacher recovery workflow; never repair on discovery or inspection."""

from __future__ import annotations

import sys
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
    confirm_write,
    load_menu_standards_library,
    prompt_text,
    select_one,
    show_result,
    show_technical_details,
)
from concord.menu_ui import clear_screen, print_menu_header, print_navigation
from concord.storage_errors import ConcordStorageError
from concord.storage_recovery_bundle import (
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
    "Proceed only with exclusive custody on this local filesystem.",
    "Close other Concord/PDS writers; exclude legacy and remote clients.",
    "Exclude synchronization, other devices and cloud replicas.",
    "Do not recover against a concurrently synchronized workspace.",
    "This is your attestation, not a filesystem or liveness verification.",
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
        f"Activity/work ID: {work.work_id}",
    )


def _plan_lines(plan: RecoveryPlan) -> tuple[str, ...]:
    revision = (
        str(plan.current_revision) if plan.current_revision is not None
        else "No published revision established by this plan"
    )
    return (
        f"Committed revision: {revision}",
        f"Reviewed preservation actions: {len(plan.actions)}",
        "Committed academic bytes remain unchanged.",
        "Preserved evidence is retained locally; no automatic disposal.",
        f"Plan SHA-256: {plan.sha256}",
    )


def _action_lines(plan: RecoveryPlan) -> tuple[str, ...]:
    return tuple(f"{a.kind}: {_display(a.source)}" for a in plan.actions)


def _plan_details(plan: RecoveryPlan) -> tuple[str, ...]:
    return (
        f"Mode: {plan.mode}",
        f"Snapshot SHA-256: {plan.current_snapshot_sha256 or 'none'}",
        *(f"{action.kind}: {_display(action.source)} -> "
          f"{_display(action.destination or 'empty directory')}"
          for action in plan.actions),
        *(f"{e.classification}: {_display(e.relative_path)} "
          f"| bytes={e.byte_size} | SHA-256={e.sha256 or 'none'}"
          for e in plan.entries),
    )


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
    elif sys.platform == "linux":
        expected = "ext4"
    else:
        return None
    entered = prompt_text(
        "Local Recovery Filesystem", f"Type {expected.upper()} to attest",
        help_text="Only local Windows NTFS or Linux ext4 is supported.",
        optional=True,
        intro_lines=(
            "Confirm the actual filesystem, not just your operating system.",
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
        "Export Recovery Review", "EXPORT REVIEW",
        (*_context(root, work), *_plan_lines(plan), f"Actor: {actor}",
         f"Filesystem attested: {filesystem}", f"Destination: {_display(directory)}",
         "Export only. No recovery admission or academic mutation.",
         *_action_lines(plan), *_CUSTODY),
        _plan_details(plan),
    ):
        return
    library = _current(root, work, state, actor, reviewed)
    approval = RecoveryApproval(plan.sha256, actor, True, True, filesystem)
    path = export_review_bundle(
        root, plan, approval, directory, standards_library=library,
    )
    show_result("Review Bundle Saved", (
        f"File: {_display(path)}", "Review saved; recovery has NOT been admitted.",
        "Use Open Review Bundle to review and explicitly admit it.",
        "Keep this private file until recovery is complete.",
    ))


def _open_bundle(
    root: Path, work: ModuleWorkRef, state: MenuSessionContext,
    reviewed: RecoveryDisposition, library: StandardsLibrary | None,
) -> None:
    raw = prompt_text(
        "Open Review Bundle", "Exact private review file path",
        help_text="Use the original exported file for this workspace and work ID.",
        optional=True,
    )
    if raw is None:
        return
    path = Path(raw).expanduser()
    bundle = load_review_bundle(root, work, path)
    plan = bundle.plan
    actor = _actor(state)
    _require(actor == bundle.approval.actor, "recovery.menu.actor_mismatch")
    common = (
        *_context(root, work), *_plan_lines(plan), f"Actor: {actor}",
        f"Confirm actual local filesystem: {bundle.approval.filesystem}",
        f"Bundle SHA-256: {bundle.bundle_sha256}", *_CUSTODY,
    )
    if reviewed.kind == "review_plan":
        _require(plan == reviewed.plan, "recovery.menu.bundle_plan_changed")
        if not confirm_write(
            "Admit Reviewed Recovery", "ADMIT RECOVERY",
            (*common, "Persist authorization only. Resume is a separate action.",
             *_action_lines(plan)),
            _plan_details(plan),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        admit_exported_review(
            root, work, path, reviewed_bundle_sha256=bundle.bundle_sha256,
            actor=actor, exclusive_local_custody=True, standards_library=library,
        )
        show_result("Recovery Admitted", (
            "Authorization recorded; recovery remains pending.",
            "Inspect again and explicitly resume. No original files removed.",
        ))
    elif reviewed.kind == "review_bundle":
        prefix = prepare_exported_prefix_repair(
            root, work, path, standards_library=library,
        )
        if not confirm_write(
            "Repair Incomplete Admission", "REPAIR PREFIX",
            (*common, "Complete only verified missing bytes. Do not release fences.",
             f"Repair SHA-256: {prefix.sha256}"),
            (*_plan_details(plan), *_prefix_details(prefix)),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        complete_exported_prefix_repair(
            root, work, path, prefix, reviewed_bundle_sha256=bundle.bundle_sha256,
            reviewed_repair_sha256=prefix.sha256, actor=actor,
            exclusive_local_custody=True, standards_library=library,
        )
        show_result("Prefix Completed", (
            "Incomplete artifact repaired; recovery remains pending.",
            "Inspect again before any separate resume.",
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
        f"Confirm actual local filesystem: {approval.filesystem}", *_CUSTODY,
    )
    if reviewed.kind == "review_prefix":
        prefix = reviewed.prefix
        if prefix is None:
            raise RecoveryPlanBlocked("recovery.menu.prefix_required")
        if not confirm_write(
            "Complete Verified Prefix", "REPAIR PREFIX",
            (*common, "Complete only verified missing bytes; fences remain.",
             f"Repair SHA-256: {prefix.sha256}"),
            (*_plan_details(plan), *_prefix_details(prefix)),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        complete_prefix_repair(
            root, plan, approval, prefix, reviewed_repair_sha256=prefix.sha256,
            standards_library=library,
        )
        show_result("Prefix Completed", (
            "Incomplete artifact repaired; recovery remains pending.",
            "Inspect again before any separate resume.",
        ))
    elif reviewed.kind == "review_retained":
        if not confirm_write(
            "Resume Reviewed Recovery", "RESUME RECOVERY",
            (*common, "Preserve reviewed evidence, reconcile only approved paths,",
             "and archive the verified receipt before releasing the write gate.",
             "This does not repeat the interrupted classroom operation.",
             *_action_lines(plan)),
            _plan_details(plan),
        ):
            return
        library = _current(root, work, state, actor, reviewed)
        result = resume_retained_recovery(
            root, work, reviewed_plan_sha256=plan.sha256, actor=actor,
            exclusive_local_custody=True, standards_library=library,
        )
        show_result("Recovery Completed", (
            f"Verified receipt SHA-256: {result.completion_sha256}",
            f"Archive: {result.archive_relative_path}",
            "Reviewed recovery is complete. No classroom action was retried.",
            "Inspect saved Activity state before repeating any operation.",
            "The derived catalog may require a separate rebuild.",
        ))


def _show_work(root: Path, work: ModuleWorkRef, state: MenuSessionContext) -> None:
    while True:
        reviewed, library = _inspect(root, work)
        clear_screen()
        print_menu_header("Storage Recovery")
        for line in _context(root, work):
            print(line)
        print()
        print(reviewed.guidance)
        print(f"Disposition: {reviewed.kind}")
        if reviewed.plan is not None:
            for line in _plan_lines(reviewed.plan):
                print(line)
        print("1. Inspect recovery details (read-only)")
        if reviewed.kind == "review_plan":
            print("2. Export reviewed plan")
        if reviewed.kind in {"review_plan", "review_bundle"}:
            print("3. Open Review Bundle")
        if reviewed.kind in {"review_retained", "review_prefix"}:
            print("4. Review retained recovery action")
        if reviewed.restart is not None:
            print(f"Recovery phase: {reviewed.restart.phase}")
        print_navigation()
        raw = input("Select an option: ").strip()
        nav = parse_menu_navigation(raw)
        if nav is NavigationChoice.BACK:
            return
        try:
            if nav is ConcordMenuChoice.HELP:
                show_result("Storage Recovery Help", (
                    "Inspection never modifies storage. Recovery is work-scoped.",
                    "Only reviewed actions are offered. Unproven evidence stays.",
                    "Use protected local storage and exclude all competing writers.",
                    "No automatic backup restoration or classroom operation retry.",
                ))
            elif raw == "1":
                show_technical_details("Recovery Evidence", (
                    *_context(root, work),
                    f"Closure: {reviewed.observation.closure_status}",
                    f"Transaction: {reviewed.observation.transaction_phase}",
                    f"Reason: {reviewed.reason}",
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
        except CancelMenuAction as error:
            if str(error):
                show_result("Recovery Cancelled", (
                    "Attribution is unavailable or changed. Review Teacher Settings.",
                    "No recovery action has been authorized by this review.",
                ))
            return
        except (ConcordStorageError, WorkspaceRootError, OSError, ValueError):
            # A failed recovery may already have durable partial effects.
            show_result("Recovery Action Not Completed", (
                "Recovery could not be confirmed complete. Preserve all evidence.",
                "Reinspect before any further action. Do not clear fences manually.",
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
            help_text="IDs are used even if the Activity marker cannot be read.",
            intro_lines=(f"Workspace: {_display(root)}", f"Class: {selected.class_id}"),
        )
        _require(resolve_workspace_root() == root, "recovery.menu.workspace_changed")
        _show_work(root, work, state)
    except CancelMenuAction:
        return
    except (ConcordStorageError, ConcordWorkflowError, WorkspaceRootError,
            OSError, ValueError):
        show_result("Storage Recovery Unavailable", (
            "The selected workspace or evidence could not be safely inspected.",
            "Preserve evidence and obtain operator review before attempting recovery.",
        ))
