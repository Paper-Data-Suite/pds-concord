"""#155 F2: actual Core Notes return followed by consequential Score input."""

from __future__ import annotations

import builtins
import hashlib
import importlib
from dataclasses import replace
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

import pytest
from issue140_slice2_fixtures import ACTIVITY_ID, SOURCE_CLASS
from issue155_harness import PromptStep, require_delta, run_menu, snapshot_tree
from pds_core.routing_models import ModuleWorkRef
from test_issue155_slice_b1_creation_reuse import ACTOR, CONFIRM, PAUSE, entry, step
from test_issue155_slice_d2b_score_guards import score_inputs, setup_case

from concord import menu_notes
from concord.storage import load_current_record_graph
from concord.teacher_attribution import ConcordTeacherAttributionStore

CORE_INPUT = "Core read_line"
ADVERTISED = ":notes. Notes & Tasks"
NOTE = "Synthetic planning note, not academic evidence."


def test_notes_return_and_score_prompt_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = setup_case(tmp_path, monkeypatch, menu=True)
    root = fixture.root
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    saved = ConcordTeacherAttributionStore().load()
    assert saved is not None and saved.profile.actor_id == ACTOR
    # Synthetic interactive capability only; never patch Core parser/storage.
    monkeypatch.setattr(menu_notes, "_interactive", lambda: True)
    core = version("pds-core")
    assert core in {"0.6.6", "0.6.7"}
    modern = core == "0.6.7"
    original = snapshot_tree(root)
    native = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert not native.graph.score_records
    inputs, name, student_id = score_inputs(fixture)
    root_step, open_step, *score_steps = inputs
    root_step = replace(
        root_step, requires=(*root_step.requires, ADVERTISED) if modern
        else root_step.requires, forbids=() if modern else (ADVERTISED,),
    )
    steps = [root_step, open_step]
    if modern:
        steps.extend((
            step("notes", ":notes", "Activity Tasks", ADVERTISED),
            step("capture", "1", "PDS Core", "Notes & Tasks", "1. Quick Capture",
                 "Choose an option:", prompt=CORE_INPUT),
            step("idea", "1", "Quick Capture", "1. Idea", "Choose a category:",
                 prompt=CORE_INPUT),
            step("context", "y", "Note Context", f"Class: {SOURCE_CLASS}",
                 f"Module: concord; work: {ACTIVITY_ID}",
                 "Attach this context?", prompt=CORE_INPUT),
            step("note-text", NOTE, "New Idea", "B, M, Q and :notes are ordinary text",
                 "> ", prompt=CORE_INPUT),
            step("save", ":save", "> ", prompt=CORE_INPUT),
            step("notes-back", "b", "Notes & Tasks", "Saved.", "Choose an option:",
                 prompt=CORE_INPUT),
            step("note-receipt", "", "Core confirms that Notes changes were saved.",
                 prompt=PAUSE),
        ))
    for index, item in enumerate(score_steps):
        if index == 0:
            item = replace(
                item, requires=(*item.requires, "Activity Tasks", ADVERTISED)
                if modern else (*item.requires, "Activity Tasks"),
                forbids=() if modern else (ADVERTISED,),
            )
        else:
            item = replace(item, forbids=(*item.forbids, ADVERTISED))
        if item.name == "rationale":
            item = replace(item, answer=":notes")
        steps.append(item)
    anchors = (f"Target: {name}", "Value: 3", ACTOR)
    steps.extend((
        PromptStep("invalid-confirm", CONFIRM, ":notes", anchors, (ADVERTISED,)),
        step("invalid-receipt", "", "Confirmation Not Accepted",
             "No action recorded", prompt=PAUSE),
        PromptStep("commit", CONFIRM, "SCORE", anchors, (ADVERTISED,)),
        step("score-receipt", "", "The exact Score was saved.", prompt=PAUSE),
        step("quit", "q", "1. Record a Score"),
    ))
    after_notes: list[dict[str, str]] = []

    def checked_entry() -> int:
        scripted = builtins.input

        def read(prompt: str = "") -> str:
            # Core's callback takes no prompt; actual Core printed prompt
            # is checked in the strict driver's screen anchors instead.
            answer = scripted(prompt or CORE_INPUT)
            if prompt == "Select an option: " and answer == "5":
                assert not after_notes
                current = snapshot_tree(root)
                expected = {}
                if modern:
                    storage = importlib.import_module("pds_core.notes_storage")
                    (note,) = storage.list_notes(root)
                    assert note.text == NOTE and note.revision == 1
                    assert note.context is not None
                    assert note.context.class_id == SOURCE_CLASS
                    assert note.context.module_id == "concord"
                    assert note.context.work_id == ACTIVITY_ID
                    path = storage.notes_dir(root) / f"{note.note_id}.json"
                    relative = path.relative_to(root)
                    expected[relative.as_posix()] = (
                        None, hashlib.sha256(path.read_bytes()).hexdigest(),
                    )
                    for parent in relative.parents:
                        key = parent.as_posix()
                        if key != "." and key not in original:
                            expected[key] = (None, "directory")
                require_delta(original, current, expected)
                after_notes.append(current)
                assert load_current_record_graph(
                    root, work, standards_library=fixture.standards,
                ) == native
            if prompt == CONFIRM and answer in {":notes", "SCORE"}:
                assert len(after_notes) == 1
                require_delta(after_notes[0], snapshot_tree(root), {})
                assert ConcordTeacherAttributionStore().load() == saved
            return answer

        with patch("builtins.input", read):
            return entry()

    run_menu(checked_entry, steps)
    assert len(after_notes) == 1
    after = load_current_record_graph(root, work, standards_library=fixture.standards)
    assert after.snapshot_revision == native.snapshot_revision + 1
    (score,) = after.graph.score_records
    assert score.target_reference.target_id == student_id
    assert score.scorer.actor_id == ACTOR
    assert score.rationale == ":notes"
    assert type(score.value) is int and score.value == 3
    assert after.graph == replace(native.graph, score_records=after.graph.score_records)
    assert ConcordTeacherAttributionStore().load() == saved
    # Notes, other class and every other non-owner store remain unchanged.
    prefix = f"classes/{SOURCE_CLASS}/"
    require_delta(
        {k: v for k, v in after_notes[0].items() if not k.startswith(prefix)},
        {k: v for k, v in snapshot_tree(root).items() if not k.startswith(prefix)},
        {},
    )
