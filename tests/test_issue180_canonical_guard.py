from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from issue180_crash_witness import paused_writer
from test_storage import storage_case as storage_case

from concord.storage import commit_record_batch, load_current_record_graph
from concord.storage_errors import (
    ConcordStorageConflictError,
    ConcordStorageIntegrityError,
)
from concord.storage_paths import canonical_guard_path, write_lock_path
from concord.storage_recovery_diagnostics import inspect_recovery_state
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard

pytestmark = pytest.mark.skipif(
    sys.platform not in {"win32", "linux"},
    reason="Local canonical guard supports Windows and Linux",
)

_CHILD = """
import json
import os
import sys
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from pds_core.routing_models import ModuleWorkRef
import concord.storage as storage

root, marker = map(Path, sys.argv[1:3])
stage = sys.argv[3]
work = ModuleWorkRef(
    module_id="concord", class_id="class-1", work_id="evidence-activity"
)
session = storage.load_current_record_graph(root, work).graph.sessions[0]
publish = storage._publish

def pause():
    temp = marker.with_suffix(".tmp")
    temp.write_text(json.dumps({
        "stage": stage, "pid": os.getpid(), "ppid": os.getppid()
    }), encoding="utf-8")
    temp.replace(marker)
    threading.Event().wait(120)
    os._exit(124)

def at_pointer(path, data):
    if stage == "before-pointer":
        pause()
    publish(path, data)
    pause()

with patch.object(storage, "_publish", at_pointer):
    storage.commit_record_batch(
        root, work, (replace(session, notes="Interrupted writer"),),
        expected_snapshot_revision=1,
    )
"""


def _bytes(root: Path) -> dict[str, str]:
    result = {}
    for path in root.rglob("*"):
        if path.is_file():
            # The persistent guard has a locked byte range on Windows.
            if path.name == "canonical.guard":
                result[path.relative_to(root).as_posix()] = (
                    f"guard-size:{path.stat().st_size}"
                )
            else:
                result[path.relative_to(root).as_posix()] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
    return result


def _seed(case):
    root, activity, session = case
    work = activity.work_reference
    commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    return root, work, session


def test_first_commit_installs_guard_and_noop_preserves_bytes(storage_case):
    root, work, session = _seed(storage_case)
    guard = canonical_guard_path(root, work)
    original = guard.stat()
    before = _bytes(root)
    result = commit_record_batch(
        root, work, (session,), expected_snapshot_revision=1
    )
    assert result.no_op and result.snapshot_revision == 1
    assert guard.stat().st_ino == original.st_ino
    assert _bytes(root) == before
    assert not write_lock_path(root, work).exists()
    observation = inspect_recovery_state(root, work)
    assert observation.closure_status == "verified"
    assert not observation.blockers
    assert any(
        entry.classification == "guard" for entry in observation.entries
    )


def test_guard_conflict_precedes_fence_creation(storage_case):
    root, work, session = _seed(storage_case)
    before = _bytes(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        with pytest.raises(RecoveryGuardBusy):
            commit_record_batch(
                root, work, (replace(session, notes="Blocked"),),
                expected_snapshot_revision=1,
            )
        assert not write_lock_path(root, work).exists()
        assert _bytes(root) == before
        observed = inspect_recovery_state(root, work)
        assert observed.closure_status == "verified"
        assert any(item.classification == "guard" for item in observed.entries)
        # Observation does not imply a free guard.
    result = commit_record_batch(
        root, work, (replace(session, notes="Allowed"),),
        expected_snapshot_revision=1,
    )
    assert result.snapshot_revision == 2


def test_existing_legacy_fence_is_not_cleared(storage_case):
    root, work, session = _seed(storage_case)
    fence = write_lock_path(root, work)
    fence.write_bytes(b"unestablished legacy lock")
    before = _bytes(root)
    with pytest.raises(ConcordStorageConflictError):
        commit_record_batch(
            root, work, (replace(session, notes="Blocked"),),
            expected_snapshot_revision=1,
        )
    assert _bytes(root) == before
    assert fence.read_bytes() == b"unestablished legacy lock"


@pytest.mark.parametrize("stage", ["before-pointer", "after-pointer"])
def test_actual_canonical_writer_competition_and_crash(storage_case, tmp_path, stage):
    root, work, session = _seed(storage_case)
    guard = canonical_guard_path(root, work)
    identity = (guard.stat().st_dev, guard.stat().st_ino)
    ready = tmp_path / "boundary.json"
    log_path = tmp_path / "child.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(root), str(ready), stage],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while not ready.is_file():
                assert process.poll() is None, log_path.read_text(
                    encoding="utf-8", errors="replace"
                )
                assert time.monotonic() < deadline
                time.sleep(0.05)
            marker = json.loads(ready.read_text(encoding="utf-8"))
            with paused_writer(process, marker, stage):
                before = _bytes(root)
                assert write_lock_path(root, work).is_file()
                with pytest.raises(RecoveryGuardBusy):
                    commit_record_batch(
                        root, work, (replace(session, notes="Competing"),),
                        expected_snapshot_revision=1,
                    )
                assert _bytes(root) == before
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    revision = 1 if stage == "before-pointer" else 2
    loaded = load_current_record_graph(root, work)
    assert loaded.snapshot_revision == revision
    expected = session if revision == 1 else replace(
        session, notes="Interrupted writer"
    )
    assert loaded.graph.sessions == (expected,)
    assert _bytes(root) == before
    with exclusive_local_guard(guard):
        assert (guard.stat().st_dev, guard.stat().st_ino) == identity
    # The kernel released the guard, not the durable interruption fence.
    with pytest.raises(ConcordStorageConflictError) as captured:
        commit_record_batch(
            root, work, (replace(session, notes="Retry"),),
            expected_snapshot_revision=revision,
        )
    assert not isinstance(captured.value, RecoveryGuardBusy)
    assert _bytes(root) == before
    observed = inspect_recovery_state(root, work)
    assert observed.closure_status == "verified"
    assert observed.current_revision == revision
    unpublished = [
        item for item in observed.entries if item.classification == "unpublished"
    ]
    assert len(unpublished) == (2 if revision == 1 else 0)

    # Only the synthetic known-dead child is involved; never repair user data.
    # Keep the original witness intact: use a separate copy for this baseline
    # contrast between lock-only and orphan-history refusals.
    import shutil

    copy = tmp_path / "diagnostic-copy"
    shutil.copytree(root, copy)
    write_lock_path(copy, work).unlink()
    if revision == 1:
        with pytest.raises(ConcordStorageIntegrityError):
            commit_record_batch(
                copy, work, (replace(session, notes="Retry"),),
                expected_snapshot_revision=revision,
            )
    else:
        result = commit_record_batch(
            copy, work, (replace(session, notes="Retry"),),
            expected_snapshot_revision=revision,
        )
        assert result.snapshot_revision == 3
    assert _bytes(root) == before
