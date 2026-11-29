"""Small presentation helpers for Concord teacher-facing terminal menus."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from importlib import import_module
from importlib.metadata import version
from types import ModuleType
from typing import TypeVar

from concord.menu_navigation import navigation_labels_with_help

T = TypeVar("T")
PAGE_SIZE = 10


def clear_screen() -> None:
    """Clear an interactive terminal, but never captured/noninteractive output."""
    try:
        interactive = sys.stdin.isatty() and sys.stdout.isatty()
    except (AttributeError, OSError):
        interactive = False
    if interactive:
        os.system("cls" if os.name == "nt" else "clear")


def pause_for_user(message: str = "Press Enter to continue...") -> None:
    """Pause only inside the teacher-facing interactive surface."""
    input(message)


def _core_header_module() -> tuple[ModuleType | None, str | None]:
    """Admit the released public capability, not a replacement renderer."""
    try:
        contract = import_module("pds_core.teacher_experience")
    except ModuleNotFoundError as error:
        if (
            error.name == "pds_core.teacher_experience"
            and version("pds-core") == "0.6.6"
        ):
            return None, None
        return None, "Shared header unavailable: Core contract import failed."
    except ImportError:
        return None, "Shared header unavailable: Core contract import failed."
    if getattr(contract, "TEACHER_EXPERIENCE_CONTRACT_VERSION", None) != "1":
        return None, "Shared header unavailable: unsupported Core contract."
    capabilities = getattr(contract, "get_teacher_experience_capabilities", None)
    if not callable(capabilities):
        return None, "Shared header unavailable: invalid Core capability declaration."
    declared = capabilities()
    if type(declared) is not frozenset or "terminal.header.v1" not in declared:
        return None, "Shared header unavailable: Core header capability not declared."
    try:
        renderer = import_module("pds_core.teacher_ui")
    except ImportError:
        return None, "Shared header unavailable: Core renderer import failed."
    if not all(
        callable(getattr(renderer, name, None))
        for name in ("TeacherScreenHeader", "print_teacher_header")
    ):
        return None, "Shared header unavailable: invalid Core renderer interface."
    return renderer, None


def activity_context_label(title: str) -> str:
    """Select a compact display hint from an already selected Activity title.

    This is caller content selection, not a terminal renderer or a freshness
    check. Do not promote multiline, nonprinting or blank record text into
    a header, including on the pre-contract presentation path.
    """
    if not title.strip() or not title.isprintable() or len(title) > 120:
        return "Activity label unavailable"
    return f"Activity: {title}"


def print_menu_header(
    title: str | None = None, *, context_line: str | None = None
) -> None:
    """Delegate header validation and rendering to Core when available."""
    screen_title = title or "Main Menu"
    renderer, unavailable = _core_header_module()
    if renderer is None:
        # Pre-contract presentation remains supported. Broken/incomplete
        # contracts are explicitly distinguished from genuine 0.6.6.
        print("Concord")
        print(screen_title)
        if context_line:
            print(context_line)
        if unavailable:
            print(unavailable)
    else:
        try:
            header = renderer.TeacherScreenHeader("Concord", screen_title, context_line)
        except (TypeError, ValueError):
            # Do not echo rejected labels or bypass Core validation.
            header = renderer.TeacherScreenHeader("Concord", "Teacher Menu")
            renderer.print_teacher_header(header, output=sys.stdout)
            print("Screen label unavailable: invalid header text.")
        else:
            renderer.print_teacher_header(header, output=sys.stdout)
    print()


def print_navigation(
    *,
    help: bool = True,
    back: bool = True,
    main_menu: bool = True,
    quit: bool = True,
) -> None:
    """Print enabled teacher-menu navigation commands."""
    for label in navigation_labels_with_help(
        help=help,
        back=back,
        main_menu=main_menu,
        quit=quit,
    ):
        print(label)


def page_count(item_count: int, *, page_size: int = PAGE_SIZE) -> int:
    """Return at least one page for deterministic menu pagination."""
    if page_size < 1:
        raise ValueError("page_size must be positive.")
    return max(1, (item_count + page_size - 1) // page_size)


def page_items(
    items: Sequence[T],
    page_index: int,
    *,
    page_size: int = PAGE_SIZE,
) -> tuple[T, ...]:
    """Return one deterministic page of items."""
    pages = page_count(len(items), page_size=page_size)
    if page_index < 0 or page_index >= pages:
        raise ValueError("page_index is outside the available range.")
    start = page_index * page_size
    return tuple(items[start : start + page_size])
