"""#153 F: real Core Notes round trips at two audited safe boundaries."""

from __future__ import annotations

import ast
import importlib
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from types import ModuleType

import pytest
from pds_core.class_metadata import (
    create_class_metadata,
    write_class_metadata_for_class,
)
from pds_core.workspace import ensure_workspace_root

import concord.menu as menu
import concord.menu_activity as activity_menu
import concord.menu_notes as notes
from concord.menu_context import MenuSessionContext
from concord.menu_navigation import QuitPDS, ReturnToMainMenu
from concord.menu_prompts import confirm_write, prompt_text
from concord.workflows import (
    CreateActivityContextRequest,
    WorkflowActor,
    create_activity_context,
    show_activity,
)

ACTOR = WorkflowActor(actor_id="teacher-test")


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = ensure_workspace_root(tmp_path / "workspace")
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    return root


def _inputs(monkeypatch: pytest.MonkeyPatch, *choices: str) -> None:
    values = iter(choices)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(values))


def _modern(monkeypatch: pytest.MonkeyPatch) -> None:
    if version("pds-core") == "0.6.6":
        pytest.skip("Actual Notes capability requires Core 0.6.7.")
    # Explicit synthetic interactive caller; actual Core parser, controller,
    # workspace, persistence and typed return are never substituted.
    monkeypatch.setattr(notes, "_interactive", lambda: True)


def _records(root: Path):
    return importlib.import_module("pds_core.notes_storage").list_notes(root)


def _activity(root: Path):
    write_class_metadata_for_class(
        root,
        create_class_metadata(
            "class-1",
            "2026-2027",
            created_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
        ),
    )
    create_activity_context(
        CreateActivityContextRequest(
            class_id="class-1",
            activity_id="activity-1",
            title="Synthetic lesson",
            activity_type="project",
            scoring_orientation="evidence_only",
            session_id="session-1",
            actor=ACTOR,
        ),
        workspace_root=root,
    )
    return show_activity("class-1", "activity-1", workspace_root=root).summary


def test_only_two_controller_opt_ins() -> None:
    package = Path(__file__).resolve().parents[1] / "concord"
    found = []
    for path in sorted(package.glob("menu*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                if any(
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Name)
                    and call.func.id == "notes_boundary"
                    for call in ast.walk(node)
                ):
                    found.append((path.name, node.name))
    assert found == [
        ("menu.py", "_main_menu_once"),
        ("menu_activity.py", "launch_activity_context_menu"),
    ]


def test_field_and_confirmation_isolation(monkeypatch: pytest.MonkeyPatch) -> None:
    _inputs(monkeypatch, ":notes", ":notes")
    assert prompt_text("Title", "Title", help_text="Enter text") == ":notes"
    assert not confirm_write("Confirm", "SAVE", ("Synthetic",))


def test_noninteractive_never_loads_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(notes, "_interactive", lambda: False)

    def forbidden(_name):
        pytest.fail("Noninteractive capability lookup")

    monkeypatch.setattr(notes, "import_module", forbidden)
    assert notes.notes_boundary() is None


def test_genuine_release_advertisement(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(notes, "_interactive", lambda: True)
    boundary = notes.notes_boundary()
    if version("pds-core") == "0.6.6":
        assert boundary is None
        assert ":notes" not in capsys.readouterr().out
    else:
        assert boundary is not None
        assert ":notes. Notes & Tasks" in capsys.readouterr().out


@pytest.mark.parametrize("failure", ("missing", "token", "version"))
def test_broken_contract_does_not_advertise_notes(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    failure: str,
) -> None:
    monkeypatch.setattr(notes, "_interactive", lambda: True)
    monkeypatch.setattr(notes, "version", lambda _name: "0.6.7")
    contract = ModuleType("pds_core.teacher_experience")
    contract.TEACHER_EXPERIENCE_CONTRACT_VERSION = "2" if failure == "version" else "1"
    contract.get_teacher_experience_capabilities = lambda: frozenset(
        {"terminal.notes_command.v1"}
    )

    def load(name):
        if failure == "missing":
            raise ModuleNotFoundError("private diagnostic", name=name)
        return contract

    monkeypatch.setattr(notes, "import_module", load)
    assert notes.notes_boundary() is None
    output = capsys.readouterr().out
    assert "Shared Notes unavailable:" in output
    assert ":notes. Notes & Tasks" not in output
    assert "private diagnostic" not in output


@pytest.mark.parametrize("raw", (":notes extra", ":note", "N", "H", "B", "M", "Q"))
def test_real_parser_leaves_other_choices_untouched(
    monkeypatch: pytest.MonkeyPatch, raw: str
) -> None:
    _modern(monkeypatch)
    boundary = notes.notes_boundary()
    assert boundary is not None
    assert not boundary.handle(raw, MenuSessionContext(actor=ACTOR))


def test_real_root_capture_and_return(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _modern(monkeypatch)
    state = MenuSessionContext(actor=ACTOR)
    _inputs(monkeypatch, " :NoTeS ", "1", "1", ":notes", "Q", ":save", "b", "")
    assert menu._main_menu_once(state)
    records = _records(workspace)
    assert len(records) == 1
    assert records[0].text == ":notes\nQ"
    assert records[0].context is None
    assert state.actor is None
    assert "Core confirms that Notes changes were saved." in capsys.readouterr().out


@pytest.mark.parametrize("choice", ("b", ":cancel", "m", "q"))
def test_real_cancel_and_exit_no_write(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, choice: str
) -> None:
    _modern(monkeypatch)
    if choice == ":cancel":
        _inputs(monkeypatch, ":notes", "1", "1", "discard", ":cancel", "b")
    else:
        _inputs(monkeypatch, ":notes", choice)
    state = MenuSessionContext(actor=ACTOR)
    if choice in ("m", "q"):
        with pytest.raises(ReturnToMainMenu if choice == "m" else QuitPDS):
            menu._main_menu_once(state)
    else:
        assert menu._main_menu_once(state)
    assert not _records(workspace)
    assert state.actor is None


def test_real_activity_capture_and_refresh(
    workspace: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _modern(monkeypatch)
    activity = _activity(workspace)
    _inputs(monkeypatch, ":notes", "1", "1", "y", "lesson idea", ":save", "b", "", "b")
    state = MenuSessionContext(actor=ACTOR)
    activity_menu.launch_activity_context_menu(activity, state)
    records = _records(workspace)
    assert len(records) == 1
    assert records[0].context.class_id == "class-1"
    assert records[0].context.module_id == "concord"
    assert records[0].context.work_id == "activity-1"
    assert state.actor is None
    assert show_activity("class-1", "activity-1").summary == activity
    assert capsys.readouterr().out.count("Activity Tasks") == 2


def test_real_workspace_switch_discards_activity(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _modern(monkeypatch)
    activity = _activity(workspace)
    other = ensure_workspace_root(tmp_path / "other")
    choices = iter((":notes", "b", ""))

    def read(_prompt=""):
        choice = next(choices)
        if choice == "b":
            monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(other))
        return choice

    monkeypatch.setattr("builtins.input", read)
    with pytest.raises(ReturnToMainMenu):
        activity_menu.launch_activity_context_menu(activity, MenuSessionContext())
    assert not _records(workspace)
    assert not _records(other)


def test_real_unavailable_workspace_has_no_hidden_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _modern(monkeypatch)
    missing = tmp_path / "missing"
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(missing))
    _inputs(monkeypatch, ":notes", "")
    assert menu._main_menu_once(MenuSessionContext())
    assert not missing.exists()
    assert "reported a failure" in capsys.readouterr().out
