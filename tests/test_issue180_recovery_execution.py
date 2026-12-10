from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_execution as execution
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogConflictError,
    ConcordStorageConflictError,
    ConcordStoragePartialSuccessError,
)
from concord.storage_paths import canonical_guard_path, state_path
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_journal import RecoveryJournalPending, admit_recovery
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_serialization import strict_json_loads


def _admitted(case, monkeypatch, *, published=False):
    root, work = _interrupted(case, monkeypatch, published=published)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    admission = admit_recovery(root, plan, approval)
    return root, work, plan, approval, admission


def _assert_preservation(state, plan, admission, receipt):
    data = (state / receipt.relative_path).read_bytes()
    value = strict_json_loads(data)
    assert value["status"] == "preserved_pending_finalization"
    assert value["original_fences_retained"] is True
    assert value["plan_sha256"] == receipt.plan_sha256 == plan.sha256
    assert value["admission_sha256"] == admission.journal_sha256
    assert receipt.receipt_sha256 == hashlib.sha256(data).hexdigest()
    assert value["current_revision"] == plan.current_revision
    assert value["current_snapshot_sha256"] == plan.current_snapshot_sha256
    for action in plan.actions:
        source = state / action.source
        if action.destination is not None:
            copy = (state / action.destination).read_bytes()
            assert len(copy) == action.byte_size
            assert hashlib.sha256(copy).hexdigest() == action.sha256
            if action.kind == "finalize_fence":
                assert source.read_bytes() == copy
            else:
                assert not source.exists()
        else:
            assert action.kind == "remove_empty_directory"
            assert not source.exists()
    for entry in plan.entries:
        if entry.classification == "committed":
            assert hashlib.sha256(
                (state / entry.relative_path).read_bytes()
            ).hexdigest() == entry.sha256


@pytest.mark.parametrize("published", [False, True])
def test_reconcile_verified_history_but_keep_all_fences(
    storage_case, monkeypatch, published
):
    root, work, plan, approval, admission = _admitted(
        storage_case, monkeypatch, published=published
    )
    receipt = execution.execute_preservation(root, plan, approval, admission)
    _assert_preservation(state_path(root, work), plan, admission, receipt)
    current = storage.load_current_record_graph(root, work)
    revision = 2 if published else 1
    assert current.snapshot_revision == revision
    assert storage.list_work_snapshots(root, work) == tuple(range(1, revision + 1))
    before = _inventory(root)
    with pytest.raises(ConcordStorageConflictError, match="Pending recovery journal"):
        storage.commit_record_batch(
            root, work, (replace(current.graph.sessions[0], notes="blocked"),),
            expected_snapshot_revision=revision,
        )
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    with pytest.raises(RecoveryPlanBlocked, match="not_fresh"):
        execution.execute_preservation(root, plan, approval, admission)
    assert _inventory(root) == before


def test_reconcile_pristine_initial_creation_without_adopting_records(
    storage_case, monkeypatch
):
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
    assert plan.mode == "initial_prepublication"
    approval = _approved(plan)
    admission = admit_recovery(root, plan, approval)
    receipt = execution.execute_preservation(root, plan, approval, admission)
    state = state_path(root, work)
    _assert_preservation(state, plan, admission, receipt)
    assert not (state / "current.json").exists()
    assert not (state / "work.json").exists()
    assert not storage.list_work_snapshots(root, work)
    with pytest.raises(ConcordStorageConflictError, match="Pending recovery journal"):
        storage.commit_record_batch(
            root, work, (activity, session), expected_snapshot_revision=None
        )


@pytest.mark.parametrize(
    "change", ["source", "journal", "destination", "approval", "receipt"]
)
def test_changed_preconditions_refuse_execution_without_mutation(
    storage_case, monkeypatch, change
):
    root, work, plan, approval, admission = _admitted(storage_case, monkeypatch)
    state = state_path(root, work)
    if change == "source":
        action = next(a for a in plan.actions if a.kind == "preserve_file")
        (state / action.source).write_bytes(b"changed source")
    elif change == "journal":
        (state / admission.relative_path).write_bytes(b"changed journal")
    elif change == "destination":
        action = next(a for a in plan.actions if a.kind == "preserve_file")
        destination = state / action.destination
        destination.parent.mkdir(parents=True)
        destination.write_bytes(b"do not overwrite")
    elif change == "approval":
        approval = replace(approval, actor="different-operator")
    else:
        admission = replace(admission, journal_sha256="0" * 64)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        execution.execute_preservation(root, plan, approval, admission)
    assert _inventory(root) == before


def test_execution_refuses_competing_guard(storage_case, monkeypatch):
    root, work, plan, approval, admission = _admitted(storage_case, monkeypatch)
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            execution.execute_preservation(root, plan, approval, admission)
    assert _inventory(root) == before


def test_failed_copy_verification_removes_no_original_file(storage_case, monkeypatch):
    root, work, plan, approval, admission = _admitted(storage_case, monkeypatch)
    state = state_path(root, work)
    original = execution._write_exclusive
    before = {
        action.source: (state / action.source).read_bytes()
        for action in plan.actions if action.destination is not None
    }

    def corrupt(path, data):
        original(path, b"wrong bytes" if "preserved" in path.parts else data)

    with monkeypatch.context() as fault:
        fault.setattr(execution, "_write_exclusive", corrupt)
        with pytest.raises(RecoveryJournalPending, match="interrupted"):
            execution.execute_preservation(root, plan, approval, admission)
    assert all((state / path).read_bytes() == raw for path, raw in before.items())
    transaction = (state / admission.relative_path).parent
    assert (transaction / "execution.started.json").exists()
    assert not (transaction / "preservation.json").exists()
    with pytest.raises(RecoveryPlanBlocked, match="not_fresh"):
        execution.execute_preservation(root, plan, approval, admission)


def test_interruption_after_unlink_retains_all_copies_and_fences(
    storage_case, monkeypatch
):
    root, work, plan, approval, admission = _admitted(storage_case, monkeypatch)
    state = state_path(root, work)
    action = next(a for a in plan.actions if a.kind == "preserve_file")
    target = state / action.source
    original = Path.unlink

    def interrupt(path, *args, **kwargs):
        original(path, *args, **kwargs)
        if path == target:
            raise OSError("synthetic interruption after unlink")

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", interrupt)
        with pytest.raises(RecoveryJournalPending, match="interrupted"):
            execution.execute_preservation(root, plan, approval, admission)
    assert not target.exists()
    for item in plan.actions:
        if item.destination is not None:
            copy = (state / item.destination).read_bytes()
            assert hashlib.sha256(copy).hexdigest() == item.sha256
            if item.kind == "finalize_fence":
                assert (state / item.source).read_bytes() == copy
    transaction = (state / admission.relative_path).parent
    assert not (transaction / "preservation.json").exists()
    assert storage.load_current_record_graph(root, work).snapshot_revision == 1
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="not_fresh"):
        execution.execute_preservation(root, plan, approval, admission)
    assert _inventory(root) == before
