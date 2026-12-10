from __future__ import annotations

import hashlib
import shutil
from dataclasses import replace

import pytest
from test_storage import storage_case as storage_case

import concord.storage as storage
from concord.storage_errors import ConcordStoragePartialSuccessError
from concord.storage_paths import (
    catalog_lock_path,
    current_snapshot_path,
    snapshot_path,
    state_path,
    transaction_prepared_path,
    write_lock_path,
)
from concord.storage_recovery_plan import (
    RecoveryPlanBlocked,
    prepare_recovery_plan,
    revalidate_recovery_plan,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads


def _inventory(root):
    return {
        path.relative_to(root).as_posix(): (
            "directory" if path.is_dir()
            else hashlib.sha256(path.read_bytes()).hexdigest()
        )
        for path in root.rglob("*")
    }


def _seed(case):
    root, activity, session = case
    work = activity.work_reference
    storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    return root, work, session


def _interrupted(case, monkeypatch, *, initial=False, published=False):
    root, activity, session = case
    work = activity.work_reference
    if not initial:
        _seed(case)

    def fail(*args, **kwargs):
        raise OSError("synthetic interruption")

    with monkeypatch.context() as fault:
        if published:
            fault.setattr(storage, "load_current_record_graph", fail)
        else:
            fault.setattr(storage, "_publish", fail)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work,
                (activity, session) if initial else (
                    replace(session, notes="private synthetic content"),
                ),
                expected_snapshot_revision=None if initial else 1,
            )
    return root, work


def test_verified_base_plan_preserves_only_intended_unpublished_files(
    storage_case, monkeypatch
):
    root, work = _interrupted(storage_case, monkeypatch)
    before = _inventory(root)
    plan = prepare_recovery_plan(root, work)
    assert plan.mode == "preserve_base"
    assert plan.current_revision == 1
    moves = [a for a in plan.actions if a.kind == "preserve_file"]
    assert {a.source for a in moves} == {
        "snapshots/2.json",
        "records/session/evidence-session-1/revisions/2.json",
    }
    for action in moves:
        assert action.destination == (
            f"recovery/{plan.transaction_token}/preserved/{action.source}"
        )
        assert action.sha256 == before[
            (state_path(root, work) / action.source).relative_to(root).as_posix()
        ]
    assert not {a.source for a in plan.actions} & {
        e.relative_path for e in plan.entries if e.classification == "committed"
    }
    assert [a.source for a in plan.actions if a.kind == "finalize_fence"] == [
        ".locks/transaction.prepared.json",
        ".locks/transaction.publication.json",
        ".locks/write.lock",
    ]
    assert "private synthetic content" not in plan.canonical_bytes().decode()
    assert plan.sha256 == hashlib.sha256(plan.canonical_bytes()).hexdigest()
    assert prepare_recovery_plan(root, work) == plan
    revalidate_recovery_plan(root, plan, plan.sha256)
    assert _inventory(root) == before


def test_verified_published_plan_never_relocates_academic_bytes(
    storage_case, monkeypatch
):
    root, work = _interrupted(storage_case, monkeypatch, published=True)
    before = _inventory(root)
    plan = prepare_recovery_plan(root, work)
    assert plan.mode == "preserve_published"
    assert plan.current_revision == 2
    assert {a.kind for a in plan.actions} == {"finalize_fence"}
    assert _inventory(root) == before


def test_pristine_initial_prepublication_plan(storage_case, monkeypatch):
    root, activity, session = storage_case
    work = activity.work_reference
    original = storage._write_exclusive

    def interrupt(path, data):
        original(path, data)
        if path.name == "1.json" and path.parent.name == "revisions":
            raise OSError("synthetic interruption after first record")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_write_exclusive", interrupt)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None
            )
    before = _inventory(root)
    plan = prepare_recovery_plan(root, work)
    assert plan.mode == "initial_prepublication"
    assert plan.current_revision is None
    moves = [a.source for a in plan.actions if a.kind == "preserve_file"]
    assert "work.json" in moves
    assert "records/activity/evidence-activity/revisions/1.json" in moves
    removals = [a.source for a in plan.actions if a.kind == "remove_empty_directory"]
    assert removals == [
        "records/activity/evidence-activity/revisions",
        "records/activity/evidence-activity",
        "records/activity",
    ]
    assert _inventory(root) == before


def test_initial_publication_attempt_without_pointer_is_blocked(
    storage_case, monkeypatch
):
    root, work = _interrupted(storage_case, monkeypatch, initial=True)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="committed_closure_unverified"):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


def test_healthy_work_does_not_generate_recovery_plan(storage_case):
    root, work, _ = _seed(storage_case)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="transaction_unproven"):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


@pytest.mark.parametrize(
    "extra", [
        "legacy_fence", "catalog_fence", "foreign_owner",
        "unknown_path", "unrelated_orphan", "pointer_temp",
    ],
)
def test_unsafe_or_unexplained_state_blocks_plan(storage_case, monkeypatch, extra):
    root, work = _interrupted(storage_case, monkeypatch)
    if extra == "legacy_fence":
        write_lock_path(root, work).write_bytes(b"legacy lock")
    elif extra == "catalog_fence":
        catalog_lock_path(root, work).write_bytes(b"catalog lock")
    elif extra == "foreign_owner":
        fence = write_lock_path(root, work)
        owner = strict_json_loads(fence.read_bytes())
        owner["host"] += "-foreign"
        fence.write_bytes(canonical_json_bytes(owner))
    elif extra == "unknown_path":
        (state_path(root, work) / "unknown.bin").write_bytes(b"unknown")
    elif extra == "unrelated_orphan":
        snapshot_path(root, work, 3).write_bytes(b"unrelated")
    else:
        (state_path(root, work) / ".current.json.other.tmp").write_bytes(b"temp")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


def test_corrupt_committed_pointer_blocks_plan(storage_case, monkeypatch):
    root, work = _interrupted(storage_case, monkeypatch)
    current_snapshot_path(root, work).write_bytes(b"damaged")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
    assert _inventory(root) == before


def test_changed_bytes_or_digest_refuse_reviewed_plan(storage_case, monkeypatch):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    with pytest.raises(RecoveryPlanBlocked, match="digest_mismatch"):
        revalidate_recovery_plan(root, plan, "0" * 64)
    path = next(a.source for a in plan.actions if a.source.startswith("records/"))
    (state_path(root, work) / path).write_bytes(b"changed")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="preconditions_changed"):
        revalidate_recovery_plan(root, plan, plan.sha256)
    assert _inventory(root) == before


def test_plan_cannot_be_replayed_against_copied_workspace(
    storage_case, monkeypatch, tmp_path
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    copy = tmp_path / "copy"
    shutil.copytree(root, copy)
    with pytest.raises(RecoveryPlanBlocked, match="preconditions_changed"):
        revalidate_recovery_plan(copy, plan, plan.sha256)


def test_prepared_base_mismatch_is_blocked(storage_case, monkeypatch):
    root, work = _interrupted(storage_case, monkeypatch)
    prepared = transaction_prepared_path(root, work)
    value = strict_json_loads(prepared.read_bytes())
    value["base_pointer_sha256"] = "0" * 64
    prepared.write_bytes(canonical_json_bytes(value))
    with pytest.raises(RecoveryPlanBlocked):
        prepare_recovery_plan(root, work)
