from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest
from pds_core.routing_models import ModuleWorkRef
from test_storage import storage_case as storage_case

import concord.storage_recovery_diagnostics as diagnostics
from concord.models import Activity, Session
from concord.storage import commit_record_batch, load_current_record_graph
from concord.storage_paths import (
    current_snapshot_path,
    record_revision_path,
    snapshot_path,
    state_path,
    write_lock_path,
)
from concord.storage_recovery_diagnostics import inspect_recovery_state


def _inventory(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): (
            "directory" if path.is_dir()
            else hashlib.sha256(path.read_bytes()).hexdigest()
        )
        for path in root.rglob("*")
    }


def _seed(case: tuple[Path, Activity, Session]) -> None:
    root, activity, session = case
    commit_record_batch(
        root, activity.work_reference, (activity, session),
        expected_snapshot_revision=None,
    )


def _inspect(case: tuple[Path, Activity, Session]):
    root, activity, _ = case
    before = _inventory(root)
    observation = inspect_recovery_state(root, activity.work_reference)
    assert _inventory(root) == before
    return observation


def _labels(observation):
    return {entry.relative_path: entry.classification for entry in observation.entries}


def test_absent_state_is_read_only(storage_case):
    observed = _inspect(storage_case)
    assert observed.closure_status == "empty"
    assert observed.stable_observation
    assert not observed.entries


def test_complete_history_retains_superseded_revision(storage_case):
    root, activity, session = storage_case
    _seed(storage_case)
    work = activity.work_reference
    commit_record_batch(
        root, work, (replace(session, notes="Second observation"),),
        expected_snapshot_revision=1,
    )
    observed = _inspect(storage_case)
    assert observed.closure_status == "verified"
    assert observed.current_revision == 2
    assert set(observed.committed_paths) == {
        "current.json", "work.json", "snapshots/1.json", "snapshots/2.json",
        "records/activity/evidence-activity/revisions/1.json",
        "records/session/evidence-session-1/revisions/1.json",
        "records/session/evidence-session-1/revisions/2.json",
    }
    assert not observed.blockers


def test_malformed_future_is_unpublished_not_committed(storage_case):
    root, activity, session = storage_case
    _seed(storage_case)
    work = activity.work_reference
    future = snapshot_path(root, work, 2)
    future.write_bytes(b"private synthetic malformed payload")
    orphan = record_revision_path(root, work, "session", session.session_id, 2)
    orphan.write_bytes(b"partial record")
    temp = state_path(root, work) / ".current.json.test123.tmp"
    temp.write_bytes(b"partial pointer")
    write_lock_path(root, work).write_bytes(b"legacy or malformed lock")
    observed = _inspect(storage_case)
    labels = _labels(observed)
    assert observed.closure_status == "verified"
    assert observed.current_revision == 1
    assert labels["snapshots/2.json"] == "unpublished"
    assert labels["records/session/evidence-session-1/revisions/2.json"] == (
        "unpublished"
    )
    assert labels[temp.name] == "pointer_temp"
    assert labels[".locks/write.lock"] == "lock_unknown"
    assert "recovery.lock_owner_unknown" in observed.blockers
    assert "private synthetic malformed payload" not in repr(observed)
    assert load_current_record_graph(root, work).graph.sessions == (session,)


def test_well_formed_future_never_adopted(storage_case):
    root, activity, session = storage_case
    _seed(storage_case)
    work = activity.work_reference
    pointer = current_snapshot_path(root, work)
    old_pointer = pointer.read_bytes()
    commit_record_batch(
        root, work, (replace(session, notes="Future"),),
        expected_snapshot_revision=1,
    )
    # Planted synthetic state, not an actual kill; preserve baseline witnesses.
    pointer.write_bytes(old_pointer)
    observed = _inspect(storage_case)
    assert observed.current_revision == 1
    assert _labels(observed)["snapshots/2.json"] == "unpublished"
    assert not any(path.endswith("/2.json") for path in observed.committed_paths)


@pytest.mark.parametrize("target", ["pointer", "marker", "snapshot", "record"])
def test_committed_damage_never_classifies_orphan_as_eligible(storage_case, target):
    root, activity, session = storage_case
    _seed(storage_case)
    work = activity.work_reference
    paths = {
        "pointer": current_snapshot_path(root, work),
        "marker": state_path(root, work) / "work.json",
        "snapshot": snapshot_path(root, work, 1),
        "record": record_revision_path(root, work, "session", session.session_id, 1),
    }
    paths[target].write_bytes(b"corrupt")
    snapshot_path(root, work, 2).write_bytes(b"uncertain")
    observed = _inspect(storage_case)
    assert observed.closure_status == "invalid"
    assert not observed.committed_paths
    assert _labels(observed)["snapshots/2.json"] == "unclassified"


def test_missing_pointer_is_ambiguous_not_initial_proof(storage_case):
    root, activity, _ = storage_case
    _seed(storage_case)
    current_snapshot_path(root, activity.work_reference).unlink()
    observed = _inspect(storage_case)
    assert observed.closure_status == "ambiguous_initial"
    assert "recovery.initial_intent_unproven" in observed.blockers
    assert not observed.committed_paths


def test_unknown_subtree_is_opaque_and_blocks(storage_case):
    root, activity, _ = storage_case
    _seed(storage_case)
    unknown = state_path(root, activity.work_reference) / "unexpected"
    unknown.mkdir()
    (unknown / "private.txt").write_bytes(b"never inspect this")
    observed = _inspect(storage_case)
    assert observed.closure_status == "verified"
    assert _labels(observed)["unexpected"] == "unknown"
    assert "unexpected/private.txt" not in _labels(observed)
    assert "recovery.unsupported_path" in observed.blockers


def test_observed_change_invalidates_all_commit_classification(
    storage_case, monkeypatch
):
    root, activity, _ = storage_case
    _seed(storage_case)
    original = diagnostics._inventory
    calls = 0

    def changed(state):
        nonlocal calls
        calls += 1
        result = original(state)
        if calls == 2:
            # Inject a different observation, not a production filesystem write.
            return {key: val for key, val in result.items() if key != "current.json"}
        return result

    monkeypatch.setattr(diagnostics, "_inventory", changed)
    observed = _inspect(storage_case)
    assert observed.closure_status == "unstable"
    assert not observed.stable_observation
    assert not observed.committed_paths
    assert "recovery.observation_changed" in observed.blockers
    assert root.is_dir() and activity.work_reference.module_id == "concord"


def test_historical_damage_not_hidden_by_valid_current_graph(storage_case):
    root, activity, session = storage_case
    _seed(storage_case)
    work = activity.work_reference
    commit_record_batch(
        root, work, (replace(session, notes="Current"),),
        expected_snapshot_revision=1,
    )
    record_revision_path(root, work, "session", session.session_id, 1).write_bytes(
        b"damaged historical revision"
    )
    assert load_current_record_graph(root, work).snapshot_revision == 2
    observed = _inspect(storage_case)
    assert observed.closure_status == "invalid"
    assert not observed.committed_paths


def test_missing_standards_context_is_blocked(tmp_path):
    from issue140_slice2_fixtures import ACTIVITY_ID, SOURCE_CLASS, build_workspace

    fixture = build_workspace(tmp_path)
    work = ModuleWorkRef(module_id="concord", class_id=SOURCE_CLASS,
                         work_id=ACTIVITY_ID)
    before = _inventory(fixture.root)
    blocked = inspect_recovery_state(fixture.root, work)
    assert blocked.closure_status == "blocked"
    assert "recovery.standards_context_required" in blocked.blockers
    assert not blocked.committed_paths
    verified = inspect_recovery_state(
        fixture.root, work, standards_library=fixture.standards
    )
    assert verified.closure_status == "verified"
    assert _inventory(fixture.root) == before


def test_empty_unpublished_identity_directory_reported(storage_case):
    root, activity, _ = storage_case
    _seed(storage_case)
    state = state_path(root, activity.work_reference)
    orphan = state / "records" / "session" / "unpublished-session" / "revisions"
    orphan.mkdir(parents=True)
    observed = _inspect(storage_case)
    assert observed.closure_status == "verified"
    assert _labels(observed)[orphan.relative_to(state).as_posix()] == (
        "unpublished_directory"
    )


def test_unsafe_future_link_not_traversed(storage_case):
    root, activity, _ = storage_case
    _seed(storage_case)
    state = state_path(root, activity.work_reference)
    outside = root.parent / "outside.json"
    outside.write_bytes(b"synthetic private bytes")
    link = state / "snapshots" / "2.json"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation unavailable on this host")
    before = outside.read_bytes()
    observed = inspect_recovery_state(root, activity.work_reference)
    assert observed.closure_status == "verified"
    assert _labels(observed)["snapshots/2.json"] == "unsafe"
    assert "recovery.unsupported_path" in observed.blockers
    assert link.is_symlink() and outside.read_bytes() == before
