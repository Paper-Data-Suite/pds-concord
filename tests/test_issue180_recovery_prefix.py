from __future__ import annotations

from dataclasses import replace

import pytest
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_issue180_recovery_restart import _kill_at
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_prefix as repair
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import ConcordStorageConflictError
from concord.storage_paths import canonical_guard_path, state_path
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_journal import RecoveryJournalPending
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_restart import assess_recovery_restart
from concord.storage_recovery_retained import resume_retained_recovery


def _interrupted_repair(case, monkeypatch, tmp_path, stage):
    root, work = _interrupted(case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    _kill_at(root, work, tmp_path, stage)
    return root, work, plan, approval


def _complete(root, plan, approval, proposal):
    return repair.complete_prefix_repair(
        root, plan, approval, proposal, reviewed_repair_sha256=proposal.sha256,
    )


@pytest.mark.parametrize(
    "stage,kind,phase", [
        ("recovery-root", "missing_admission", "admitted"),
        ("token-directory", "missing_admission", "admitted"),
        ("partial-admission", "admission_prefix", "admitted"),
        ("partial-copy", "copy_prefix", "preserving"),
    ],
)
def test_reviewed_prefix_completion_after_actual_death(
    storage_case, monkeypatch, tmp_path, stage, kind, phase
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    state = state_path(root, work)
    before = _inventory(root)
    assert assess_recovery_restart(root, plan, approval).phase == "blocked"
    proposal = repair.prepare_prefix_repair(root, plan, approval)
    assert proposal.kind == kind
    assert repair.prepare_prefix_repair(root, plan, approval) == proposal
    assert _inventory(root) == before
    path = state / proposal.relative_path
    prefix = path.read_bytes() if path.exists() else b""
    originals = {
        entry.relative_path: (state / entry.relative_path).read_bytes()
        for entry in plan.entries if entry.sha256 is not None
    }
    assert _complete(root, plan, approval, proposal).phase == phase
    assert path.read_bytes().startswith(prefix)
    assert repair._digest(path.read_bytes()) == proposal.expected_sha256
    assert all((state / name).read_bytes() == raw for name, raw in originals.items())
    current = storage.load_current_record_graph(root, work)
    with pytest.raises(ConcordStorageConflictError, match="Pending recovery"):
        storage.commit_record_batch(
            root, work, (current.graph.sessions[0],), expected_snapshot_revision=1,
        )
    result = resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    assert result.plan_sha256 == plan.sha256
    assert storage.commit_record_batch(
        root, work, (replace(current.graph.sessions[0], notes="after prefix repair"),),
        expected_snapshot_revision=1,
    ).snapshot_revision == 2
    rebuild_catalog(root, work)


@pytest.mark.parametrize(
    "change", ["bad_prefix", "changed_source", "unexpected", "missing_source"],
)
def test_partial_copy_refuses_unaccounted_state(
    storage_case, monkeypatch, tmp_path, change
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, "partial-copy",
    )
    state = state_path(root, work)
    proposal = repair.prepare_prefix_repair(root, plan, approval)
    action = next(a for a in plan.actions if a.destination == proposal.relative_path)
    if change == "bad_prefix":
        (state / proposal.relative_path).write_bytes(b"not an exact prefix")
    elif change == "changed_source":
        (state / action.source).write_bytes(b"changed source")
    elif change == "missing_source":
        (state / action.source).unlink()
    else:
        (state / "recovery" / plan.transaction_token / "unexpected").write_bytes(b"x")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        repair.prepare_prefix_repair(root, plan, approval)
    with pytest.raises(RecoveryPlanBlocked):
        _complete(root, plan, approval, proposal)
    assert _inventory(root) == before


def test_prefix_repair_requires_exact_review_and_guard(
    storage_case, monkeypatch, tmp_path
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, "partial-admission",
    )
    proposal = repair.prepare_prefix_repair(root, plan, approval)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="review_digest_mismatch"):
        repair.complete_prefix_repair(
            root, plan, approval, proposal, reviewed_repair_sha256="0" * 64,
        )
    with pytest.raises(RecoveryPlanBlocked):
        _complete(
            root, plan, replace(approval, exclusive_local_custody=False), proposal,
        )
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            _complete(root, plan, approval, proposal)
    assert _inventory(root) == before


@pytest.mark.parametrize("stage", ["partial-admission", "partial-copy"])
def test_second_partial_suffix_write_requires_fresh_review(
    storage_case, monkeypatch, tmp_path, stage
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    proposal = repair.prepare_prefix_repair(root, plan, approval)
    path = state_path(root, work) / proposal.relative_path
    prefix = path.read_bytes()
    original = repair.os.write

    def interrupt(fd, data):
        original(fd, data[:3])
        raise OSError("synthetic interrupted suffix write")

    with monkeypatch.context() as fault:
        fault.setattr(repair.os, "write", interrupt)
        with pytest.raises(RecoveryJournalPending):
            _complete(root, plan, approval, proposal)
    assert path.read_bytes().startswith(prefix)
    assert len(path.read_bytes()) == len(prefix) + 3
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="preconditions_changed"):
        _complete(root, plan, approval, proposal)
    assert _inventory(root) == before
    revised = repair.prepare_prefix_repair(root, plan, approval)
    assert revised.sha256 != proposal.sha256
    assert revised.prefix_size == proposal.prefix_size + 3
    assert _complete(root, plan, approval, revised).phase in {"admitted", "preserving"}
    assert repair._digest(path.read_bytes()) == revised.expected_sha256


def test_incomplete_admission_with_execution_evidence_refused(
    storage_case, monkeypatch, tmp_path
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, "partial-admission",
    )
    transaction = state_path(root, work) / "recovery" / plan.transaction_token
    (transaction / "execution.started.json").write_bytes(b"unknown")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="admission_not_prefix"):
        repair.prepare_prefix_repair(root, plan, approval)
    assert _inventory(root) == before
