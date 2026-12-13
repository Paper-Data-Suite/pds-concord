from __future__ import annotations

import shutil
from dataclasses import replace

import pytest
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_issue180_recovery_restart import _kill_at
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_bundle as bundle
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import ConcordStorageError
from concord.storage_paths import canonical_guard_path, state_path
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_retained import (
    load_retained_admission,
    resume_retained_recovery,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads


def _export(case, monkeypatch, tmp_path):
    root, work = _interrupted(case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    directory = tmp_path / "reviews"
    directory.mkdir()
    before = _inventory(root)
    path = bundle.export_review_bundle(root, plan, approval, directory)
    assert _inventory(root) == before
    return root, work, plan, approval, path


def _renewed(loaded):
    return {
        "reviewed_bundle_sha256": loaded.bundle_sha256,
        "actor": loaded.approval.actor,
        "exclusive_local_custody": True,
    }


def test_review_bundle_roundtrip_and_admission(storage_case, monkeypatch, tmp_path):
    root, work, plan, approval, path = _export(storage_case, monkeypatch, tmp_path)
    before = _inventory(root)
    raw = path.read_bytes()
    assert b"private synthetic content" not in raw
    assert strict_json_loads(raw)["status"] == "reviewed_not_admitted"
    assert not (state_path(root, work) / "recovery").exists()
    loaded = bundle.load_review_bundle(root, work, path)
    assert loaded.plan == plan and loaded.approval == approval
    assert loaded.bundle_sha256 == bundle._digest(raw)
    assert _inventory(root) == before
    admitted = bundle.admit_exported_review(root, work, path, **_renewed(loaded))
    assert admitted.journal_sha256 == loaded.admission_template_sha256
    assert load_retained_admission(root, work).plan == plan
    assert path.read_bytes() == raw


@pytest.mark.parametrize(
    "stage", ["recovery-root", "token-directory", "partial-admission", "partial-copy"],
)
def test_exported_review_recovers_after_process_death(
    storage_case, monkeypatch, tmp_path, stage
):
    root, work, plan, _, path = _export(storage_case, monkeypatch, tmp_path)
    raw = path.read_bytes()
    _kill_at(root, work, tmp_path, stage)
    before = _inventory(root)
    loaded = bundle.load_review_bundle(root, work, path)
    proposed = bundle.prepare_exported_prefix_repair(root, work, path)
    assert _inventory(root) == before
    assessment = bundle.complete_exported_prefix_repair(
        root, work, path, proposed, reviewed_repair_sha256=proposed.sha256,
        **_renewed(loaded),
    )
    assert assessment.phase in {"admitted", "preserving"}
    result = resume_retained_recovery(
        root, work, reviewed_plan_sha256=loaded.plan.sha256,
        actor=loaded.approval.actor, exclusive_local_custody=True,
    )
    assert result.plan_sha256 == plan.sha256
    assert path.read_bytes() == raw
    current = storage.load_current_record_graph(root, work)
    assert current.snapshot_revision == 1
    assert storage.commit_record_batch(
        root, work, (replace(current.graph.sessions[0], notes="after export repair"),),
        expected_snapshot_revision=1,
    ).snapshot_revision == 2
    rebuild_catalog(root, work)


@pytest.mark.parametrize("change", ["digest", "actor", "custody", "truthy_custody"])
def test_export_is_not_current_authorization(
    storage_case, monkeypatch, tmp_path, change
):
    root, work, _, _, path = _export(storage_case, monkeypatch, tmp_path)
    loaded = bundle.load_review_bundle(root, work, path)
    kwargs = _renewed(loaded)
    if change == "digest":
        kwargs["reviewed_bundle_sha256"] = "0" * 64
    elif change == "actor":
        kwargs["actor"] = "another operator"
    elif change == "custody":
        kwargs["exclusive_local_custody"] = False
    else:
        kwargs["exclusive_local_custody"] = 1
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="renewed_approval"):
        bundle.admit_exported_review(root, work, path, **kwargs)
    assert _inventory(root) == before


@pytest.mark.parametrize("change", ["partial", "extra", "status", "template", "name"])
def test_invalid_bundle_refused(storage_case, monkeypatch, tmp_path, change):
    root, work, _, _, path = _export(storage_case, monkeypatch, tmp_path)
    raw = path.read_bytes()
    value = strict_json_loads(raw)
    if change == "partial":
        path.write_bytes(raw[:10])
    elif change == "name":
        path = path.rename(path.with_name("wrong.review.json"))
    else:
        if change == "extra":
            value["unexpected"] = "unknown"
        elif change == "status":
            value["status"] = "admitted_pending"
        else:
            value["admission_template"]["plan_sha256"] = "0" * 64
        path.write_bytes(canonical_json_bytes(value))
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        bundle.load_review_bundle(root, work, path)
    assert _inventory(root) == before


def test_export_refuses_collision_inside_workspace_and_busy_guard(
    storage_case, monkeypatch, tmp_path
):
    root, work, plan, approval, path = _export(storage_case, monkeypatch, tmp_path)
    before, raw = _inventory(root), path.read_bytes()
    with pytest.raises(ConcordStorageError):
        bundle.export_review_bundle(root, plan, approval, path.parent)
    with pytest.raises(RecoveryPlanBlocked, match="outside_workspace"):
        bundle.export_review_bundle(root, plan, approval, root)
    other = tmp_path / "other"
    other.mkdir()
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            bundle.export_review_bundle(root, plan, approval, other)
    assert not tuple(other.iterdir())
    assert _inventory(root) == before and path.read_bytes() == raw


def test_bundle_cannot_authorize_copied_workspace(storage_case, monkeypatch, tmp_path):
    root, work, _, _, path = _export(storage_case, monkeypatch, tmp_path)
    copy = tmp_path / "copied"
    shutil.copytree(root, copy)
    before = _inventory(copy)
    with pytest.raises(RecoveryPlanBlocked, match="binding"):
        bundle.load_review_bundle(copy, work, path)
    assert _inventory(copy) == before


def test_admission_revalidates_exported_plan(storage_case, monkeypatch, tmp_path):
    root, work, plan, _, path = _export(storage_case, monkeypatch, tmp_path)
    loaded = bundle.load_review_bundle(root, work, path)
    action = next(a for a in plan.actions if a.kind == "preserve_file")
    (state_path(root, work) / action.source).write_bytes(b"changed source")
    before, raw = _inventory(root), path.read_bytes()
    with pytest.raises(RecoveryPlanBlocked):
        bundle.admit_exported_review(root, work, path, **_renewed(loaded))
    assert _inventory(root) == before and path.read_bytes() == raw


def test_prefix_repair_refuses_changed_bundle_review(
    storage_case, monkeypatch, tmp_path
):
    root, work, _, _, path = _export(storage_case, monkeypatch, tmp_path)
    loaded = bundle.load_review_bundle(root, work, path)
    _kill_at(root, work, tmp_path, "partial-admission")
    proposal = bundle.prepare_exported_prefix_repair(root, work, path)
    before = _inventory(root)
    kwargs = _renewed(loaded)
    kwargs["reviewed_bundle_sha256"] = "0" * 64
    with pytest.raises(RecoveryPlanBlocked, match="renewed_approval"):
        bundle.complete_exported_prefix_repair(
            root, work, path, proposal, reviewed_repair_sha256=proposal.sha256,
            **kwargs,
        )
    assert _inventory(root) == before
