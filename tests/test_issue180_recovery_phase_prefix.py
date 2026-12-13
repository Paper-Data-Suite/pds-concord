from __future__ import annotations

from dataclasses import replace

import pytest
from test_issue180_recovery_plan import _inventory
from test_issue180_recovery_prefix import _complete, _interrupted_repair
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_recovery_prefix as repair
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import ConcordStorageConflictError
from concord.storage_paths import state_path
from concord.storage_recovery_journal import RecoveryJournalPending
from concord.storage_recovery_plan import RecoveryPlanBlocked
from concord.storage_recovery_restart import assess_recovery_restart
from concord.storage_recovery_retained import (
    load_retained_admission,
    read_historical_completion,
    resume_retained_recovery,
)

_PHASES = [
    ("partial-start", "execution.started.json", "preserving"),
    ("partial-preservation", "preservation.json", "preserved"),
    ("partial-completion", "completion.json", "finalizing"),
    ("partial-finalization", "finalization.json", "ready_to_archive"),
]


@pytest.mark.parametrize("stage,filename,phase", _PHASES)
def test_phase_prefix_after_actual_death(
    storage_case, monkeypatch, tmp_path, stage, filename, phase
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    state = state_path(root, work)
    before = _inventory(root)
    assert assess_recovery_restart(root, plan, approval).phase == "blocked"
    retained = load_retained_admission(root, work)
    proposed = repair.prepare_prefix_repair(root, retained.plan, retained.approval)
    assert proposed.kind == "phase_prefix"
    assert proposed.relative_path.endswith("/" + filename)
    assert _inventory(root) == before
    path = state / proposed.relative_path
    prefix = path.read_bytes()
    assert _complete(root, retained.plan, retained.approval, proposed).phase == phase
    assert path.read_bytes().startswith(prefix)
    assert repair._digest(path.read_bytes()) == proposed.expected_sha256
    after = _inventory(root)
    assert set(after) == set(before)
    changed = {name for name in before if before[name] != after[name]}
    assert changed == {path.relative_to(root).as_posix()}
    current = storage.load_current_record_graph(root, work)
    with pytest.raises(ConcordStorageConflictError, match="Pending recovery"):
        storage.commit_record_batch(
            root, work, (current.graph.sessions[0],), expected_snapshot_revision=1,
        )
    result = resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    assert storage.commit_record_batch(
        root, work, (replace(current.graph.sessions[0], notes="after phase repair"),),
        expected_snapshot_revision=1,
    ).snapshot_revision == 2
    rebuild_catalog(root, work)


@pytest.mark.parametrize("stage,filename,phase", _PHASES)
def test_phase_nonprefix_refused(
    storage_case, monkeypatch, tmp_path, stage, filename, phase
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    proposed = repair.prepare_prefix_repair(root, plan, approval)
    (state_path(root, work) / proposed.relative_path).write_bytes(b"invalid")
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        repair.prepare_prefix_repair(root, plan, approval)
    with pytest.raises(RecoveryPlanBlocked):
        _complete(root, plan, approval, proposed)
    assert _inventory(root) == before


@pytest.mark.parametrize("stage,filename,phase", _PHASES)
def test_phase_prerequisites_must_be_proven(
    storage_case, monkeypatch, tmp_path, stage, filename, phase
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    proposed = repair.prepare_prefix_repair(root, plan, approval)
    state = state_path(root, work)
    transaction = state / "recovery" / plan.transaction_token
    if stage == "partial-start":
        (transaction / "preserved").mkdir()
    elif stage == "partial-preservation":
        action = next(a for a in plan.actions if a.kind == "preserve_file")
        (state / action.destination).unlink()
    elif stage == "partial-completion":
        (state / ".locks" / "transaction.prepared.json").unlink()
    else:
        (transaction / "completion.json").unlink()
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        repair.prepare_prefix_repair(root, plan, approval)
    with pytest.raises(RecoveryPlanBlocked):
        _complete(root, plan, approval, proposed)
    assert _inventory(root) == before


def test_phase_suffix_interruption_requires_new_review(
    storage_case, monkeypatch, tmp_path,
):
    root, work, plan, approval = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, "partial-finalization",
    )
    proposed = repair.prepare_prefix_repair(root, plan, approval)
    path = state_path(root, work) / proposed.relative_path
    prefix = path.read_bytes()
    original = repair.os.write

    def interrupt(fd, data):
        original(fd, data[:3])
        raise OSError("synthetic interrupted receipt suffix")

    with monkeypatch.context() as fault:
        fault.setattr(repair.os, "write", interrupt)
        with pytest.raises(RecoveryJournalPending):
            _complete(root, plan, approval, proposed)
    assert path.read_bytes().startswith(prefix)
    assert len(path.read_bytes()) == len(prefix) + 3
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="preconditions_changed"):
        _complete(root, plan, approval, proposed)
    assert _inventory(root) == before
    fresh = repair.prepare_prefix_repair(root, plan, approval)
    assert fresh.sha256 != proposed.sha256
    assert _complete(root, plan, approval, fresh).phase == "ready_to_archive"
    assert repair._digest(path.read_bytes()) == fresh.expected_sha256
