from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _inventory
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_finalization as finalization
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogConflictError,
    ConcordStorageConflictError,
    ConcordStoragePartialSuccessError,
)
from concord.storage_paths import canonical_guard_path, state_path
from concord.storage_recovery_diagnostics import inspect_recovery_state
from concord.storage_recovery_execution import execute_preservation
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_journal import admit_recovery
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_serialization import strict_json_loads


def _preserved(case, monkeypatch, *, published=False):
    root, work, plan, approval, admission = _admitted(
        case, monkeypatch, published=published
    )
    preservation = execute_preservation(root, plan, approval, admission)
    return root, work, plan, approval, admission, preservation


def _finish(root, plan, approval, admission, preservation):
    return finalization.finalize_recovery(root, plan, approval, admission, preservation)


def _assert_archive(state, plan, result):
    assert result.plan_sha256 == plan.sha256
    archive = state / result.archive_relative_path
    assert not (state / "recovery").exists()
    transaction = archive / plan.transaction_token
    completed = (transaction / "completion.json").read_bytes()
    finalized = (transaction / "finalization.json").read_bytes()
    assert hashlib.sha256(completed).hexdigest() == result.completion_sha256
    assert hashlib.sha256(finalized).hexdigest() == result.finalization_sha256
    assert strict_json_loads(completed)["plan_sha256"] == plan.sha256
    value = strict_json_loads(finalized)
    assert value["completion_sha256"] == result.completion_sha256
    assert value["original_fences_removed"] is True
    for action in plan.actions:
        assert not (state / action.source).exists()
        if action.destination is not None:
            path = archive / Path(action.destination).relative_to("recovery")
            assert hashlib.sha256(path.read_bytes()).hexdigest() == action.sha256
    for entry in plan.entries:
        if entry.classification == "committed":
            assert hashlib.sha256(
                (state / entry.relative_path).read_bytes()
            ).hexdigest() == entry.sha256
    return archive


def _advance(root, work, revision):
    current = storage.load_current_record_graph(root, work)
    result = storage.commit_record_batch(
        root, work,
        (replace(current.graph.sessions[0], notes=f"Next commit after {revision}"),),
        expected_snapshot_revision=revision,
    )
    assert result.snapshot_revision == revision + 1
    rebuild_catalog(root, work)
    return result


@pytest.mark.parametrize("published", [False, True])
def test_finalization_restores_write_and_catalog_availability(
    storage_case, monkeypatch, published
):
    root, work, plan, approval, admission, preservation = _preserved(
        storage_case, monkeypatch, published=published
    )
    result = _finish(root, plan, approval, admission, preservation)
    archive = _assert_archive(state_path(root, work), plan, result)
    before = _inventory(archive)
    revision = 2 if published else 1
    observed = inspect_recovery_state(root, work)
    assert observed.closure_status == "verified"
    assert observed.current_revision == revision
    assert not observed.blockers
    assert "recovery_archive" in {e.classification for e in observed.entries}
    _advance(root, work, revision)
    assert _inventory(archive) == before


def test_finalized_initial_recovery_allows_first_commit(storage_case, monkeypatch):
    root, activity, session = storage_case
    work = activity.work_reference
    original = storage._write_exclusive

    def interrupt(path, data):
        original(path, data)
        if path.name == "1.json" and path.parent.name == "revisions":
            raise OSError("synthetic first-record interruption")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_write_exclusive", interrupt)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None
            )
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    admission = admit_recovery(root, plan, approval)
    preservation = execute_preservation(root, plan, approval, admission)
    result = _finish(root, plan, approval, admission, preservation)
    state = state_path(root, work)
    archive = _assert_archive(state, plan, result)
    before = _inventory(archive)
    assert not (state / "work.json").exists()
    assert not (state / "current.json").exists()
    first = storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    assert first.snapshot_revision == 1
    rebuild_catalog(root, work)
    assert _inventory(archive) == before


def test_second_recovery_preserves_first_archive(storage_case, monkeypatch):
    root, work, plan, approval, admission, preservation = _preserved(
        storage_case, monkeypatch
    )
    result = _finish(root, plan, approval, admission, preservation)
    state = state_path(root, work)
    first = _assert_archive(state, plan, result)
    before = _inventory(first)
    _advance(root, work, 1)
    current = storage.load_current_record_graph(root, work)

    def fail(*args, **kwargs):
        raise OSError("synthetic advancing interruption")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_publish", fail)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work,
                (replace(current.graph.sessions[0], notes="Another interruption"),),
                expected_snapshot_revision=2,
            )
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    admission = admit_recovery(root, plan, approval)
    preservation = execute_preservation(root, plan, approval, admission)
    result = _finish(root, plan, approval, admission, preservation)
    second = _assert_archive(state, plan, result)
    assert second != first and _inventory(first) == before
    _advance(root, work, 2)


@pytest.mark.parametrize("change", [
    "copy", "receipt", "committed", "extra", "approval", "archive_collision",
    "source_fence", "start",
])
def test_finalization_refuses_changed_evidence_without_mutation(
    storage_case, monkeypatch, change
):
    root, work, plan, approval, admission, preservation = _preserved(
        storage_case, monkeypatch
    )
    state = state_path(root, work)
    transaction = (state / admission.relative_path).parent
    if change == "copy":
        action = next(a for a in plan.actions if a.destination is not None)
        (state / action.destination).write_bytes(b"damaged copy")
    elif change == "receipt":
        (state / preservation.relative_path).write_bytes(b"changed receipt")
    elif change == "committed":
        (state / "current.json").write_bytes(b"changed pointer")
    elif change == "extra":
        (transaction / "unexplained.txt").write_bytes(b"unexpected")
    elif change == "approval":
        approval = replace(approval, actor="different-operator")
    elif change == "archive_collision":
        dest = state / "recovery-history" / plan.transaction_token
        dest.mkdir(parents=True)
        (dest / "sentinel").write_bytes(b"keep me")
    elif change == "source_fence":
        (state / ".locks" / "write.lock").write_bytes(b"changed fence")
    else:
        (transaction / "execution.started.json").write_bytes(b"changed start")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        _finish(root, plan, approval, admission, preservation)
    assert _inventory(root) == before


def test_finalization_refuses_competing_guard(storage_case, monkeypatch):
    root, work, plan, approval, admission, preservation = _preserved(
        storage_case, monkeypatch
    )
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            _finish(root, plan, approval, admission, preservation)
    assert _inventory(root) == before


@pytest.mark.parametrize("boundary", ["first_fence", "archive_rename"])
def test_interrupted_finalization_remains_fenced(
    storage_case, monkeypatch, boundary
):
    root, work, plan, approval, admission, preservation = _preserved(
        storage_case, monkeypatch
    )
    state = state_path(root, work)
    transaction = (state / admission.relative_path).parent
    original = Path.unlink

    def interrupt_unlink(path, *args, **kwargs):
        original(path, *args, **kwargs)
        if path == state / ".locks" / "transaction.prepared.json":
            raise OSError("synthetic fence cleanup interruption")

    def interrupt_rename(*args):
        raise OSError("synthetic rename interruption")

    with monkeypatch.context() as fault:
        if boundary == "first_fence":
            fault.setattr(Path, "unlink", interrupt_unlink)
        else:
            fault.setattr(finalization, "_rename_no_clobber", interrupt_rename)
        with pytest.raises(finalization.RecoveryFinalizationUncertain):
            _finish(root, plan, approval, admission, preservation)
    assert (transaction / "completion.json").exists()
    assert (transaction / "finalization.json").exists() == (
        boundary == "archive_rename"
    )
    assert not (state / ".locks" / "transaction.prepared.json").exists()
    assert (state / ".locks" / "write.lock").exists() == (
        boundary == "first_fence"
    )
    for action in plan.actions:
        if action.destination is not None:
            assert hashlib.sha256(
                (state / action.destination).read_bytes()
            ).hexdigest() == action.sha256
    before = _inventory(root)
    current = storage.load_current_record_graph(root, work)
    with pytest.raises(ConcordStorageConflictError, match="Pending recovery journal"):
        storage.commit_record_batch(
            root, work, (current.graph.sessions[0],),
            expected_snapshot_revision=1,
        )
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    assert _inventory(root) == before


def test_sync_error_after_archive_install_retains_completed_evidence(
    storage_case, monkeypatch
):
    root, work, plan, approval, admission, preservation = _preserved(
        storage_case, monkeypatch
    )
    state = state_path(root, work)
    original = finalization._fsync_directory_if_supported

    def interrupt(path):
        if path == state / "recovery-history":
            raise OSError("synthetic archive directory sync failure")
        original(path)

    with monkeypatch.context() as fault:
        fault.setattr(finalization, "_fsync_directory_if_supported", interrupt)
        with pytest.raises(finalization.RecoveryFinalizationUncertain):
            _finish(root, plan, approval, admission, preservation)
    archive = state / "recovery-history" / plan.transaction_token
    transaction = archive / plan.transaction_token
    assert not (state / "recovery").exists()
    assert (transaction / "completion.json").exists()
    assert (transaction / "finalization.json").exists()
    before = _inventory(archive)
    _advance(root, work, 1)
    assert _inventory(archive) == before


def test_atomic_archive_rename_never_replaces_existing_empty_directory(tmp_path):
    source = tmp_path / "active"
    dest = tmp_path / "existing"
    source.mkdir()
    dest.mkdir()
    (source / "sentinel").write_bytes(b"keep")
    with pytest.raises(OSError):
        finalization._rename_no_clobber(source, dest)
    assert not tuple(dest.iterdir())
    assert (source / "sentinel").read_bytes() == b"keep"
