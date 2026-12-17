"""Synthetic witnesses for independent draft reconstruction from a first save."""
from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import replace

import pytest
from issue180_crash_witness import paused_writer
from test_issue180_menu_recovery import _filesystem, _launch
from test_issue180_pointer_cleanup import FIXTURE, _CHILD
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_issue180_recovery_restart import _wait_for_marker
from test_storage import storage_case as storage_case

import concord.menu_activity as activity_menu
import concord.storage as storage
from concord.storage_errors import ConcordStoragePartialSuccessError
from concord.storage_paths import (
    canonical_guard_path,
    current_snapshot_path,
    snapshot_path,
    state_path,
    work_root,
    write_lock_path,
)
from concord.storage_recovered_draft import (
    create_recovered_draft,
    prepare_recovered_draft,
)
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_journal import admit_recovery
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_replay import resume_recovery

ACTOR = "synthetic-operator"


def _review(root, source):
    return prepare_recovered_draft(root, source, ACTOR)


def _create(root, review):
    return create_recovered_draft(root, review, _approved(review))


def _interrupted_initial(case, monkeypatch):
    return _interrupted(case, monkeypatch, initial=True)


def test_actual_interrupted_first_save_can_create_independent_draft(
    storage_case, tmp_path,
):
    root, activity, session = storage_case
    source = activity.work_reference
    ready = tmp_path / "first-ready.json"
    log_path = tmp_path / "first-child.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(root), str(ready),
             str(FIXTURE), "initial"],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            marker = _wait_for_marker(
                process, ready, log_path, deadline=time.monotonic() + 45,
            )
            with paused_writer(process, marker, "initial"):
                review = _review(root, source)
                assert not current_snapshot_path(root, source).exists()
                with pytest.raises(RecoveryGuardBusy):
                    _create(root, review)
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    before = _inventory(work_root(root, source))
    review = _review(root, source)
    assert review.activity.title == activity.title + " (recovered draft)"
    assert review.activity.description == activity.description
    assert review.session.label == session.label
    assert review.target != source
    with pytest.raises(RecoveryPlanBlocked, match="committed_closure_unverified"):
        prepare_recovery_plan(root, source)
    assert not work_root(root, review.target).exists()
    result = _create(root, review)
    assert not result.already_created and result.target == review.target
    assert _inventory(work_root(root, source)) == before
    assert not current_snapshot_path(root, source).exists()
    loaded = storage.load_current_record_graph(root, result.target)
    assert loaded.snapshot_revision == 1
    assert loaded.snapshot_sha256 == result.initial_snapshot_sha256
    restored, planned = loaded.graph.activities[0], loaded.graph.sessions[0]
    assert restored.status == "draft" and planned.status == "planned"
    assert restored.privacy_policy.classification == "teacher_restricted"
    assert restored.created_provenance.actor.actor_id == ACTOR
    assert "original publication unverified" in restored.created_provenance.note
    assert review.sha256 in restored.created_provenance.note
    assert planned.notes is None and planned.actual_start is None
    assert restored.external_reference_ids == ()
    all_before = _inventory(root)
    again = _create(root, review)
    assert again.already_created
    assert again.initial_snapshot_sha256 == result.initial_snapshot_sha256
    assert _inventory(root) == all_before
    # Later classroom saves on the new draft never cause a duplicate.
    storage.commit_record_batch(
        root, result.target, (replace(planned, notes="new classroom notes"),),
        expected_snapshot_revision=1,
    )
    all_before = _inventory(root)
    assert _create(root, review).already_created
    assert _inventory(root) == all_before
    assert _inventory(work_root(root, source)) == before


@pytest.mark.parametrize("damage", [
    "snapshot", "record", "future", "unknown", "owner", "publication", "guard",
])
def test_review_refuses_unproven_candidate(storage_case, monkeypatch, damage):
    root, source = _interrupted_initial(storage_case, monkeypatch)
    state = state_path(root, source)
    if damage == "snapshot":
        snapshot_path(root, source, 1).write_bytes(b"bad")
    elif damage == "record":
        (state / "records/session/evidence-session-1/revisions/1.json").write_bytes(
            b"bad"
        )
    elif damage == "future":
        snapshot_path(root, source, 2).write_bytes(b"unexplained")
    elif damage == "unknown":
        (state / "other").write_bytes(b"unexplained")
    elif damage == "owner":
        write_lock_path(root, source).write_bytes(b"unproven")
    elif damage == "publication":
        (state / ".locks/transaction.publication.json").write_bytes(b"{")
    else:
        canonical_guard_path(root, source).unlink()
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        _review(root, source)
    assert _inventory(root) == before


@pytest.mark.parametrize("change", [
    "actor", "digest", "custody", "approval", "stale", "guard", "collision",
])
def test_draft_creation_requires_exact_approval_and_available_target(
    storage_case, monkeypatch, change,
):
    root, source = _interrupted_initial(storage_case, monkeypatch)
    review = _review(root, source)
    approval = _approved(review)
    if change == "actor":
        approval = replace(approval, actor="other")
    elif change == "digest":
        approval = replace(approval, reviewed_plan_sha256="0" * 64)
    elif change == "custody":
        approval = replace(approval, exclusive_local_custody=False)
    elif change == "approval":
        approval = replace(approval, approved=False)
    elif change == "stale":
        (state_path(root, source) / ".current.json.new.tmp").write_bytes(b"{")
    elif change == "collision":
        storage.commit_record_batch(
            root, review.target,
            (review.activity, review.session), expected_snapshot_revision=None,
        )
    before = _inventory(root)
    if change == "guard":
        with exclusive_local_guard(canonical_guard_path(root, source)):
            with pytest.raises(RecoveryGuardBusy):
                create_recovered_draft(root, review, approval)
    else:
        with pytest.raises(RecoveryPlanBlocked):
            create_recovered_draft(root, review, approval)
    assert _inventory(root) == before


@pytest.mark.parametrize("boundary", ["prepublication", "published"])
def test_destination_interruption_can_recover_and_retry(
    storage_case, monkeypatch, boundary,
):
    root, source = _interrupted_initial(storage_case, monkeypatch)
    review = _review(root, source)
    before = _inventory(work_root(root, source))
    original_write = storage._write_exclusive
    original_load = storage.load_current_record_graph

    def interrupt_write(path, data):
        original_write(path, data)
        if path.parent.name == "revisions":
            raise OSError("synthetic interruption before target publication")

    def interrupt_read(*args, **kwargs):
        if args[1] == review.target:
            raise OSError("synthetic interruption after target publication")
        return original_load(*args, **kwargs)

    with monkeypatch.context() as fault:
        if boundary == "prepublication":
            fault.setattr(storage, "_write_exclusive", interrupt_write)
        else:
            fault.setattr(storage, "load_current_record_graph", interrupt_read)
        with pytest.raises(ConcordStoragePartialSuccessError):
            _create(root, review)
    assert _inventory(work_root(root, source)) == before
    pending = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="target_recovery_required"):
        _create(root, review)
    assert _inventory(root) == pending
    plan = prepare_recovery_plan(root, review.target)
    approval = _approved(plan)
    admit_recovery(root, plan, approval)
    resume_recovery(root, plan, approval)
    result = _create(root, review)
    assert result.target == review.target
    assert result.already_created == (boundary == "published")
    assert storage.load_current_record_graph(root, review.target).snapshot_revision == 1
    assert _inventory(work_root(root, source)) == before


def test_ambiguous_destination_is_not_overwritten_or_duplicated_automatically(
    storage_case, monkeypatch,
):
    root, source = _interrupted_initial(storage_case, monkeypatch)
    review = _review(root, source)

    def interrupt(*args, **kwargs):
        raise OSError("synthetic ambiguous destination publication")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_publish", interrupt)
        with pytest.raises(ConcordStoragePartialSuccessError):
            _create(root, review)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="target_recovery_required"):
        _create(root, review)
    assert _inventory(root) == before
    # A new explicit review of the interrupted destination is possible.
    # The new draft has a distinct identity; both previous sources survive.
    next_review = _review(root, review.target)
    old_source = _inventory(work_root(root, source))
    old_target = _inventory(work_root(root, review.target))
    result = _create(root, next_review)
    assert result.target not in {source, review.target}
    assert _inventory(work_root(root, source)) == old_source
    assert _inventory(work_root(root, review.target)) == old_target


def test_teacher_can_cancel_create_and_open_recovered_draft(
    storage_case, monkeypatch, capsys,
):
    root, source = _interrupted_initial(storage_case, monkeypatch)
    review = _review(root, source)
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "5", _filesystem(), "", "b"])
    assert _inventory(root) == before
    _launch(root, monkeypatch, [
        "1", "1", "5", _filesystem(), "CREATE DRAFT", "", "b",
    ])
    output = capsys.readouterr().out
    assert "original save finished" in output
    assert "Recovered Draft Available" in output
    assert review.activity.title in output
    assert "SHA-256" not in output
    monkeypatch.setattr(activity_menu, "resolve_read_workspace_root", lambda: root)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "1")
    selected = activity_menu.select_activity()
    assert selected is not None and selected.activity_id == review.target.work_id
    picker = capsys.readouterr().out
    assert "Unavailable Activities (use Storage Recovery)" in picker
    assert f"{source.class_id} / {source.work_id}" in picker
    assert not current_snapshot_path(root, source).exists()
