"""#153 B1c: selected Activity context on subordinate teacher screens."""

from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest

import concord.menu_activity as activity_menu
import concord.menu_artifact as artifact_menu
import concord.menu_group as group_menu
import concord.menu_guided_activity as guided_menu
import concord.menu_packet_generation as packet_menu
import concord.menu_publication as publication_menu
import concord.menu_responsibility as responsibility_menu
import concord.menu_role as role_menu
import concord.menu_scoring as scoring_menu
import concord.menu_session as session_menu
from concord.menu_context import MenuSessionContext
from concord.workflows import ActivitySummary, ConcordWorkflowError

ACTIVITY = ActivitySummary(
    class_id="class-1",
    activity_id="activity-1",
    title="Seminar",
    status="active",
    scoring_orientation="mixed",
    session_count=2,
    group_count=3,
    snapshot_revision=9,
)


def _sharing_setup(activity: ActivitySummary, _state: MenuSessionContext) -> None:
    publication_menu._launch_sharing_setup_menu(activity)


def _wire(monkeypatch: pytest.MonkeyPatch, choices: tuple[str, ...]) -> None:
    inputs = iter(choices)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    monkeypatch.setattr(scoring_menu, "_latest", lambda activity: activity)
    monkeypatch.setattr(
        activity_menu,
        "show_activity",
        lambda *_a, **_k: SimpleNamespace(summary=ACTIVITY),
    )
    monkeypatch.setattr(
        packet_menu,
        "list_packet_instances",
        lambda *_a, **_k: (
            SimpleNamespace(generation_status="generated"),
            SimpleNamespace(generation_status="pending"),
        ),
    )


@pytest.mark.parametrize(
    ("title", "launch"),
    (
        ("Groups and Participants", group_menu.launch_direct_group_menu),
        ("Groups and Participants", group_menu.launch_group_menu),
        ("Sessions", session_menu.launch_session_menu),
        ("Roles", role_menu.launch_role_menu),
        ("Responsibilities", responsibility_menu.launch_responsibility_menu),
        ("Prepare / Generate Packet", packet_menu.launch_packet_generation_menu),
        ("Prepared Materials", packet_menu.launch_prepared_materials_menu),
        ("Edit Activity", activity_menu._edit_activity),
        (
            "Advanced Activity Tools",
            activity_menu.launch_advanced_open_activity_tools_menu,
        ),
        ("Artifact Pages", artifact_menu.launch_artifact_page_menu),
        ("Assessment Setup", scoring_menu.launch_assessment_setup_menu),
        ("Scoring", scoring_menu.launch_scoring_menu),
        ("Academic Publication", publication_menu.launch_publication_menu),
        ("Set Up Sharing", _sharing_setup),
        ("Classroom Activity Created", guided_menu._offer_after_creation),
        ("Roles and Responsibilities", guided_menu._launch_assignments),
        ("Classroom Materials", guided_menu._launch_materials),
        ("Student Groups", guided_menu._launch_groups),
        ("Assessment", guided_menu._launch_assessment),
    ),
)
def test_subordinate_screen_uses_context_once(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    title: str,
    launch: Callable[[ActivitySummary, MenuSessionContext], None],
) -> None:
    _wire(monkeypatch, ("b",))
    launch(ACTIVITY, MenuSessionContext())
    output = capsys.readouterr().out
    assert output.startswith(f"Concord\n{title}\nActivity: Seminar\n\n")
    assert output.count("Activity: Seminar") == 1
    assert "Snapshot: 9" not in output
    assert "selection is unverified" not in output
    if title == "Prepared Materials":
        assert "Ready to print: 1" in output
        assert "Need attention: 1" in output
    if title == "Advanced Activity Tools":
        assert "Class: class-1" in output
        assert "Status: active" in output
    if title == "Academic Publication":
        assert "Class: class-1" in output


@pytest.mark.parametrize(
    ("title", "launch"),
    (
        ("Group Help", group_menu.launch_direct_group_menu),
        ("Groups and Participants Help", group_menu.launch_group_menu),
        ("Session Help", session_menu.launch_session_menu),
        ("Role Help", role_menu.launch_role_menu),
        ("Responsibility Help", responsibility_menu.launch_responsibility_menu),
        ("Packet Generation Help", packet_menu.launch_packet_generation_menu),
        ("Prepared Materials Help", packet_menu.launch_prepared_materials_menu),
        ("Classroom Activity Created Help", guided_menu._offer_after_creation),
        ("Roles and Responsibilities Help", guided_menu._launch_assignments),
        ("Classroom Materials Help", guided_menu._launch_materials),
        ("Student Groups Help", guided_menu._launch_groups),
        ("Assessment Help", guided_menu._launch_assessment),
    ),
)
def test_subordinate_help_retains_selected_context(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    title: str,
    launch: Callable[[ActivitySummary, MenuSessionContext], None],
) -> None:
    _wire(monkeypatch, ("h", "", "b"))
    launch(ACTIVITY, MenuSessionContext())
    output = capsys.readouterr().out
    assert f"Concord\n{title}\nActivity: Seminar\n\n" in output
    if title == "Packet Generation Help":
        assert "Technical Details shows the review digest." in output


@pytest.mark.parametrize(
    "launch",
    (
        activity_menu.launch_advanced_open_activity_tools_menu,
        scoring_menu.launch_assessment_setup_menu,
        scoring_menu.launch_scoring_menu,
    ),
)
def test_subordinate_failed_refresh_warns_without_exception_text(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    launch: Callable[[ActivitySummary, MenuSessionContext], None],
) -> None:
    _wire(monkeypatch, ("b",))

    def fail(*_args: object, **_kwargs: object) -> ActivitySummary:
        raise ConcordWorkflowError("private diagnostic")

    monkeypatch.setattr(scoring_menu, "_latest", fail)
    monkeypatch.setattr(activity_menu, "show_activity", fail)
    launch(ACTIVITY, MenuSessionContext())
    output = capsys.readouterr().out
    assert "selection is unverified" in output
    assert "private diagnostic" not in output
