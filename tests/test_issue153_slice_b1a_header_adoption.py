"""#153 B1a: the installed public Core header boundary and legacy fallback."""

from __future__ import annotations

import importlib.metadata
from types import ModuleType

import pytest

import concord.menu as menu
import concord.menu_prompts as prompts
import concord.menu_ui as ui
from concord.menu_context import MenuSessionContext


def _released_header_required() -> None:
    if importlib.metadata.version("pds-core") == "0.6.6":
        pytest.skip("Installed Core 0.6.6 is the pre-contract compatibility baseline.")


def test_root_uses_actual_task_title(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "q")
    monkeypatch.setattr(menu, "new_menu_session", MenuSessionContext)
    assert menu.launch_menu() == 0
    assert capsys.readouterr().out.startswith("Concord\nMain Menu\n\n")


@pytest.mark.parametrize("title", ("Activity Summary", "Activity Write Conflict"))
def test_actual_core_prints_plain_header_with_context(
    capsys: pytest.CaptureFixture[str], title: str
) -> None:
    _released_header_required()
    ui.print_menu_header(title, context_line="Synthetic classroom")
    assert capsys.readouterr().out == (f"Concord\n{title}\nSynthetic classroom\n\n")


def test_actual_core_rejects_terminal_active_header(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _released_header_required()
    ui.print_menu_header("Injected\x1b[31m\nOther identity")
    output = capsys.readouterr().out
    assert output.startswith("Concord\nTeacher Menu\n")
    assert "invalid header text" in output
    assert "\x1b" not in output
    assert "Injected" not in output
    assert "Other identity" not in output


def test_actual_core_rejects_invalid_context(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _released_header_required()
    ui.print_menu_header("Review", context_line="Invalid\u2028context")
    output = capsys.readouterr().out
    assert "invalid header text" in output
    assert "Invalid" not in output


def test_precontract_fallback_is_not_broken_contract(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing(name: str) -> ModuleType:
        raise ModuleNotFoundError(name, name=name)

    monkeypatch.setattr(ui, "import_module", missing)
    monkeypatch.setattr(ui, "version", lambda _name: "0.6.6")
    ui.print_menu_header("Review", context_line="Synthetic classroom")
    assert capsys.readouterr().out == "Concord\nReview\nSynthetic classroom\n\n"


@pytest.mark.parametrize("missing_name", ("pds_core.teacher_experience", "dependency"))
def test_broken_contract_is_reported_not_mislabeled_as_precontract(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing_name: str,
) -> None:
    def missing(_name: str) -> ModuleType:
        raise ModuleNotFoundError("private path", name=missing_name)

    monkeypatch.setattr(ui, "import_module", missing)
    monkeypatch.setattr(ui, "version", lambda _name: "0.6.7")
    ui.print_menu_header("Review")
    output = capsys.readouterr().out
    assert "Core contract import failed" in output
    assert "private path" not in output


@pytest.mark.parametrize("contract_version", ("2", "1"))
def test_unsupported_or_unadvertised_header_is_truthfully_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    contract_version: str,
) -> None:
    contract = ModuleType("pds_core.teacher_experience")
    contract.TEACHER_EXPERIENCE_CONTRACT_VERSION = contract_version
    contract.get_teacher_experience_capabilities = lambda: frozenset()
    monkeypatch.setattr(ui, "import_module", lambda _name: contract)
    ui.print_menu_header("Review")
    output = capsys.readouterr().out
    assert "Shared header unavailable:" in output


def test_nested_result_uses_header_without_changing_acknowledgment(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "")
    prompts.show_result("Synthetic Result", ("No changes were needed.",))
    assert capsys.readouterr().out == (
        "Concord\nSynthetic Result\n\nNo changes were needed.\n\n"
    )


def test_status_intro_stays_out_of_header_and_help_keeps_context(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = iter(("h", "", "1"))
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    assert (
        prompts.select_one(
            "Edit Activity Status",
            ("draft",),
            ("Draft",),
            help_text="Choose the current status.",
            intro_lines=("Activity: Synthetic", "Activity ID: synthetic"),
        )
        == "draft"
    )
    output = capsys.readouterr().out
    assert output.count("Activity ID: synthetic") == 3
    assert "Concord\nEdit Activity Status Help\n\n" in output
    assert "invalid header text" not in output
