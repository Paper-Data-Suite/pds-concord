"""R1-I-B2a: exact reviewed preservation of noncanonical pointer temps."""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from issue180_crash_witness import paused_writer
from test_issue180_owner_only_recovery import _publication_only
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory, _seed
from test_issue180_recovery_restart import _kill_at, _wait_for_marker
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_bundle as bundle
from concord.menu_recovery import _summary
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogConflictError,
    ConcordStorageConflictError,
)
from concord.storage_paths import (
    canonical_guard_path,
    current_snapshot_path,
    snapshot_path,
    state_path,
    write_lock_path,
)
from concord.storage_recovery_disposition import inspect_recovery_disposition
from concord.storage_recovery_finalization import _check_action_scope
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_journal import admit_recovery
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_replay import resume_recovery
from concord.storage_recovery_restart import assess_recovery_restart
from concord.storage_recovery_retained import (
    load_retained_admission,
    read_historical_completion,
    resume_retained_recovery,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads
from concord.storage_transaction import owner_payload

FIXTURE = (
    Path(__file__).parent / "fixtures" / "native_records"
    / "evidence_only_activity.json"
)

_CHILD = """
import hashlib
import json
import os
import sys
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from concord.model_conversion import record_from_dict
from concord.storage_paths import current_snapshot_path
import concord.storage as storage

root, ready, fixture = map(Path, sys.argv[1:4])
stage = sys.argv[4]
records = json.loads(fixture.read_text(encoding="utf-8"))["records"]
activity = record_from_dict("activity", records[0]["body"])
session = record_from_dict("session", records[1]["body"])
work = activity.work_reference
original_replace = os.replace
target = current_snapshot_path(root, work)

def at_replace(src, dst, *args, **kwargs):
    if Path(dst) == target:
        # The real _publish has written, flushed, fsynced and closed src.
        temporary = Path(src)
        raw = temporary.read_bytes()
        marker = ready.with_suffix(".tmp")
        marker.write_text(json.dumps({
            "stage": stage, "pid": os.getpid(), "ppid": os.getppid(),
            "name": temporary.name, "sha256": hashlib.sha256(raw).hexdigest(),
        }), encoding="utf-8")
        original_replace(marker, ready)
        threading.Event().wait(120)
        os._exit(124)
    return original_replace(src, dst, *args, **kwargs)

with patch.object(os, "replace", at_replace):
    storage.commit_record_batch(
        root, work, (activity, session) if stage == "initial" else
        (replace(session, notes="interrupted pointer"),),
        expected_snapshot_revision=None if stage == "initial" else 1,
    )
raise AssertionError("Actual pointer replacement was not reached")
"""


def _committed(state, plan):
    return {
        e.relative_path: (state / e.relative_path).read_bytes()
        for e in plan.entries if e.classification == "committed"
    }


def _archive_and_verify(root, work, plan, approval, expected, result):
    state = state_path(root, work)
    archive = state / result.archive_relative_path
    assert not (state / "recovery").exists()
    assert all((state / name).read_bytes() == raw
               for name, raw in expected.items())
    for action in plan.actions:
        assert not (state / action.source).exists()
        if action.destination is not None:
            copy = archive / Path(action.destination).relative_to("recovery")
            assert hashlib.sha256(copy.read_bytes()).hexdigest() == action.sha256
    assert load_retained_admission(
        root, work, token=plan.transaction_token, archived=True,
    ).plan == plan
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    assert assess_recovery_restart(root, plan, approval).phase == "archived"
    before = _inventory(root)
    assert resume_recovery(root, plan, approval) == result
    assert _inventory(root) == before
    return archive


def _finish_review(root, work, plan, directory):
    approval = _approved(plan)
    directory.mkdir()
    path = bundle.export_review_bundle(root, plan, approval, directory)
    loaded = bundle.load_review_bundle(root, work, path)
    assert loaded.plan == plan and loaded.approval == approval
    bundle.admit_exported_review(
        root, work, path, reviewed_bundle_sha256=loaded.bundle_sha256,
        actor=approval.actor, exclusive_local_custody=True,
    )
    assert load_retained_admission(root, work).plan == plan
    return approval


@pytest.mark.parametrize("stage", ["existing", "initial"])
def test_actual_pointer_replace_boundary(storage_case, tmp_path, stage):
    root, activity, session = storage_case
    work = activity.work_reference
    if stage == "existing":
        _seed(storage_case)
    state = state_path(root, work)
    pointer = current_snapshot_path(root, work)
    old = pointer.read_bytes() if stage == "existing" else None
    ready = tmp_path / "pointer-ready.json"
    log_path = tmp_path / "pointer-child.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(root), str(ready),
             str(FIXTURE), stage],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            marker = _wait_for_marker(
                process, ready, log_path, deadline=time.monotonic() + 45,
            )
            with paused_writer(process, marker, stage):
                temporary = state / marker["name"]
                raw = temporary.read_bytes()
                assert hashlib.sha256(raw).hexdigest() == marker["sha256"]
                predicted = strict_json_loads(raw)
                revision = 2 if stage == "existing" else 1
                assert predicted["snapshot_revision"] == revision
                assert predicted["snapshot_sha256"] == hashlib.sha256(
                    snapshot_path(root, work, revision).read_bytes()
                ).hexdigest()
                if stage == "existing":
                    assert pointer.read_bytes() == old
                    plan = prepare_recovery_plan(root, work)
                    with pytest.raises(RecoveryGuardBusy):
                        admit_recovery(root, plan, _approved(plan))
                else:
                    assert not pointer.exists()
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    assert temporary.read_bytes() == raw
    if stage == "initial":
        before = _inventory(root)
        assert not pointer.exists()
        with pytest.raises(RecoveryPlanBlocked, match="committed_closure_unverified"):
            prepare_recovery_plan(root, work)
        assert inspect_recovery_disposition(root, work).kind == "operator_required"
        assert _inventory(root) == before
        return
    # A separate unrelated partial temp must not poison a proven rollback.
    stray = state / ".current.json.unrelated.tmp"
    stray.write_bytes(b"{")
    plan = prepare_recovery_plan(root, work)
    assert plan.mode == "preserve_base" and plan.current_revision == 1
    assert {temporary.name, stray.name} <= {
        a.source for a in plan.actions if a.kind == "preserve_file"
    }
    expected = _committed(state, plan)
    approval = _finish_review(root, work, plan, tmp_path / "reviews")
    result = resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    archive = _archive_and_verify(root, work, plan, approval, expected, result)
    preserved = archive / plan.transaction_token / "preserved"
    assert (preserved / temporary.name).read_bytes() == raw
    assert (preserved / stray.name).read_bytes() == b"{"
    assert pointer.read_bytes() == old
    changed = replace(session, notes="after recovered pointer")
    assert storage.commit_record_batch(
        root, work, (changed,), expected_snapshot_revision=1,
    ).snapshot_revision == 2
    assert storage.commit_record_batch(
        root, work, (changed,), expected_snapshot_revision=2,
    ).no_op
    rebuild_catalog(root, work)


@pytest.mark.parametrize("raw", [b"", b"{", b"unrelated bytes"])
def test_healthy_cleanup_review_and_replay(storage_case, tmp_path, raw):
    root, work, session = _seed(storage_case)
    catalog = rebuild_catalog(root, work)
    original_catalog = catalog.read_bytes()
    state = state_path(root, work)
    temporary = state / ".current.json.stray.tmp"
    temporary.write_bytes(raw)
    # Ordinary safe writes remain available, and do not erase debris.
    assert storage.commit_record_batch(
        root, work, (session,), expected_snapshot_revision=1,
    ).no_op
    assert temporary.read_bytes() == raw
    before = _inventory(root)
    disposition = inspect_recovery_disposition(root, work)
    plan = prepare_recovery_plan(root, work)
    assert disposition.kind == "review_plan" and disposition.plan == plan
    assert "left over" in " ".join(_summary(disposition))
    assert plan.mode == "pointer_cleanup"
    assert len(plan.actions) == 1 and plan.actions[0].source == temporary.name
    assert plan.actions[0].kind == "preserve_file"
    assert _inventory(root) == before
    expected = _committed(state, plan)
    approval = _finish_review(root, work, plan, tmp_path / "reviews")
    admitted = _inventory(root)
    with pytest.raises(ConcordStorageConflictError):
        storage.commit_record_batch(
            root, work, (replace(session, notes="blocked"),),
            expected_snapshot_revision=1,
        )
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    assert _inventory(root) == admitted
    result = resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    archive = _archive_and_verify(root, work, plan, approval, expected, result)
    assert (archive / plan.transaction_token / "preserved" /
            temporary.name).read_bytes() == raw
    assert catalog.read_bytes() == original_catalog
    assert inspect_recovery_disposition(root, work).kind == "no_interruption_observed"
    # A later cleanup of the same name and bytes has independent evidence.
    old_archive = _inventory(archive)
    temporary.write_bytes(raw)
    next_plan = prepare_recovery_plan(root, work)
    assert next_plan.transaction_token != plan.transaction_token
    next_approval = _approved(next_plan)
    admit_recovery(root, next_plan, next_approval)
    resume_recovery(root, next_plan, next_approval)
    assert _inventory(archive) == old_archive
    assert storage.commit_record_batch(
        root, work, (replace(session, notes="later safe save"),),
        expected_snapshot_revision=1,
    ).snapshot_revision == 2


@pytest.mark.parametrize(
    "mode", ["preserve_published", "owner_only", "publication_only"],
)
def test_stray_does_not_poison_other_verified_recovery_modes(
    storage_case, monkeypatch, mode,
):
    if mode == "preserve_published":
        root, work = _interrupted(storage_case, monkeypatch, published=True)
    elif mode == "publication_only":
        root, work = _publication_only(storage_case, monkeypatch)
    else:
        root, work, _ = _seed(storage_case)
        write_lock_path(root, work).write_bytes(
            canonical_json_bytes(owner_payload(work, "canonical_commit"))
        )
    state = state_path(root, work)
    temporary = state / ".current.json.foreign.tmp"
    temporary.write_bytes(b"unrelated")
    plan = prepare_recovery_plan(root, work)
    assert plan.mode == mode and plan.current_revision is not None
    expected = _committed(state, plan)
    approval = _approved(plan)
    admit_recovery(root, plan, approval)
    result = resume_recovery(root, plan, approval)
    archive = _archive_and_verify(root, work, plan, approval, expected, result)
    assert (archive / plan.transaction_token / "preserved" /
            temporary.name).read_bytes() == b"unrelated"


@pytest.mark.parametrize(
    "damage", ["hardlink", "directory", "unknown", "future", "pointer"],
)
def test_cleanup_refuses_unsafe_or_unverified_namespace(storage_case, damage):
    root, work, _ = _seed(storage_case)
    state = state_path(root, work)
    temporary = state / ".current.json.stray.tmp"
    if damage == "hardlink":
        os.link(current_snapshot_path(root, work), temporary)
    elif damage == "directory":
        temporary.mkdir()
    else:
        temporary.write_bytes(b"{")
        if damage == "unknown":
            (state / ".current.json.bad.extra").write_bytes(b"unknown")
        elif damage == "future":
            snapshot_path(root, work, 2).write_bytes(b"unknown")
        else:
            current_snapshot_path(root, work).write_bytes(b"broken")
    before = _inventory(root)
    assert inspect_recovery_disposition(root, work).kind == "operator_required"
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


def test_cleanup_requires_exact_review_and_free_guard(storage_case):
    root, work, _ = _seed(storage_case)
    temporary = state_path(root, work) / ".current.json.stray.tmp"
    temporary.write_bytes(b"old")
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            admit_recovery(root, plan, approval)
    assert _inventory(root) == before
    temporary.write_bytes(b"changed")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="preconditions_changed"):
        admit_recovery(root, plan, approval)
    assert _inventory(root) == before
    forged = replace(
        plan, actions=(replace(plan.actions[0], source="current.json"),),
    )
    with pytest.raises(RecoveryPlanBlocked):
        _check_action_scope(forged)


@pytest.mark.parametrize(
    "stage", ["first-copy", "first-source", "completion", "archived"],
)
def test_cleanup_survives_actual_recovery_interruption(storage_case, tmp_path, stage):
    root, work, _ = _seed(storage_case)
    state = state_path(root, work)
    (state / ".current.json.stray.tmp").write_bytes(b"stray")
    plan = prepare_recovery_plan(root, work)
    expected = _committed(state, plan)
    approval = _approved(plan)
    _kill_at(root, work, tmp_path, stage)
    result = resume_recovery(root, plan, approval)
    _archive_and_verify(root, work, plan, approval, expected, result)


@pytest.mark.parametrize("stage", ["partial-admission", "partial-copy"])
def test_cleanup_survives_exported_prefix_repair(storage_case, tmp_path, stage):
    root, work, _ = _seed(storage_case)
    state = state_path(root, work)
    (state / ".current.json.stray.tmp").write_bytes(b"synthetic partial source")
    plan = prepare_recovery_plan(root, work)
    expected = _committed(state, plan)
    approval = _approved(plan)
    directory = tmp_path / "reviews"
    directory.mkdir()
    path = bundle.export_review_bundle(root, plan, approval, directory)
    _kill_at(root, work, tmp_path, stage)
    loaded = bundle.load_review_bundle(root, work, path)
    repair = bundle.prepare_exported_prefix_repair(root, work, path)
    bundle.complete_exported_prefix_repair(
        root, work, path, repair, reviewed_repair_sha256=repair.sha256,
        reviewed_bundle_sha256=loaded.bundle_sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    result = resume_recovery(root, plan, approval)
    _archive_and_verify(root, work, plan, approval, expected, result)
