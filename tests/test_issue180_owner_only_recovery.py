from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from issue180_crash_witness import paused_writer
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _inventory, _seed
from test_issue180_recovery_restart import _wait_for_marker
from test_storage import storage_case as storage_case

import concord.storage as storage
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import ConcordStoragePartialSuccessError
from concord.storage_paths import (
    canonical_guard_path,
    catalog_lock_path,
    current_snapshot_path,
    snapshot_path,
    state_path,
    transaction_prepared_path,
    transaction_publication_path,
    write_lock_path,
)
from concord.storage_recovery_diagnostics import inspect_recovery_state
from concord.storage_recovery_execution import execute_preservation
from concord.storage_recovery_finalization import finalize_recovery
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_journal import admit_recovery
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_retained import (
    load_retained_admission,
    read_historical_completion,
    resume_retained_recovery,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads
from concord.storage_transaction import owner_payload

_CHILD = """
import json
import os
import sys
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from concord.model_conversion import record_from_dict
import concord.storage as storage

root, ready, fixture = map(Path, sys.argv[1:4])
stage = sys.argv[4]
records = json.loads(fixture.read_text(encoding="utf-8"))["records"]
activity = record_from_dict("activity", records[0]["body"])
session = record_from_dict("session", records[1]["body"])
work = activity.work_reference
sync = storage._fsync_directory_if_supported
unlink = Path.unlink
initial = stage.startswith("initial")

def pause():
    temporary = ready.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "stage": stage, "pid": os.getpid(), "ppid": os.getppid()
    }), encoding="utf-8")
    temporary.replace(ready)
    threading.Event().wait(120)
    os._exit(124)

def at_sync(path):
    sync(path)
    if stage.endswith("owner") and path.name == ".locks":
        if (path / "write.lock").is_file():
            pause()

def at_unlink(path, *args, **kwargs):
    unlink(path, *args, **kwargs)
    if stage.endswith("cleaned") and path.name == "transaction.publication.json":
        pause()
    if stage.endswith("publication") and path.name == "transaction.prepared.json":
        pause()

with patch.object(storage, "_fsync_directory_if_supported", at_sync):
    with patch.object(Path, "unlink", at_unlink):
        storage.commit_record_batch(
            root, work, (activity, session) if initial else
            (replace(session, notes="advancing owner witness"),),
            expected_snapshot_revision=None if initial else 1,
        )
raise AssertionError("Requested boundary not reached")
"""


@pytest.mark.parametrize(
    "stage,revision", [
        ("initial-owner", None), ("advance-owner", 1),
        ("initial-cleaned", 1), ("advance-cleaned", 2),
    ],
)
def test_actual_owner_only_fence_recovery(storage_case, tmp_path, stage, revision):
    _assert_cleanup_recovery(storage_case, tmp_path, stage, revision, "owner_only")


@pytest.mark.parametrize(
    "stage,revision", [("initial-publication", 1), ("advance-publication", 2)],
)
def test_actual_publication_only_recovery(storage_case, tmp_path, stage, revision):
    _assert_cleanup_recovery(
        storage_case, tmp_path, stage, revision, "publication_only",
    )


def _assert_cleanup_recovery(storage_case, tmp_path, stage, revision, mode):
    root, activity, session = storage_case
    work = activity.work_reference
    if stage.startswith("advance"):
        _seed(storage_case)
    ready = tmp_path / "owner-ready.json"
    log_path = tmp_path / "owner-child.log"
    fixture = (
        Path(__file__).parent / "fixtures" / "native_records"
        / "evidence_only_activity.json"
    )
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(root), str(ready), str(fixture), stage],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            marker = _wait_for_marker(
                process, ready, log_path, deadline=time.monotonic() + 45,
            )
            with paused_writer(process, marker, stage):
                plan = prepare_recovery_plan(root, work)
                assert plan.mode == mode
                with pytest.raises(RecoveryGuardBusy):
                    admit_recovery(root, plan, _approved(plan))
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    observation = inspect_recovery_state(root, work)
    assert observation.transaction_phase == mode
    before = _inventory(root)
    plan = prepare_recovery_plan(root, work)
    assert plan.mode == mode
    assert plan.current_revision == revision
    expected_fences = [".locks/write.lock"]
    if mode == "publication_only":
        expected_fences.insert(0, ".locks/transaction.publication.json")
    assert [action.source for action in plan.actions] == expected_fences
    assert all(action.kind == "finalize_fence" for action in plan.actions)
    assert _inventory(root) == before
    state = state_path(root, work)
    committed = {
        entry.relative_path: (state / entry.relative_path).read_bytes()
        for entry in plan.entries if entry.classification == "committed"
    }
    fences = {name: (state / name).read_bytes() for name in expected_fences}
    approval = _approved(plan)
    admitted = admit_recovery(root, plan, approval)
    assert load_retained_admission(root, work).plan == plan
    if stage.endswith("owner") or stage == "initial-publication":
        preserved = execute_preservation(root, plan, approval, admitted)
        result = finalize_recovery(root, plan, approval, admitted, preserved)
    else:
        result = resume_retained_recovery(
            root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
            exclusive_local_custody=True,
        )
    assert not write_lock_path(root, work).exists()
    assert not (state / "recovery").exists()
    assert all((state / name).read_bytes() == raw for name, raw in committed.items())
    archive = state / result.archive_relative_path / plan.transaction_token
    assert all((archive / "preserved" / name).read_bytes() == raw
               for name, raw in fences.items())
    assert all(not (state / name).exists() for name in fences)
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    before_archive = _inventory(archive)
    changed = replace(session, notes="after owner-only recovery")
    records = (activity, changed) if revision is None else (changed,)
    result = storage.commit_record_batch(
        root, work, records, expected_snapshot_revision=revision,
    )
    assert result.snapshot_revision == (revision or 0) + 1
    rebuild_catalog(root, work)
    assert _inventory(archive) == before_archive


@pytest.mark.parametrize("change", [
    "legacy", "foreign", "orphan", "unknown", "catalog", "pointer",
    "publication", "guard", "empty_directory",
])
def test_owner_only_refuses_unproven_namespace(storage_case, change):
    root, work, _ = _seed(storage_case)
    fence = write_lock_path(root, work)
    fence.write_bytes(canonical_json_bytes(owner_payload(work, "canonical_commit")))
    state = state_path(root, work)
    if change == "legacy":
        fence.write_bytes(b"legacy")
    elif change == "foreign":
        value = strict_json_loads(fence.read_bytes())
        value["host"] += "-foreign"
        fence.write_bytes(canonical_json_bytes(value))
    elif change == "orphan":
        snapshot_path(root, work, 2).write_bytes(b"unexplained")
    elif change == "unknown":
        (state / "unknown").write_bytes(b"unexplained")
    elif change == "catalog":
        catalog_lock_path(root, work).write_bytes(b"unknown catalog")
    elif change == "pointer":
        current_snapshot_path(root, work).unlink()
    elif change == "publication":
        transaction_publication_path(root, work).write_bytes(b"partial")
    elif change == "guard":
        canonical_guard_path(root, work).unlink()
    else:
        (state / "records" / "activity" / "unexplained").mkdir()
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


def test_owner_only_plan_changed_fence_refused(storage_case):
    root, work, _ = _seed(storage_case)
    fence = write_lock_path(root, work)
    fence.write_bytes(canonical_json_bytes(owner_payload(work, "canonical_commit")))
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    fence.write_bytes(canonical_json_bytes(owner_payload(work, "canonical_commit")))
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        admit_recovery(root, plan, approval)
    assert _inventory(root) == before


def test_owner_only_requires_existing_guard(storage_case):
    root, work, _ = _seed(storage_case)
    write_lock_path(root, work).write_bytes(
        canonical_json_bytes(owner_payload(work, "canonical_commit"))
    )
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            admit_recovery(root, plan, approval)
    assert _inventory(root) == before


def _publication_only(case, monkeypatch):
    root, activity, session = case
    work = activity.work_reference
    original = Path.unlink

    def fail(path, *args, **kwargs):
        if path == transaction_publication_path(root, work):
            raise OSError("synthetic cleanup interruption")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", fail)
        with pytest.raises(ConcordStoragePartialSuccessError) as caught:
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None,
            )
    assert caught.value.pointer_published
    assert not transaction_prepared_path(root, work).exists()
    return root, work


@pytest.mark.parametrize("change", [
    "revision", "digest", "token", "work", "prepared_digest",
    "noncanonical", "partial", "missing_pointer", "orphan",
    "missing_owner", "foreign_owner", "catalog", "damaged_record",
])
def test_publication_only_refuses_unproven_state(storage_case, monkeypatch, change):
    root, work = _publication_only(storage_case, monkeypatch)
    state = state_path(root, work)
    path = transaction_publication_path(root, work)
    value = strict_json_loads(path.read_bytes())
    if change == "revision":
        value["snapshot_revision"] = 2
    elif change == "digest":
        value["snapshot_sha256"] = "0" * 64
    elif change == "token":
        value["token"] = "0" * 32
    elif change == "work":
        value["work"]["work_id"] = "other"
    elif change == "prepared_digest":
        value["prepared_sha256"] = "invalid"
    if change in {"revision", "digest", "token", "work", "prepared_digest"}:
        path.write_bytes(canonical_json_bytes(value))
    elif change == "noncanonical":
        path.write_bytes(path.read_bytes() + b" ")
    elif change == "partial":
        path.write_bytes(b"{")
    elif change == "missing_pointer":
        current_snapshot_path(root, work).unlink()
    elif change == "orphan":
        snapshot_path(root, work, 2).write_bytes(b"unexplained")
    elif change == "missing_owner":
        write_lock_path(root, work).unlink()
    elif change == "foreign_owner":
        fence = write_lock_path(root, work)
        owner = strict_json_loads(fence.read_bytes())
        owner["host"] += "-foreign"
        fence.write_bytes(canonical_json_bytes(owner))
    elif change == "catalog":
        catalog_lock_path(root, work).write_bytes(b"unknown")
    else:
        next((state / "records").rglob("1.json")).write_bytes(b"damaged")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


def test_publication_only_changed_review_refused(storage_case, monkeypatch):
    root, work = _publication_only(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    path = transaction_publication_path(root, work)
    value = strict_json_loads(path.read_bytes())
    # A well-formed prepared digest is not independently verifiable here;
    # changing it after review still invalidates the exact approved plan.
    original = value["prepared_sha256"]
    value["prepared_sha256"] = "0" * 64 if original != "0" * 64 else "1" * 64
    path.write_bytes(canonical_json_bytes(value))
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        admit_recovery(root, plan, _approved(plan))
    assert _inventory(root) == before
