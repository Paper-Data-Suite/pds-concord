"""Explicit Concord consumer boundary for the released Core Notes menu."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from types import ModuleType
from uuid import uuid4

from pds_core.workspace import WorkspaceRootError, resolve_workspace_root

from concord.menu_context import MenuSessionContext
from concord.menu_navigation import QuitPDS, ReturnToMainMenu
from concord.menu_prompts import show_result
from concord.workflows.context import require_core_class
from concord.workflows.errors import ConcordWorkflowError

_REQUIRED = frozenset(
    {"terminal.notes_command.v1", "notes.records.v1", "notes.menu.v1"}
)


def _interactive() -> bool:
    try:
        return bool(sys.stdin.isatty() and sys.stdout.isatty())
    except (AttributeError, OSError):
        return False


@dataclass(frozen=True, slots=True)
class NotesBoundary:
    """Only admitted public interfaces; no Notes state or parsing of our own."""

    commands: ModuleType
    context: ModuleType
    menus: ModuleType

    def handle(
        self,
        raw: str,
        state: MenuSessionContext,
        *,
        expected_root: Path | None = None,
        class_id: str | None = None,
        activity_id: str | None = None,
    ) -> bool:
        if not _interactive():
            return False
        command = self.commands.parse_shared_teacher_command(
            raw,
            prompt_kind=self.commands.PromptKind.MENU_CHOICE,
            interactive=True,
            allow_notes=True,
        )
        if command is not self.commands.SharedTeacherCommand.NOTES:
            return False

        try:
            root = resolve_workspace_root()
            if expected_root is not None and root != expected_root:
                raise WorkspaceRootError("Workspace selection changed.")
            if class_id is not None:
                require_core_class(root, class_id)
            work = (
                self.context.TeacherWorkReference("concord", "activity", activity_id)
                if activity_id is not None
                else None
            )
            request = self.context.SharedTeacherMenuRequest(
                caller_application="Concord",
                return_token=uuid4().hex,
                context=self.context.TeacherContextHint(
                    class_id=class_id,
                    work=work,
                    display_label=(
                        "Concord Activity" if work is not None else "Concord Main Menu"
                    ),
                ),
            )
        except (WorkspaceRootError, ConcordWorkflowError, TypeError, ValueError):
            state.invalidate_actor()
            show_result(
                "Notes & Tasks",
                (
                    "The selected workspace or Activity context is unavailable.",
                    "Reopen the Activity before continuing. No Notes call was made.",
                ),
            )
            raise ReturnToMainMenu from None

        # Leave workspace_root unset: Core follows the active selection and
        # detects selection changes during the call. The caller compares its
        # own pre/post selection; a token is not authority.
        try:
            result = self.menus.run_notes_tasks_menu(
                request,
                read_line=input,
                output=sys.stdout,
                error_output=sys.stderr,
                interactive=True,
            )
        except (ReturnToMainMenu, QuitPDS):
            raise
        except Exception:
            show_result(
                "Notes & Tasks",
                (
                    "Notes outcome could not be confirmed.",
                    "Inspect Notes in the selected workspace before retrying.",
                ),
            )
            raise ReturnToMainMenu from None
        finally:
            state.invalidate_actor()

        c = self.context
        if (
            not isinstance(result, c.SharedTeacherMenuResult)
            or result.return_token != request.return_token
        ):
            show_result(
                "Notes & Tasks",
                (
                    "Notes return could not be verified.",
                    "Inspect Notes before retrying; reopen the Activity.",
                ),
            )
            raise ReturnToMainMenu

        durability = result.durability
        messages: list[str] = []
        if durability is c.TeacherDurability.COMMITTED:
            messages.append("Core confirms that Notes changes were saved.")
        elif durability is c.TeacherDurability.PARTIAL:
            messages.append(
                "Core reports partial success. Inspect Notes before retrying."
            )
        elif durability is c.TeacherDurability.INDETERMINATE:
            messages.append(
                "Notes outcome is uncertain. Inspect Notes before retrying."
            )
        if result.exit is c.TeacherMenuExit.UNAVAILABLE:
            messages.append(
                "Core Notes & Tasks is unavailable. No changes were reported."
            )
        elif result.exit is c.TeacherMenuExit.FAILED:
            messages.append(
                "Core Notes & Tasks reported a failure. Review before retrying."
            )

        try:
            same_workspace = resolve_workspace_root() == root
        except WorkspaceRootError:
            same_workspace = False
        safe_scopes = result.change_scopes.issubset({c.TeacherChangeScope.NOTES})
        if not same_workspace or not safe_scopes:
            messages.append(
                "Workspace or classroom context changed. Reopen the Activity."
            )
        if messages:
            show_result("Notes & Tasks Result", tuple(messages))

        if result.exit is c.TeacherMenuExit.QUIT:
            raise QuitPDS
        if (
            result.exit is c.TeacherMenuExit.MAIN_MENU
            or not same_workspace
            or not safe_scopes
            or durability
            in (
                c.TeacherDurability.PARTIAL,
                c.TeacherDurability.INDETERMINATE,
            )
        ):
            raise ReturnToMainMenu
        return True


def notes_boundary() -> NotesBoundary | None:
    """Offer Notes only at an explicitly opted-in interactive choice screen."""
    if not _interactive():
        return None
    try:
        contract = import_module("pds_core.teacher_experience")
    except ModuleNotFoundError as error:
        if (
            error.name == "pds_core.teacher_experience"
            and version("pds-core") == "0.6.6"
        ):
            return None
        print("Shared Notes unavailable: Core contract import failed.")
        return None
    except ImportError:
        print("Shared Notes unavailable: Core contract import failed.")
        return None
    declare = getattr(contract, "get_teacher_experience_capabilities", None)
    if getattr(
        contract, "TEACHER_EXPERIENCE_CONTRACT_VERSION", None
    ) != "1" or not callable(declare):
        print("Shared Notes unavailable: unsupported Core contract.")
        return None
    declared = declare()
    if type(declared) is not frozenset or not _REQUIRED.issubset(declared):
        print("Shared Notes unavailable: required Core capabilities not declared.")
        return None
    try:
        commands = import_module("pds_core.teacher_commands")
        context = import_module("pds_core.teacher_context")
        menus = import_module("pds_core.teacher_menus")
        records = import_module("pds_core.notes_records")
    except ImportError:
        print("Shared Notes unavailable: Core public interface import failed.")
        return None
    if not all(
        (
            callable(getattr(commands, "parse_shared_teacher_command", None)),
            hasattr(getattr(commands, "PromptKind", None), "MENU_CHOICE"),
            hasattr(getattr(commands, "SharedTeacherCommand", None), "NOTES"),
            callable(getattr(context, "SharedTeacherMenuRequest", None)),
            callable(getattr(context, "SharedTeacherMenuResult", None)),
            callable(getattr(context, "TeacherContextHint", None)),
            callable(getattr(context, "TeacherWorkReference", None)),
            hasattr(context, "TeacherMenuExit"),
            hasattr(context, "TeacherDurability"),
            hasattr(context, "TeacherChangeScope"),
            callable(getattr(menus, "run_notes_tasks_menu", None)),
            callable(getattr(records, "NoteRecord", None)),
        )
    ):
        print("Shared Notes unavailable: invalid Core public interface.")
        return None
    print(":notes. Notes & Tasks")
    return NotesBoundary(commands, context, menus)
