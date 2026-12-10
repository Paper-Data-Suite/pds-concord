from __future__ import annotations

import hashlib
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from test_issue180_recovery_plan import _interrupted, _inventory
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_journal as journal_module
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogConflictError,
    ConcordStorageConflictError,
)
from concord.storage_paths import (
    canonical_guard_path,
    state_path,
    transaction_prepared_path,
    transaction_publication_path,
    write_lock_path,
)
from concord.storage_recovery_diagnostics import inspect_recovery_state
from concord.storage_recovery_guard import (
    RecoveryGuardBusy,
    RecoveryGuardUnavailable,
    exclusive_local_guard,
)
from concord.storage_recovery_journal import (
    RecoveryApproval,
    RecoveryJournalPending,
    admit_recovery,
)
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_serialization import canonical_json_bytes, strict_json_loads

pytestmark = pytest.mark.skipif(
    sys.platform not in {"win32", "linux"},
    reason="Qualified local guard platforms only",
)


def _approved(plan):
    return RecoveryApproval(
        plan.sha256, "synthetic-operator", True, True,
        "ntfs" if sys.platform == "win32" else "ext4",
    )


def _fixture(case, monkeypatch):
    root, work = _interrupted(case, monkeypatch, published=True)
    plan = prepare_recovery_plan(root, work)
    return root, work, plan


def _assert_original_files(root, before):
    after = _inventory(root)
    assert all(after.get(path) == value for path, value in before.items())


def test_admission_binds_exact_plan_and_preserves_all_original_files(
    storage_case, monkeypatch
):
    root, work, plan = _fixture(storage_case, monkeypatch)
    before = _inventory(root)
    approval = _approved(plan)
    admitted = admit_recovery(root, plan, approval)
    state = state_path(root, work)
    expected = f"recovery/{plan.transaction_token}/admission.json"
    assert admitted.relative_path == expected
    raw = (state / expected).read_bytes()
    value = strict_json_loads(raw)
    assert value["plan_sha256"] == admitted.plan_sha256 == plan.sha256
    assert admitted.journal_sha256 == hashlib.sha256(raw).hexdigest()
    assert canonical_json_bytes(value["plan"]) == plan.canonical_bytes()
    assert value["approval"]["actor"] == approval.actor
    assert value["approval"]["exclusive_local_custody_attested"] is True
    assert value["status"] == "admitted_pending"
    assert not (state / "recovery" / plan.transaction_token / "preserved").exists()
    _assert_original_files(root, before)
    assert "recovery.journal_pending" in inspect_recovery_state(root, work).blockers
    assert storage.load_current_record_graph(root, work).snapshot_revision == 2
    after = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        admit_recovery(root, plan, approval)
    assert _inventory(root) == after


@pytest.mark.parametrize(
    "field,value,code", [
        ("approved", False, "required"),
        ("approved", 1, "required"),
        ("exclusive_local_custody", False, "custody_required"),
        ("actor", "", "actor_invalid"),
        ("actor", " operator ", "actor_invalid"),
        ("actor", "operator\n", "actor_invalid"),
        ("reviewed_plan_sha256", "0" * 64, "digest_mismatch"),
        ("filesystem", "remote", "filesystem_unsupported"),
    ],
)
def test_invalid_approval_is_read_only(storage_case, monkeypatch, field, value, code):
    root, _, plan = _fixture(storage_case, monkeypatch)
    approval = replace(_approved(plan), **{field: value})
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match=code):
        admit_recovery(root, plan, approval)
    assert _inventory(root) == before


def test_admission_refuses_competing_guard(storage_case, monkeypatch):
    root, work, plan = _fixture(storage_case, monkeypatch)
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            admit_recovery(root, plan, _approved(plan))
    assert _inventory(root) == before


def test_missing_guard_is_not_recreated(storage_case, monkeypatch):
    root, work, plan = _fixture(storage_case, monkeypatch)
    canonical_guard_path(root, work).unlink()
    before = _inventory(root)
    with pytest.raises(RecoveryGuardUnavailable):
        admit_recovery(root, plan, _approved(plan))
    assert _inventory(root) == before


def test_changed_plan_refused_before_journal_creation(storage_case, monkeypatch):
    root, work, plan = _fixture(storage_case, monkeypatch)
    # Alter valid owner metadata without changing its token.
    fence = write_lock_path(root, work)
    value = strict_json_loads(fence.read_bytes())
    value["pid"] += 1
    fence.write_bytes(canonical_json_bytes(value))
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="preconditions_changed"):
        admit_recovery(root, plan, _approved(plan))
    assert _inventory(root) == before


@pytest.mark.parametrize("namespace_kind", ["admitted", "empty", "malformed"])
def test_pending_namespace_independently_blocks_writers_and_catalog(
    storage_case, monkeypatch, namespace_kind
):
    root, work, plan = _fixture(storage_case, monkeypatch)
    namespace = state_path(root, work) / "recovery"
    if namespace_kind == "admitted":
        admit_recovery(root, plan, _approved(plan))
    elif namespace_kind == "empty":
        namespace.mkdir()
    else:
        namespace.write_bytes(b"uncertain")
    # Synthetic evidence that the new gate does not depend on older fences.
    for path in (
        transaction_prepared_path(root, work),
        transaction_publication_path(root, work),
        write_lock_path(root, work),
    ):
        path.unlink()
    before = _inventory(root)
    session = storage.load_current_record_graph(root, work).graph.sessions[0]
    with pytest.raises(ConcordStorageConflictError, match="Pending recovery journal"):
        storage.commit_record_batch(
            root, work, (replace(session, notes="blocked"),),
            expected_snapshot_revision=2,
        )
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    assert _inventory(root) == before
    assert "recovery.journal_pending" in inspect_recovery_state(root, work).blockers


@pytest.mark.parametrize("boundary", ["root_sync", "partial_journal"])
def test_uncertain_admission_retains_namespace_and_original_bytes(
    storage_case, monkeypatch, boundary
):
    root, work, plan = _fixture(storage_case, monkeypatch)
    before = _inventory(root)

    def fail_sync(path):
        raise OSError("synthetic directory sync failure")

    def fail_write(path: Path, data: bytes):
        path.write_bytes(data[:10])
        raise OSError("synthetic partial journal")

    with monkeypatch.context() as fault:
        if boundary == "root_sync":
            fault.setattr(journal_module, "_fsync_directory_if_supported", fail_sync)
        else:
            fault.setattr(journal_module, "_write_exclusive", fail_write)
        with pytest.raises(RecoveryJournalPending, match="admission_uncertain"):
            admit_recovery(root, plan, _approved(plan))
    _assert_original_files(root, before)
    namespace = state_path(root, work) / "recovery"
    assert namespace.is_dir()
    if boundary == "partial_journal":
        path = namespace / plan.transaction_token / "admission.json"
        assert len(path.read_bytes()) == 10
    else:
        assert not tuple(namespace.iterdir())
    after = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        admit_recovery(root, plan, _approved(plan))
    assert _inventory(root) == after
