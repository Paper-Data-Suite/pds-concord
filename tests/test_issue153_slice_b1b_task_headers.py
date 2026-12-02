"""#153 B1b: caller-owned context at the six Activity task entry screens."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

import concord.menu_activity as activity_menu
import concord.menu_artifact as artifact_menu
import concord.menu_publication as publication_menu
import concord.menu_scoring as scoring_menu
from concord.menu_context import MenuSessionContext
from concord.menu_ui import activity_context_label
from concord.workflows import ActivitySummary, ConcordWorkflowError

ACTIVITY = ActivitySummary(
    class_id="private-class-id",
    activity_id="private-activity-id",
    title="Seminar",
    status="active",
    scoring_orientation="evidence_only",
    session_count=1,
    group_count=0,
    snapshot_revision=7,
)


@pytest.mark.parametrize(
    ("title", "launch"),
    (
        ("Plan", activity_menu.launch_plan_menu),
        ("Prepare", activity_menu.launch_prepare_menu),
        ("Collect", artifact_menu.launch_collect_work_menu),
        ("Review", artifact_menu.launch_review_work_menu),
        ("Score", scoring_menu.launch_score_menu),
        ("Share", publication_menu.launch_share_results_menu),
    ),
)
def test_task_header_uses_selected_activity_without_technical_ids(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    title: str,
    launch,
) -> None:
    monkeypatch.setattr("builtins.input", lambda _prompt="": "b")
    monkeypatch.setattr(scoring_menu, "_latest", lambda selected: selected)
    launch(ACTIVITY, MenuSessionContext())
    output = capsys.readouterr().out
    assert output.startswith(f"Concord\n{title}\nActivity: Seminar\n\n")
    assert output.count("Activity: Seminar") == 1
    assert "private-class-id" not in output
    assert "private-activity-id" not in output


@pytest.mark.parametrize("refreshed", (False, True))
def test_activity_root_distinguishes_task_from_currentness(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    refreshed: bool,
) -> None:
    selected = replace(ACTIVITY, title="Original title")
    context = SimpleNamespace()
    reads = []

    def read(class_id, activity_id):
        reads.append((class_id, activity_id))
        if not refreshed:
            raise ConcordWorkflowError("private diagnostic")
        return context

    def no_attention(*_args):
        raise ConcordWorkflowError("private diagnostic")

    monkeypatch.setattr(activity_menu, "_load_activity_context", read)
    monkeypatch.setattr(
        activity_menu, "activity_summary_from_context", lambda _context: ACTIVITY
    )
    monkeypatch.setattr(activity_menu, "inspect_activity_attention", no_attention)
    monkeypatch.setattr(
        activity_menu, "_inspect_activity_attention_from_context", no_attention
    )
    monkeypatch.setattr("builtins.input", lambda _prompt="": "b")
    activity_menu.launch_activity_context_menu(selected, MenuSessionContext())
    output = capsys.readouterr().out
    expected = "Seminar" if refreshed else "Original title"
    assert output.startswith(f"Concord\nActivity Tasks\nActivity: {expected}\n\n")
    assert ("selection is unverified" in output) is not refreshed
    assert "private diagnostic" not in output
    assert reads == [(selected.class_id, selected.activity_id)]


@pytest.mark.parametrize(
    "title", ("", "  ", "line\nbreak", "escape\x1b[31m", "a" * 121)
)
def test_unusable_activity_titles_are_not_promoted_into_headers(title: str) -> None:
    assert activity_context_label(title) == "Activity label unavailable"


@pytest.mark.parametrize(
    ("title", "launch"),
    (
        ("Plan", activity_menu.launch_plan_menu),
        ("Prepare", activity_menu.launch_prepare_menu),
        ("Collect", artifact_menu.launch_collect_work_menu),
        ("Review", artifact_menu.launch_review_work_menu),
        ("Score", scoring_menu.launch_score_menu),
    ),
)
def test_task_help_retains_selected_context(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    title: str,
    launch,
) -> None:
    inputs = iter(("h", "", "b"))
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    monkeypatch.setattr(scoring_menu, "_latest", lambda selected: selected)
    launch(ACTIVITY, MenuSessionContext())
    output = capsys.readouterr().out
    assert f"Concord\n{title} Help\nActivity: Seminar\n\n" in output


def test_score_failed_refresh_does_not_claim_current_context(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(_activity):
        raise ConcordWorkflowError("private diagnostic")

    monkeypatch.setattr(scoring_menu, "_latest", fail)
    inputs = iter(("h", "", "b"))
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    scoring_menu.launch_score_menu(ACTIVITY, MenuSessionContext())
    output = capsys.readouterr().out
    assert "selection is unverified" in output
    assert "Concord\nScore Help\nActivity context unverified\n\n" in output
    assert "private diagnostic" not in output
