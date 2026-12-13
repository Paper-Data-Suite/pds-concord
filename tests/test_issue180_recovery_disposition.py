from __future__ import annotations

from dataclasses import replace

import pytest
from pds_core.routing_models import ModuleWorkRef
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_plan import _interrupted, _inventory, _seed
from test_issue180_recovery_prefix import _interrupted_repair
from test_storage import storage_case as storage_case

import concord.storage_recovery_disposition as disposition
from concord.storage_paths import (
    canonical_guard_path,
    catalog_lock_path,
    current_snapshot_path,
    snapshot_path,
    state_path,
    write_lock_path,
)
from concord.storage_recovery_plan import prepare_recovery_plan
from concord.storage_serialization import canonical_json_bytes, strict_json_loads


def _inspect(root, work, **kwargs):
    before = _inventory(root)
    result = disposition.inspect_recovery_disposition(root, work, **kwargs)
    assert _inventory(root) == before
    return result


@pytest.mark.parametrize("seeded", [False, True])
def test_no_interruption_observed(storage_case, seeded):
    root, activity, _ = storage_case
    if seeded:
        _seed(storage_case)
    result = _inspect(root, activity.work_reference)
    assert result.kind == "no_interruption_observed"
    assert result.plan is None and result.restart is None and result.prefix is None
    assert "not a write-availability" in result.guidance


@pytest.mark.parametrize("published", [False, True])
def test_disposition_offers_review_of_exact_plan(storage_case, monkeypatch, published):
    root, work = _interrupted(storage_case, monkeypatch, published=published)
    result = _inspect(root, work)
    assert result.kind == "review_plan"
    assert result.plan == prepare_recovery_plan(root, work)
    assert "explicit authorization" in result.guidance
    assert "private synthetic content" not in repr(result)


@pytest.mark.parametrize("damage,reason", [
    ("legacy", "transaction_unproven"),
    ("foreign", "transaction_unproven"),
    ("unknown_path", "unsupported_namespace"),
    ("unrelated_orphan", "unexplained_material"),
    ("pointer_temp", "unexplained_material"),
    ("catalog", "catalog_fence"),
    ("pointer_damage", "committed_history_unverified"),
    ("missing_pointer", "initial_state_unproven"),
    ("initial_publication", "initial_state_unproven"),
    ("missing_guard", "guard_unavailable"),
    ("orphan_without_fence", "unexplained_material"),
    ("directory", "unexplained_material"),
])
def test_unproven_evidence_never_becomes_an_action(
    storage_case, monkeypatch, damage, reason,
):
    if damage == "orphan_without_fence":
        root, work, _ = _seed(storage_case)
    else:
        root, work = _interrupted(
            storage_case, monkeypatch, initial=damage == "initial_publication",
        )
    state = state_path(root, work)
    if damage == "legacy":
        write_lock_path(root, work).write_bytes(b"legacy lock")
    elif damage == "foreign":
        fence = write_lock_path(root, work)
        value = strict_json_loads(fence.read_bytes())
        value["host"] += "-foreign"
        fence.write_bytes(canonical_json_bytes(value))
    elif damage == "unknown_path":
        unknown = state / "unexplained"
        unknown.mkdir()
        (unknown / "private.txt").write_bytes(b"private synthetic payload")
    elif damage == "unrelated_orphan":
        snapshot_path(root, work, 3).write_bytes(b"unexplained")
    elif damage == "pointer_temp":
        (state / ".current.json.unknown.tmp").write_bytes(b"unexplained")
    elif damage == "catalog":
        catalog_lock_path(root, work).write_bytes(b"unproven catalog")
    elif damage == "pointer_damage":
        current_snapshot_path(root, work).write_bytes(b"damaged")
    elif damage == "missing_pointer":
        current_snapshot_path(root, work).unlink()
    elif damage == "missing_guard":
        canonical_guard_path(root, work).unlink()
    elif damage == "orphan_without_fence":
        snapshot_path(root, work, 2).write_bytes(b"unexplained")
    elif damage == "directory":
        (state / "records" / "activity" / "unexplained").mkdir()
    result = _inspect(root, work)
    assert result.kind == "operator_required"
    assert result.reason == reason
    assert result.plan is None and result.restart is None and result.prefix is None
    assert "private synthetic payload" not in repr(result)


def test_pending_retained_review(storage_case, monkeypatch):
    root, work, plan, _, _ = _admitted(storage_case, monkeypatch)
    result = _inspect(root, work)
    assert result.kind == "review_retained"
    assert result.plan == plan
    assert result.restart is not None and result.restart.phase == "admitted"
    assert result.prefix is None


@pytest.mark.parametrize("stage,kind", [
    ("partial-admission", "review_bundle"),
    ("partial-copy", "review_prefix"),
    ("partial-finalization", "review_prefix"),
])
def test_pending_incomplete_evidence_routes_without_repair(
    storage_case, monkeypatch, tmp_path, stage, kind,
):
    root, work, plan, _ = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    result = _inspect(root, work)
    assert result.kind == kind
    if kind == "review_prefix":
        assert result.plan == plan and result.prefix is not None
    else:
        assert result.plan is None and result.prefix is None


def test_unknown_pending_artifact_requires_operator(storage_case, monkeypatch):
    root, work, plan, _, _ = _admitted(storage_case, monkeypatch)
    transaction = state_path(root, work) / "recovery" / plan.transaction_token
    (transaction / "unknown").write_bytes(b"private synthetic payload")
    result = _inspect(root, work)
    assert result.kind == "operator_required"
    assert result.reason == "pending_evidence_unproven"
    assert result.plan is None and result.prefix is None
    assert "private synthetic payload" not in repr(result)


def test_changed_observation_does_not_offer_plan(storage_case, monkeypatch):
    root, work = _interrupted(storage_case, monkeypatch)
    initial = disposition.inspect_recovery_state(root, work)
    changed = replace(initial, stable_observation=False)
    observations = iter((initial, changed))
    monkeypatch.setattr(
        disposition, "inspect_recovery_state", lambda *a, **kw: next(observations),
    )
    result = _inspect(root, work)
    assert result.kind == "retry_observation"
    assert result.plan is None and result.restart is None and result.prefix is None


def test_standards_context_is_not_corruption(tmp_path):
    from issue140_slice2_fixtures import ACTIVITY_ID, SOURCE_CLASS, build_workspace

    fixture = build_workspace(tmp_path)
    work = ModuleWorkRef(
        module_id="concord", class_id=SOURCE_CLASS, work_id=ACTIVITY_ID,
    )
    result = _inspect(fixture.root, work)
    assert result.kind == "standards_required"
    assert result.plan is None
    verified = _inspect(fixture.root, work, standards_library=fixture.standards)
    assert verified.kind == "no_interruption_observed"
