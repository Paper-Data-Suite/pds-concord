from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_issue180_recovery_restart import _kill_at
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_replay as replay
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import ConcordStoragePartialSuccessError
from concord.storage_paths import canonical_guard_path, state_path
from concord.storage_recovery_finalization import RecoveryFinalizationUncertain
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_restart import assess_recovery_restart


@pytest.mark.parametrize(
    "stage", [
        "admission", "start", "copy-directory", "first-copy", "all-copies",
        "first-source", "preservation", "completion", "first-fence",
        "last-fence", "finalization", "archive-parent", "archived",
    ],
)
def test_resume_after_actual_recovery_process_death(
    storage_case, monkeypatch, tmp_path, stage
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    state = state_path(root, work)
    committed = {
        e.relative_path: (state / e.relative_path).read_bytes()
        for e in plan.entries if e.classification == "committed"
    }
    _kill_at(root, work, tmp_path, stage)
    before = _inventory(root)
    result = replay.resume_recovery(root, plan, approval)
    assert result.plan_sha256 == plan.sha256
    assert assess_recovery_restart(root, plan, approval).phase == "archived"
    assert all((state / name).read_bytes() == raw for name, raw in committed.items())
    assert not (state / "recovery").exists()
    archive = state / result.archive_relative_path
    for action in plan.actions:
        if action.destination is not None:
            copy = archive / Path(action.destination).relative_to("recovery")
            assert replay._digest(copy.read_bytes()) == action.sha256
        assert not (state / action.source).exists()
    after = _inventory(root)
    if stage == "archived":
        assert before == after
    assert replay.resume_recovery(root, plan, approval) == result
    assert _inventory(root) == after
    archive_before = _inventory(archive)
    current = storage.load_current_record_graph(root, work)
    assert current.snapshot_revision == 1
    next_result = storage.commit_record_batch(
        root, work, (replace(current.graph.sessions[0], notes="After replay"),),
        expected_snapshot_revision=1,
    )
    assert next_result.snapshot_revision == 2
    rebuild_catalog(root, work)
    assert _inventory(archive) == archive_before


@pytest.mark.parametrize(
    "stage", ["recovery-root", "token-directory", "partial-admission", "partial-copy"],
)
def test_resume_refuses_partial_or_unadmitted_state(
    storage_case, monkeypatch, tmp_path, stage
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    _kill_at(root, work, tmp_path, stage)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        replay.resume_recovery(root, plan, approval)
    assert _inventory(root) == before


def test_resume_initial_after_actual_directory_removal(
    storage_case, monkeypatch, tmp_path
):
    root, activity, session = storage_case
    work = activity.work_reference
    original = storage._write_exclusive

    def interrupt(path, data):
        original(path, data)
        if path.name == "1.json" and path.parent.name == "revisions":
            raise OSError("synthetic initial interruption")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_write_exclusive", interrupt)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None
            )
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    _kill_at(root, work, tmp_path, "first-directory")
    result = replay.resume_recovery(root, plan, approval)
    assert assess_recovery_restart(root, plan, approval).phase == "archived"
    archive = state_path(root, work) / result.archive_relative_path
    before = _inventory(archive)
    assert replay.resume_recovery(root, plan, approval) == result
    first = storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    assert first.snapshot_revision == 1
    rebuild_catalog(root, work)
    assert _inventory(archive) == before


def test_resume_published_state(storage_case, monkeypatch):
    root, work, plan, approval, _ = _admitted(
        storage_case, monkeypatch, published=True
    )
    result = replay.resume_recovery(root, plan, approval)
    assert assess_recovery_restart(root, plan, approval).phase == "archived"
    assert replay.resume_recovery(root, plan, approval) == result
    assert storage.load_current_record_graph(root, work).snapshot_revision == 2


@pytest.mark.parametrize("boundary", ["copy", "unlink", "fence", "archive"])
def test_second_interruption_during_resume(storage_case, monkeypatch, boundary):
    root, work, plan, approval, _ = _admitted(storage_case, monkeypatch)
    state = state_path(root, work)
    original_write = replay._write_exclusive
    original_unlink = Path.unlink
    original_rename = replay._rename_no_clobber

    def write(path, data):
        original_write(path, data)
        if boundary == "copy" and "preserved" in path.parts:
            raise OSError("synthetic interruption after copy")

    def unlink(path, *args, **kwargs):
        original_unlink(path, *args, **kwargs)
        if boundary == "unlink" and path.parent.name == "revisions":
            raise OSError("synthetic interruption after source removal")
        if boundary == "fence" and path.name == "transaction.prepared.json":
            raise OSError("synthetic interruption after fence removal")

    def rename(source, destination):
        original_rename(source, destination)
        if boundary == "archive":
            raise OSError("synthetic interruption after archive rename")

    with monkeypatch.context() as fault:
        fault.setattr(replay, "_write_exclusive", write)
        fault.setattr(Path, "unlink", unlink)
        fault.setattr(replay, "_rename_no_clobber", rename)
        with pytest.raises(RecoveryFinalizationUncertain):
            replay.resume_recovery(root, plan, approval)
    assessment = assess_recovery_restart(root, plan, approval)
    assert assessment.phase != "blocked", assessment
    result = replay.resume_recovery(root, plan, approval)
    assert not (state / "recovery").exists()
    assert assess_recovery_restart(root, plan, approval).phase == "archived"
    before = _inventory(root)
    assert replay.resume_recovery(root, plan, approval) == result
    assert _inventory(root) == before


def test_replay_refuses_guard_contention_and_changed_approval(
    storage_case, monkeypatch
):
    root, work, plan, approval, _ = _admitted(storage_case, monkeypatch)
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            replay.resume_recovery(root, plan, approval)
    assert _inventory(root) == before
    with pytest.raises(RecoveryPlanBlocked):
        replay.resume_recovery(root, plan, replace(approval, actor="other"))
    assert _inventory(root) == before
