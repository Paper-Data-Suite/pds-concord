from __future__ import annotations

import shutil
from dataclasses import replace

import pytest
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_issue180_recovery_restart import _kill_at
from test_storage import storage_case as storage_case

import concord.storage as storage
from concord.storage_catalog import rebuild_catalog
from concord.storage_paths import state_path
from concord.storage_recovery_plan import RecoveryPlanBlocked, prepare_recovery_plan
from concord.storage_recovery_retained import (
    load_retained_admission,
    read_historical_completion,
    resume_retained_recovery,
)
from concord.storage_serialization import canonical_json_bytes, strict_json_loads


def _resume(root, work, plan, approval):
    return resume_retained_recovery(
        root, work, reviewed_plan_sha256=plan.sha256, actor=approval.actor,
        exclusive_local_custody=True,
    )


@pytest.mark.parametrize("published", [False, True])
def test_load_exact_admission_and_resume(storage_case, monkeypatch, published):
    root, work, plan, approval, admission = _admitted(
        storage_case, monkeypatch, published=published
    )
    before = _inventory(root)
    retained = load_retained_admission(root, work)
    assert retained.plan == plan and retained.approval == approval
    assert retained.admission_sha256 == admission.journal_sha256
    assert retained.archived is False
    assert _inventory(root) == before
    result = _resume(root, work, plan, approval)
    archived = load_retained_admission(
        root, work, token=plan.transaction_token, archived=True
    )
    assert archived.archived is True and archived.plan == plan
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result


@pytest.mark.parametrize("change", [
    "digest", "actor", "custody", "truthy_custody",
])
def test_renewed_approval_required(storage_case, monkeypatch, change):
    root, work, plan, approval, _ = _admitted(storage_case, monkeypatch)
    kwargs = {
        "reviewed_plan_sha256": plan.sha256, "actor": approval.actor,
        "exclusive_local_custody": True,
    }
    if change == "digest":
        kwargs["reviewed_plan_sha256"] = "0" * 64
    elif change == "actor":
        kwargs["actor"] = "other"
    elif change == "custody":
        kwargs["exclusive_local_custody"] = False
    else:
        kwargs["exclusive_local_custody"] = 1
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked, match="renewed_approval"):
        resume_retained_recovery(root, work, **kwargs)
    assert _inventory(root) == before


@pytest.mark.parametrize("change", [
    "partial", "extra", "boolean_identity", "bad_path", "wrong_work",
    "wrong_digest", "wrong_approval", "unknown_schema", "duplicate_key",
])
def test_invalid_admission_refused_without_mutation(
    storage_case, monkeypatch, change
):
    root, work, plan, approval, admission = _admitted(storage_case, monkeypatch)
    path = state_path(root, work) / admission.relative_path
    raw = path.read_bytes()
    obj = strict_json_loads(raw)
    if change == "partial":
        data = raw[:10]
    elif change == "duplicate_key":
        data = b'{"schema_version":"1", "schema_version":"1"}'
    else:
        if change == "extra":
            obj["unexplained"] = True
        elif change == "boolean_identity":
            obj["plan"]["entries"][0]["identity"][0] = True
        elif change == "bad_path":
            obj["plan"]["actions"][0]["source"] = "../outside"
        elif change == "wrong_work":
            obj["plan"]["work"]["work_id"] = "other"
        elif change == "wrong_digest":
            obj["plan_sha256"] = "0" * 64
        elif change == "wrong_approval":
            obj["approval"]["approved"] = 1
        else:
            obj["schema_version"] = "2"
        data = canonical_json_bytes(obj)
    path.write_bytes(data)
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        load_retained_admission(root, work)
    with pytest.raises(RecoveryPlanBlocked):
        _resume(root, work, plan, approval)
    assert _inventory(root) == before


def test_copied_workspace_cannot_reconstruct_authority(
    storage_case, monkeypatch, tmp_path
):
    root, work, _, _, _ = _admitted(storage_case, monkeypatch)
    copy = tmp_path / "copied"
    shutil.copytree(root, copy)
    before = _inventory(copy)
    with pytest.raises(RecoveryPlanBlocked, match="binding"):
        load_retained_admission(copy, work)
    assert _inventory(copy) == before


def test_historical_receipt_after_later_commit_and_active_recovery(
    storage_case, monkeypatch
):
    root, work, plan, approval, _ = _admitted(storage_case, monkeypatch)
    result = _resume(root, work, plan, approval)
    state = state_path(root, work)
    archive = state / result.archive_relative_path
    archive_before = _inventory(archive)
    session = storage.load_current_record_graph(root, work).graph.sessions[0]
    advanced = storage.commit_record_batch(
        root, work, (replace(session, notes="later academic commit"),),
        expected_snapshot_revision=1,
    )
    assert advanced.snapshot_revision == 2
    rebuild_catalog(root, work)
    before = _inventory(root)
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    assert _inventory(root) == before

    def interrupt(*args, **kwargs):
        raise OSError("synthetic later interruption")

    from concord.storage_errors import ConcordStoragePartialSuccessError
    from concord.storage_recovery_journal import admit_recovery

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_publish", interrupt)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work, (replace(session, notes="later interrupted commit"),),
                expected_snapshot_revision=2,
            )
    next_plan = prepare_recovery_plan(root, work)
    admit_recovery(root, next_plan, _approved(next_plan))
    before = _inventory(root)
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    assert _inventory(root) == before
    assert _inventory(archive) == archive_before


@pytest.mark.parametrize("change", ["copy", "receipt", "extra", "digest"])
def test_historical_receipt_refuses_changed_archive(
    storage_case, monkeypatch, change
):
    root, work, plan, approval, _ = _admitted(storage_case, monkeypatch)
    result = _resume(root, work, plan, approval)
    transaction = state_path(root, work) / result.archive_relative_path
    transaction = transaction / plan.transaction_token
    digest = plan.sha256
    if change == "copy":
        item = next(a for a in plan.actions if a.destination is not None)
        (transaction / "preserved" / item.source).write_bytes(b"corrupt")
    elif change == "receipt":
        (transaction / "finalization.json").unlink()
    elif change == "extra":
        (transaction / "extra").write_bytes(b"unexpected")
    else:
        digest = "0" * 64
    before = _inventory(root)
    with pytest.raises(RecoveryPlanBlocked):
        read_historical_completion(
            root, work, token=plan.transaction_token, reviewed_plan_sha256=digest,
        )
    assert _inventory(root) == before


@pytest.mark.parametrize(
    "stage", ["start", "first-copy", "first-source", "first-fence", "archived"],
)
def test_actual_second_process_death_during_replay(
    storage_case, monkeypatch, tmp_path, stage
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    first = tmp_path / "first-death"
    second = tmp_path / "second-death"
    first.mkdir()
    second.mkdir()
    _kill_at(root, work, first, "admission")
    _kill_at(root, work, second, stage, replaying=True)
    if stage == "archived":
        result = read_historical_completion(
            root, work, token=plan.transaction_token,
            reviewed_plan_sha256=plan.sha256,
        )
    else:
        result = _resume(root, work, plan, approval)
    before = _inventory(root)
    assert read_historical_completion(
        root, work, token=plan.transaction_token, reviewed_plan_sha256=plan.sha256,
    ) == result
    assert _inventory(root) == before
    current = storage.load_current_record_graph(root, work)
    assert current.snapshot_revision == 1
    next_result = storage.commit_record_batch(
        root, work, (replace(current.graph.sessions[0], notes="after two deaths"),),
        expected_snapshot_revision=1,
    )
    assert next_result.snapshot_revision == 2
    rebuild_catalog(root, work)
