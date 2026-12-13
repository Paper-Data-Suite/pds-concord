from __future__ import annotations

import json
import subprocess
import sys
import time

import pytest
from issue180_crash_witness import paused_writer
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory
from test_storage import storage_case as storage_case

import concord.storage as storage
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogConflictError,
    ConcordStorageConflictError,
    ConcordStoragePartialSuccessError,
)
from concord.storage_paths import canonical_guard_path, state_path
from concord.storage_recovery_execution import execute_preservation
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard
from concord.storage_recovery_plan import prepare_recovery_plan
from concord.storage_recovery_restart import assess_recovery_restart

_CHILD = """
import json
import os
import sys
import threading
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
from pds_core.routing_models import ModuleWorkRef
import concord.storage_recovery_journal as journal
import concord.storage_recovery_execution as execution
import concord.storage_recovery_finalization as finalization
import concord.storage_recovery_replay as replay
from concord.storage_recovery_retained import load_retained_admission
from concord.storage_recovery_plan import prepare_recovery_plan

root, ready = map(Path, sys.argv[1:3])
stage = sys.argv[3]
work = ModuleWorkRef(module_id="concord", class_id="class-1",
                     work_id="evidence-activity")
replaying = len(sys.argv) > 4 and sys.argv[4] == "replay"
if replaying:
    retained = load_retained_admission(root, work)
    plan, approval = retained.plan, retained.approval
else:
    plan = prepare_recovery_plan(root, work)
    approval = journal.RecoveryApproval(
        plan.sha256, "synthetic-operator", True, True,
        "ntfs" if sys.platform == "win32" else "ext4",
    )
original_mkdir = Path.mkdir
original_unlink = Path.unlink
original_rmdir = Path.rmdir
original_write = journal._write_exclusive
original_rename = finalization._rename_no_clobber
first_copy = next(a.destination for a in plan.actions if a.destination is not None)
last_copy = [a.destination for a in plan.actions if a.destination is not None][-1]
first_source = next(a.source for a in plan.actions if a.kind == "preserve_file")

def pause():
    temp = ready.with_suffix(".tmp")
    temp.write_text(json.dumps({
        "stage": stage, "pid": os.getpid(), "ppid": os.getppid()
    }), encoding="utf-8")
    temp.replace(ready)
    threading.Event().wait(120)
    os._exit(124)

def mkdir(path, *args, **kwargs):
    original_mkdir(path, *args, **kwargs)
    if stage == "recovery-root" and path.name == "recovery":
        pause()
    if stage == "token-directory" and path.parent.name == "recovery":
        pause()
    if stage == "archive-parent" and path.name == "recovery-history":
        pause()
    if stage == "copy-directory" and path.name == "preserved":
        pause()

def write(path, data):
    if ((stage == "partial-admission" and path.name == "admission.json")
            or (stage == "partial-copy" and path.as_posix().endswith(first_copy))):
        with path.open("xb") as target:
            target.write(data[:10])
            target.flush()
            os.fsync(target.fileno())
        pause()
    original_write(path, data)
    names = {
        "admission": "admission.json", "start": "execution.started.json",
        "preservation": "preservation.json", "completion": "completion.json",
        "finalization": "finalization.json",
    }
    if stage in names and path.name == names[stage]:
        pause()
    if stage == "first-copy" and path.as_posix().endswith(first_copy):
        pause()
    if stage == "all-copies" and path.as_posix().endswith(last_copy):
        pause()

def unlink(path, *args, **kwargs):
    original_unlink(path, *args, **kwargs)
    if stage == "first-source" and path.as_posix().endswith("/" + first_source):
        pause()
    if stage == "first-fence" and path.name == "transaction.prepared.json":
        pause()
    if stage == "last-fence" and path.name == "write.lock":
        pause()

def rmdir(path, *args, **kwargs):
    original_rmdir(path, *args, **kwargs)
    if stage == "first-directory" and path.name == "revisions":
        pause()

def rename(source, destination):
    original_rename(source, destination)
    if stage == "archived":
        pause()

with ExitStack() as stack:
    for module in (journal, execution, finalization, replay):
        stack.enter_context(patch.object(module, "_write_exclusive", write))
    stack.enter_context(patch.object(Path, "mkdir", mkdir))
    stack.enter_context(patch.object(Path, "unlink", unlink))
    stack.enter_context(patch.object(Path, "rmdir", rmdir))
    stack.enter_context(patch.object(finalization, "_rename_no_clobber", rename))
    stack.enter_context(patch.object(replay, "_rename_no_clobber", rename))
    if replaying:
        replay.resume_recovery(root, plan, approval)
    else:
        admitted = journal.admit_recovery(root, plan, approval)
        preserved = execution.execute_preservation(root, plan, approval, admitted)
        finalization.finalize_recovery(root, plan, approval, admitted, preserved)
raise AssertionError("Requested crash boundary not reached")
"""


def _kill_at(root, work, tmp_path, stage, *, replaying=False):
    ready = tmp_path / "recovery-ready.json"
    log_path = tmp_path / "recovery-child.log"
    assert not ready.exists()
    args = [sys.executable, "-c", _CHILD, str(root), str(ready), stage]
    if replaying:
        args.append("replay")
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            args,
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 45
            while not ready.is_file():
                assert process.poll() is None, log_path.read_text(
                    encoding="utf-8", errors="replace"
                )
                assert time.monotonic() < deadline, "Recovery boundary not reached"
                time.sleep(0.05)
            marker = json.loads(ready.read_text(encoding="utf-8"))
            with paused_writer(process, marker, stage):
                with pytest.raises(RecoveryGuardBusy):
                    with exclusive_local_guard(canonical_guard_path(root, work)):
                        pytest.fail("Competing writer acquired the recovery guard")
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0


@pytest.mark.parametrize(
    "stage,phase", [
        ("recovery-root", "blocked"),
        ("token-directory", "blocked"),
        ("partial-admission", "blocked"),
        ("admission", "admitted"),
        ("start", "preserving"),
        ("copy-directory", "preserving"),
        ("partial-copy", "blocked"),
        ("first-copy", "preserving"),
        ("all-copies", "preserving"),
        ("first-source", "preserving"),
        ("preservation", "preserved"),
        ("completion", "finalizing"),
        ("first-fence", "finalizing"),
        ("last-fence", "finalizing"),
        ("finalization", "ready_to_archive"),
        ("archive-parent", "ready_to_archive"),
        ("archived", "archived"),
    ],
)
def test_actual_recovery_process_death(
    storage_case, monkeypatch, tmp_path, stage, phase
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    state = state_path(root, work)
    committed = {
        e.relative_path: (state / e.relative_path).read_bytes()
        for e in plan.entries if e.classification == "committed"
    }
    _kill_at(root, work, tmp_path, stage)
    before = _inventory(root)
    assessed = assess_recovery_restart(root, plan, approval)
    assert assessed.phase == phase, assessed
    assert assessed.plan_sha256 == plan.sha256
    assert bool(assessed.blocker) == (phase == "blocked")
    assert assess_recovery_restart(root, plan, approval) == assessed
    assert _inventory(root) == before
    assert all((state / name).read_bytes() == raw for name, raw in committed.items())
    current = storage.load_current_record_graph(root, work)
    assert current.snapshot_revision == 1
    if phase != "archived":
        assert (state / "recovery").is_dir()
        with pytest.raises(ConcordStorageConflictError, match="Pending recovery"):
            storage.commit_record_batch(
                root, work, (current.graph.sessions[0],),
                expected_snapshot_revision=1,
            )
        with pytest.raises(ConcordCatalogConflictError):
            rebuild_catalog(root, work)
        assert _inventory(root) == before
    else:
        assert not (state / "recovery").exists()
        assert all(a.status == "removed" for a in assessed.actions)
    if stage == "first-copy":
        assert assessed.actions[0].status == "copied"
    if stage == "first-source":
        assert assessed.actions[0].status == "removed"


def test_actual_initial_directory_removal_death(storage_case, monkeypatch, tmp_path):
    root, activity, session = storage_case
    work = activity.work_reference
    original = storage._write_exclusive

    def interrupt(path, data):
        original(path, data)
        if path.name == "1.json" and path.parent.name == "revisions":
            raise OSError("synthetic initial interruption")

    with monkeypatch.context() as fault:
        fault.setattr(storage, "_write_exclusive", interrupt)
        with pytest.raises(ConcordStoragePartialSuccessError):
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None
            )
    plan = prepare_recovery_plan(root, work)
    approval = _approved(plan)
    _kill_at(root, work, tmp_path, "first-directory")
    before = _inventory(root)
    result = assess_recovery_restart(root, plan, approval)
    assert result.phase == "preserving", result
    states = {a.source: a.status for a in result.actions}
    first = next(a for a in plan.actions if a.kind == "remove_empty_directory")
    assert states[first.source] == "removed"
    assert not (state_path(root, work) / "current.json").exists()
    assert _inventory(root) == before


@pytest.mark.parametrize(
    "change", ["copy", "lost_copy", "phase_gap", "committed", "extra"]
)
def test_restart_refuses_unaccounted_evidence(storage_case, monkeypatch, change):
    root, work, plan, approval, admission = _admitted(storage_case, monkeypatch)
    execute_preservation(root, plan, approval, admission)
    state = state_path(root, work)
    transaction = (state / admission.relative_path).parent
    action = next(a for a in plan.actions if a.kind == "preserve_file")
    if change == "copy":
        (state / action.destination).write_bytes(b"wrong copy")
    elif change == "lost_copy":
        (state / action.destination).unlink()
    elif change == "phase_gap":
        (transaction / "execution.started.json").unlink()
    elif change == "committed":
        (state / "current.json").write_bytes(b"changed")
    else:
        (transaction / "unknown.bin").write_bytes(b"unknown")
    before = _inventory(root)
    result = assess_recovery_restart(root, plan, approval)
    assert result.phase == "blocked"
    assert result.blocker
    assert _inventory(root) == before
