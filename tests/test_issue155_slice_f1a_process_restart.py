"""#155 F1a: fresh OS-process EOF, resumption and exact saved Score reading."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from issue140_slice2_fixtures import ACTIVITY_ID, SOURCE_CLASS
from issue155_harness import require_delta, snapshot_tree
from pds_core.routing_models import ModuleWorkRef
from test_issue155_slice_b1_creation_reuse import ACTOR, open_activity_steps
from test_issue155_slice_d2b_score_guards import score_inputs, setup_case

from concord.storage import load_current_record_graph
from concord.teacher_attribution import ConcordTeacherAttributionStore
from concord.workflows import show_activity

ROOT = Path(__file__).resolve().parents[1]


def process_menu(answers: tuple[str, ...]) -> str:
    """Real redirected stdin, fresh process; source tier, not installed or TTY."""
    environment = dict(os.environ)
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP"):
        environment.pop(name, None)
    environment["PYTHONNOUSERSITE"] = "1"
    environment["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-m", "concord"],
        cwd=ROOT,
        env=environment,
        input="\n".join(answers) + "\n",
        encoding="utf-8",
        capture_output=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert "Traceback (most recent call last)" not in result.stderr
    return result.stdout


def test_real_process_eof_before_score_authorization_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch, menu=True)
    root = fixture.root
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    saved = ConcordTeacherAttributionStore().load()
    assert saved is not None and saved.profile.actor_id == ACTOR
    inputs, name, student_id = score_inputs(fixture)
    choices = tuple(item.answer for item in inputs)
    before = snapshot_tree(root)
    native = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert not native.graph.score_records

    # Stop supplying stdin at the final authorization prompt. The real CLI
    # must unwind on EOF, not infer confirmation from the previous selection.
    output = process_menu(choices)
    assert output.rstrip().endswith("Confirmation:")
    assert f"Target: {name}" in output and "Value: 3" in output
    assert "The exact Score was saved." not in output
    require_delta(before, snapshot_tree(root), {})
    assert ConcordTeacherAttributionStore().load() == saved

    # Fresh process starts at root, no remembered pending write. Explicitly
    # reselect all inputs and authorize one exact Score.
    output = process_menu((*choices, "SCORE", "", "q"))
    assert "The exact Score was saved." in output
    after = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert after.snapshot_revision == native.snapshot_revision + 1
    (score,) = after.graph.score_records
    assert score.score_record_id == "d2b-menu-score"
    assert score.target_reference.target_id == student_id
    assert score.scorer.actor_id == ACTOR
    assert type(score.value) is int and score.value == 3
    assert not after.graph.score_evidence_links
    assert ConcordTeacherAttributionStore().load() == saved
    prefix = "classes/" + fixture.target.class_id + "/"
    require_delta(
        {k: v for k, v in before.items() if k.startswith(prefix)},
        {k: v for k, v in snapshot_tree(root).items() if k.startswith(prefix)},
        {},
    )

    # Third process: ordinary Help, Back and Main navigation around the
    # persisted Score, with no retry or hidden write.
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    reopen = tuple(item.answer for item in open_activity_steps(root, activity))
    snapshot = snapshot_tree(root)
    output = process_menu(
        (*reopen, "5", "h", "", "2", "1", "", "b", "m", "q"),
    )
    for anchor in (
        "Score Help", "A Group Score never creates individual student Scores.",
        "Score Detail", "Score state: current", f"Target: {name}",
        "Value: 3", "Basis: professional_judgment",
    ):
        assert anchor in output
    require_delta(snapshot, snapshot_tree(root), {})
    assert ConcordTeacherAttributionStore().load() == saved
