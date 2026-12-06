"""#155 Slice A: strict driver self-tests and actual read-only menu witness."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from issue140_slice2_fixtures import (
    ACTIVITY_ID,
    SOURCE_CLASS,
    TARGET_CLASS,
    build_workspace,
)
from issue155_harness import (
    PromptStep,
    QualificationFailure,
    require_delta,
    require_identity,
    run_menu,
    snapshot_tree,
)
from pds_core.standards import write_workspace_standards_library

from concord.cli import main
from concord.workflows import show_activity
from concord.workflows.context import list_available_classes

PROMPT = "Select an option: "


def _step(name: str, anchor: str, answer: str = "q") -> PromptStep:
    return PromptStep(name, PROMPT, answer, (anchor,))


def test_driver_rejects_wrong_prompt() -> None:
    def entry() -> int:
        print("Root")
        input("Wrong prompt: ")
        return 0

    with pytest.raises(QualificationFailure, match="unexpected prompt"):
        run_menu(entry, (_step("root", "Root"),))


def test_driver_rejects_extra_prompt_even_if_caught() -> None:
    def entry() -> int:
        print("Root")
        input(PROMPT)
        try:
            input(PROMPT)
        except AssertionError:
            pass
        return 0

    with pytest.raises(QualificationFailure, match="extra prompt"):
        run_menu(entry, (_step("root", "Root"),))


def test_driver_rejects_missing_transition_and_early_exit() -> None:
    def entry() -> int:
        print("Root")
        input(PROMPT)
        return 0

    with pytest.raises(QualificationFailure, match="before required step"):
        run_menu(entry, (_step("root", "Root"), _step("next", "Next")))

    def wrong_screen() -> int:
        print("Root")
        input(PROMPT)
        print("Wrong")
        input(PROMPT)
        return 0

    with pytest.raises(QualificationFailure, match="missing required screen"):
        run_menu(wrong_screen, (_step("root", "Root"), _step("next", "Root")))


def test_driver_rejects_forbidden_screen() -> None:
    def entry() -> int:
        print("Root / Wrong class")
        input(PROMPT)
        return 0

    with pytest.raises(QualificationFailure, match="forbidden screen"):
        run_menu(
            entry,
            (PromptStep("root", PROMPT, "q", ("Root",), ("Wrong class",)),),
        )


def test_exact_delta_detects_unauthorized_write(tmp_path: Path) -> None:
    original = tmp_path / "source"
    original.write_bytes(b"original")
    before = snapshot_tree(tmp_path)
    original.write_bytes(b"changed")
    after = snapshot_tree(tmp_path)
    with pytest.raises(QualificationFailure, match="Unexpected state delta"):
        require_delta(before, after, {})
    require_delta(
        before,
        after,
        {
            "source": (
                hashlib.sha256(b"original").hexdigest(),
                hashlib.sha256(b"changed").hexdigest(),
            )
        },
    )
    (tmp_path / "unexpected-empty").mkdir()
    with pytest.raises(QualificationFailure, match="unexpected-empty"):
        require_delta(after, snapshot_tree(tmp_path), {})


def test_identity_rejects_wrong_class_with_same_work_id() -> None:
    require_identity((SOURCE_CLASS, ACTIVITY_ID), (SOURCE_CLASS, ACTIVITY_ID))
    with pytest.raises(QualificationFailure, match="identity mismatch"):
        require_identity((SOURCE_CLASS, ACTIVITY_ID), (TARGET_CLASS, ACTIVITY_ID))


def test_real_root_selection_back_restart_is_read_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Deliberately seed Core classes and one Activity using actual public APIs.
    # The teacher creation journey is not yet qualified by this witness.
    fixture = build_workspace(tmp_path)
    root = fixture.root
    write_workspace_standards_library(root, fixture.standards)
    assert tuple(map(len, fixture.source.cluster_members)) == (5, 5, 5, 5, 4, 5)
    assert tuple(map(len, fixture.target.cluster_members)) == (6, 5, 5, 3, 6, 5)
    assert len(fixture.source.students) == 29
    assert len(fixture.target.students) == 30
    assert set(fixture.source.students).isdisjoint(fixture.target.students)
    assert {item.class_id for item in list_available_classes(root)} == {
        SOURCE_CLASS, TARGET_CLASS
    }

    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(tmp_path / "isolated-profile"))
    monkeypatch.setenv("NO_COLOR", "1")
    # Explicit authoritative class tree scope; no claim about unrelated OS files.
    before = snapshot_tree(root / "classes")
    steps = (
        _step("root", "1. Activity Management", "1"),
        _step("management", "1. Create Classroom Activity", "b"),
        _step("back-at-root", "1. Activity Management", "2"),
        _step("select-actual-activity", f"{SOURCE_CLASS} / {ACTIVITY_ID}", "1"),
        PromptStep(
            "opened-actual-activity",
            PROMPT,
            "b",
            ("Activity: Synthetic Jibara Discussion", "3. Collect", "5. Score"),
            ("selection is unverified", "Attention: unavailable"),
        ),
        _step("return-to-root", "1. Activity Management"),
    )
    receipt = run_menu(lambda: main(()), steps)
    assert receipt.steps == tuple(step.name for step in steps)
    # New CLI call creates a new menu session; not a process/physical restart.
    restart = run_menu(
        lambda: main(()), (_step("new-session", "1. Activity Management"),)
    )
    assert restart.exit_code == 0
    actual = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    require_identity(
        (SOURCE_CLASS, ACTIVITY_ID), (actual.class_id, actual.activity_id)
    )
    require_delta(before, snapshot_tree(root / "classes"), {})
