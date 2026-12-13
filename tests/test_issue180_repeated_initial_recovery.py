from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest
from issue180_crash_witness import paused_writer
from test_issue180_owner_only_recovery import _CHILD as OWNER_CHILD
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _inventory
from test_issue180_recovery_restart import _wait_for_marker
from test_issue180_transaction_intent import _CHILD as INTENT_CHILD
from test_storage import storage_case as storage_case

import concord.storage as storage
from concord.storage_catalog import rebuild_catalog
from concord.storage_paths import (
    state_path,
    transaction_prepared_path,
    write_lock_path,
)
from concord.storage_recovery_diagnostics import inspect_recovery_state
from concord.storage_recovery_execution import execute_preservation
from concord.storage_recovery_finalization import finalize_recovery
from concord.storage_recovery_journal import admit_recovery
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_restart import assess_recovery_restart
from concord.storage_recovery_retained import (
    read_historical_completion,
    resume_retained_recovery,
    verify_initial_archives,
)
from concord.storage_transaction import owner_token, parse_prepared


def _kill_initial(root, directory, stage):
    directory.mkdir()
    ready = directory / "ready.json"
    log_path = directory / "child.log"
    fixture = (
        Path(__file__).parent / "fixtures" / "native_records"
        / "evidence_only_activity.json"
    )
    child = OWNER_CHILD if stage == "initial-owner" else INTENT_CHILD
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", child, str(root), str(ready), str(fixture), stage],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            marker = _wait_for_marker(
                process, ready, log_path, deadline=time.monotonic() + 45,
            )
            with paused_writer(process, marker, stage):
                pass
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0


def _initial_archive(case, tmp_path, *, stage="marker"):
    root, activity, _ = case
    work = activity.work_reference
    _kill_initial(root, tmp_path / "first", stage)
    plan = prepare_recovery_plan(root, work)
    assert plan.current_revision is None
    approval = _approved(plan)
    admission = admit_recovery(root, plan, approval)
    preserved = execute_preservation(root, plan, approval, admission)
    result = finalize_recovery(root, plan, approval, admission, preserved)
    archive = state_path(root, work) / result.archive_relative_path
    verify_initial_archives(root, work)
    return root, work, plan, result, archive


@pytest.mark.parametrize("first,second", [
    ("marker", "prepared"), ("prepared", "marker"),
    ("initial-owner", "marker"), ("marker", "initial-owner"),
])
def test_repeated_initial_recovery_after_verified_archive(
    storage_case, tmp_path, first, second
):
    root, work, old_plan, old_result, archive = _initial_archive(
        storage_case, tmp_path, stage=first,
    )
    old = _inventory(archive)
    _kill_initial(root, tmp_path / "second", second)
    observed = inspect_recovery_state(root, work)
    if second != "initial-owner":
        token = owner_token(write_lock_path(root, work).read_bytes(), work,
                            "canonical_commit")
        intent = parse_prepared(
            transaction_prepared_path(root, work).read_bytes(), work, token,
        )
        assert intent.base_revision == 0 and intent.initial_pristine
        assert observed.initial_prepublication_evidence
    else:
        assert observed.transaction_phase == "owner_only"
    before = _inventory(root)
    plan = prepare_recovery_plan(root, work)
    assert plan.current_revision is None
    assert plan.transaction_token != old_plan.transaction_token
    assert plan.mode == (
        "owner_only" if second == "initial-owner" else "initial_prepublication"
    )
    assert _inventory(root) == before
    approval = _approved(plan)
    admit_recovery(root, plan, approval)
    result = resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    assert assess_recovery_restart(root, plan, approval).phase == "archived"
    verify_initial_archives(root, work)
    assert _inventory(archive) == old
    state = state_path(root, work)
    assert not (state / "current.json").exists()
    assert not (state / "work.json").exists()
    _, activity, session = storage_case
    assert storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None,
    ).snapshot_revision == 1
    rebuild_catalog(root, work)
    assert read_historical_completion(
        root, work, token=old_plan.transaction_token,
        reviewed_plan_sha256=old_plan.sha256,
    ) == old_result
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    assert _inventory(archive) == old


@pytest.mark.parametrize("damage", ["receipt", "copy", "extra", "empty_root"])
def test_bad_prior_archive_prevents_initial_intent_evidence(
    storage_case, tmp_path, damage
):
    import shutil

    root, work, plan, _, archive = _initial_archive(storage_case, tmp_path)
    transaction = archive / plan.transaction_token
    if damage == "receipt":
        (transaction / "finalization.json").unlink()
    elif damage == "copy":
        action = next(a for a in plan.actions if a.destination is not None)
        (transaction / "preserved" / action.source).write_bytes(b"damaged")
    elif damage == "extra":
        (transaction / "unknown").write_bytes(b"unexplained")
    else:
        shutil.rmtree(archive)
    before = _inventory(archive.parent)
    with pytest.raises(RecoveryPlanBlocked):
        verify_initial_archives(root, work)
    assert _inventory(archive.parent) == before
    _kill_initial(root, tmp_path / "second", "prepared")
    token = owner_token(
        write_lock_path(root, work).read_bytes(), work, "canonical_commit",
    )
    intent = parse_prepared(
        transaction_prepared_path(root, work).read_bytes(), work, token,
    )
    assert not intent.initial_pristine
    assert not inspect_recovery_state(root, work).initial_prepublication_evidence
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


@pytest.mark.parametrize("phase", ["before_admission", "after_admission"])
def test_prior_archive_damage_invalidates_review(
    storage_case, tmp_path, phase
):
    root, work, old_plan, _, archive = _initial_archive(storage_case, tmp_path)
    _kill_initial(root, tmp_path / "second", "marker")
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    if phase == "after_admission":
        admit_recovery(root, plan, approval)
    (archive / old_plan.transaction_token / "finalization.json").write_bytes(b"x")
    before = _inventory(root)
    if phase == "before_admission":
        with pytest.raises(RecoveryPlanBlocked):
            admit_recovery(root, plan, approval)
    else:
        assert assess_recovery_restart(root, plan, approval).phase == "blocked"
        with pytest.raises(RecoveryPlanBlocked):
            resume_retained_recovery(
                root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
                exclusive_local_custody=True,
            )
    assert _inventory(root) == before


def test_published_archive_is_not_initial_absence_evidence(storage_case, monkeypatch):
    root, work, plan, approval, _ = _admitted(
        storage_case, monkeypatch, published=True,
    )
    resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="initial_archive_published"):
        verify_initial_archives(root, work)
    assert _inventory(root) == before
