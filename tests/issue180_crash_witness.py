"""Opt-in #180 baseline crash characterization; never run on user workspaces.

The child calls real canonical storage. Test-only wrappers stop at precise
boundaries and the parent forcibly terminates the process (no unwinding).
A PASS here means the frozen defect was reproduced, NOT that recovery works.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

from pds_core.class_metadata import (
    create_class_metadata,
    write_class_metadata_for_class,
)
from pds_core.workspace import ensure_workspace_root

import concord.storage as storage
from concord.model_conversion import record_from_dict
from concord.models import Activity, Session
from concord.storage_diagnostics import collect_storage_issues
from concord.storage_errors import (
    ConcordStorageConflictError,
    ConcordStorageError,
    ConcordStorageIntegrityError,
    ConcordStorageReadError,
)
from concord.storage_paths import (
    current_snapshot_path,
    record_revision_path,
    snapshot_path,
    write_lock_path,
)

REPO = Path(__file__).resolve().parents[1]
BASE = "db0e6f1e7ed467e58818133780e3a358c74373b7"
BASE_TREE = "a3f831c170aa63420c9c2349d939e6c13f50bf0e"
FIXTURE = REPO / "tests/fixtures/native_records/evidence_only_activity.json"
STAGES = ("lock-held", "record-durable", "snapshot-durable", "pointer-published")
TIMEOUT = 90


def records() -> tuple[Activity, Session]:
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    activity = record_from_dict("activity", fixture["records"][0]["body"])
    session = record_from_dict("session", fixture["records"][1]["body"])
    assert isinstance(activity, Activity)
    assert isinstance(session, Session)
    return activity, session


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(REPO), *args], text=True
    ).strip()


def origin_check() -> None:
    assert Path(storage.__file__).resolve() == REPO / "concord/storage.py"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(root: Path) -> dict[str, str]:
    result = {}
    for path in sorted(root.rglob("*")):
        assert not path.is_symlink(), f"Unexpected symlink: {path}"
        if path.is_file():
            result[path.relative_to(root).as_posix()] = sha(path)
    return result


def write_json(path: Path, value: object) -> None:
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8")


def seed(root: Path) -> None:
    activity, session = records()
    ensure_workspace_root(root)
    write_class_metadata_for_class(
        root,
        create_class_metadata(
            "class-1", "2026-2027",
            created_at=datetime(2026, 8, 5, tzinfo=timezone.utc),
        ),
    )
    result = storage.commit_record_batch(
        root, activity.work_reference, (activity, session),
        expected_snapshot_revision=None,
    )
    assert result.snapshot_revision == 1
    assert storage.load_current_record_graph(
        root, activity.work_reference
    ).graph.sessions == (session,)


def child(root: Path, stage: str, ready: Path) -> None:
    origin_check()
    activity, session = records()
    work = activity.work_reference
    original_history = storage._validate_canonical_write_history
    original_write = storage._write_exclusive
    original_publish = storage._publish

    def stop() -> None:
        # Marker outside canonical storage, published only after the real
        # operation has returned. The parent is the sole source of the kill.
        temp = ready.with_suffix(".tmp")
        write_json(
            temp, {"stage": stage, "pid": os.getpid(), "ppid": os.getppid()}
        )
        temp.replace(ready)
        # Safety watchdog only. An abandoned run must not leave a permanent
        # live writer; the parent must observe its own termination exit code.
        threading.Event().wait(TIMEOUT * 3)
        os._exit(124)

    def history(*args, **kwargs):
        if stage == "lock-held":
            stop()
        return original_history(*args, **kwargs)

    def exclusive(path: Path, data: bytes) -> None:
        original_write(path, data)
        if stage == "record-durable" and path == record_revision_path(
            root, work, "session", session.session_id, 2
        ):
            stop()
        if stage == "snapshot-durable" and path == snapshot_path(root, work, 2):
            stop()

    def publish(path: Path, data: bytes) -> None:
        original_publish(path, data)
        if stage == "pointer-published" and path == current_snapshot_path(
            root, work
        ):
            stop()

    with (
        patch.object(storage, "_validate_canonical_write_history", history),
        patch.object(storage, "_write_exclusive", exclusive),
        patch.object(storage, "_publish", publish),
    ):
        storage.commit_record_batch(
            root, work, (replace(session, notes="Interrupted candidate."),),
            expected_snapshot_revision=1,
        )
    raise AssertionError(f"Boundary not reached: {stage}")


def error_chain(error: BaseException) -> list[dict[str, str]]:
    result = []
    current: BaseException | None = error
    while current is not None:
        result.append({"type": type(current).__name__, "message": str(current)})
        current = current.__cause__
    return result


def retry(root: Path, expected: int) -> dict[str, object]:
    activity, session = records()
    try:
        result = storage.commit_record_batch(
            root, activity.work_reference,
            (replace(session, notes="Independent retry."),),
            expected_snapshot_revision=expected,
        )
        return {"outcome": "committed", "revision": result.snapshot_revision}
    except ConcordStorageError as error:
        return {"outcome": "refused", "errors": error_chain(error)}


def require_error(result: dict[str, object], kind: type[BaseException]) -> None:
    assert result["outcome"] == "refused", result
    errors = result["errors"]
    assert isinstance(errors, list) and errors[0]["type"] == kind.__name__, result


def verify_old_bytes(
    before: dict[str, str], after: dict[str, str], pointer: str,
    *, pointer_changed: bool,
) -> None:
    for path, digest in before.items():
        if pointer_changed and path == pointer:
            assert after[path] != digest, path
        else:
            assert after[path] == digest, path


@contextmanager
def paused_writer(process: subprocess.Popen, marker: dict, stage: str):
    """Hold a verified writer identity and forcibly stop it on scope exit.

    Windows venv python.exe can be a redirector whose PID is not the
    interpreter PID. Pin the actual interpreter handle before the active
    conflict probe; terminate that exact process and verify its exit code.
    """
    pid = marker["pid"]
    ppid = marker["ppid"]
    assert marker["stage"] == stage, marker
    assert type(pid) is int and pid > 0, marker
    assert type(ppid) is int and ppid > 0, marker
    assert process.poll() is None
    if os.name != "nt":
        assert pid == process.pid and ppid == os.getpid(), marker
        try:
            yield
        finally:
            assert process.poll() is None, "Writer exited before forced kill"
            process.kill()
            assert process.wait(timeout=TIMEOUT) == -9
        return

    # Either the subprocess is the writer or it is the venv redirector,
    # and the writer is its direct child. Do not kill an unrelated PID.
    assert (
        (pid == process.pid and ppid == os.getpid())
        or (pid != process.pid and ppid == process.pid)
    ), (marker, process.pid, os.getpid())

    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (
        wintypes.DWORD, wintypes.BOOL, wintypes.DWORD
    )
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    kernel.TerminateProcess.restype = wintypes.BOOL
    kernel.GetExitCodeProcess.argtypes = (
        wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)
    )
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle.restype = wintypes.BOOL
    # PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    handle = kernel.OpenProcess(0x00101001, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        assert kernel.WaitForSingleObject(handle, 0) == 0x102
        try:
            yield
        finally:
            assert kernel.WaitForSingleObject(handle, 0) == 0x102, (
                "Writer exited before forced kill"
            )
            if not kernel.TerminateProcess(handle, 137):
                raise ctypes.WinError(ctypes.get_last_error())
            assert kernel.WaitForSingleObject(handle, TIMEOUT * 1000) == 0
            exit_code = wintypes.DWORD()
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                raise ctypes.WinError(ctypes.get_last_error())
            assert exit_code.value == 137
    finally:
        kernel.CloseHandle(handle)
    process.wait(timeout=TIMEOUT)


def run_stage(case: Path, stage: str) -> dict[str, object]:
    case.mkdir()
    root = case / "workspace"
    seed(root)
    activity, session = records()
    work = activity.work_reference
    pointer = current_snapshot_path(root, work).relative_to(root).as_posix()
    lock = write_lock_path(root, work)
    record = record_revision_path(root, work, "session", session.session_id, 2)
    snapshot = snapshot_path(root, work, 2)
    ready = case / "boundary.json"
    before = inventory(root)
    write_json(case / "before.json", before)

    with (case / "child.log").open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve()), "--child",
             str(root), stage, str(ready)],
            cwd=REPO, stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + TIMEOUT
            while not ready.is_file():
                assert process.poll() is None, f"Child exited: {process.returncode}"
                assert time.monotonic() < deadline, f"Boundary timeout: {stage}"
                time.sleep(0.05)
            marker = json.loads(ready.read_text(encoding="utf-8"))
            with paused_writer(process, marker, stage):
                assert lock.is_file()
                # Refusal must not mutate the live paused writer's bytes.
                paused = inventory(root)
                active = retry(root, 1)
                require_error(active, ConcordStorageConflictError)
                assert inventory(root) == paused
        finally:
            # Reap the launcher on a harness failure. The writer's bounded
            # watchdog is a fallback, not a successful crash witness.
            if process.poll() is None:
                process.kill()
            process.wait(timeout=TIMEOUT)
    assert process.returncode != 0
    after = inventory(root)
    write_json(case / "after-kill.json", after)
    assert after == paused
    committed = stage == "pointer-published"
    revision = 2 if committed else 1
    verify_old_bytes(before, after, pointer, pointer_changed=committed)
    assert lock.is_file()
    assert record.is_file() == (stage != "lock-held")
    assert snapshot.is_file() == (stage in ("snapshot-durable", "pointer-published"))
    graph = storage.load_current_record_graph(root, work)
    assert graph.snapshot_revision == revision
    expected_session = replace(session, notes="Interrupted candidate.") if (
        committed
    ) else session
    assert graph.graph.sessions == (expected_session,)
    assert graph.graph.activities == (activity,)
    if snapshot.is_file():
        orphan, digest = storage.load_work_snapshot(root, work, 2)
        assert orphan.snapshot_revision == 2 and digest == sha(snapshot)
    issues = [item.code for item in collect_storage_issues(root, work)]
    assert "storage.lock.present" in issues
    if stage == "snapshot-durable":
        assert "storage.snapshot.orphan" in issues
    if stage == "record-durable":
        assert "storage.record.orphan_revision" in issues
    blocked = retry(root, revision)
    require_error(blocked, ConcordStorageConflictError)
    assert inventory(root) == after

    # NEVER remove the lock from the original crash workspace. A copy is
    # used solely for diagnosis after this known child has exited. This is
    # not a supported recovery procedure and is never applied to user data.
    diagnostic = case / "diagnostic-copy"
    shutil.copytree(root, diagnostic)
    write_lock_path(diagnostic, work).unlink()
    diagnostic_before = inventory(diagnostic)
    unlocked = retry(diagnostic, revision)
    if stage in ("record-durable", "snapshot-durable"):
        require_error(unlocked, ConcordStorageIntegrityError)
        assert inventory(diagnostic) == diagnostic_before
    else:
        assert unlocked == {"outcome": "committed", "revision": revision + 1}
        loaded = storage.load_current_record_graph(diagnostic, work)
        assert loaded.graph.sessions == (
            replace(session, notes="Independent retry."),
        )
    assert inventory(root) == after
    write_json(case / "diagnostic-after.json", inventory(diagnostic))
    result = {
        "stage": stage,
        "launcher_pid": process.pid,
        "writer_pid": marker["pid"],
        "writer_parent_pid": marker["ppid"],
        "writer_forced_exit_code": 137 if os.name == "nt" else -9,
        "exit_code": process.returncode,
        "current_revision": revision,
        "original_preserved": True,
        "active_writer_retry": active,
        "post_kill_retry": blocked,
        "diagnostic_retry_after_lock_removal": unlocked,
        "diagnostic_codes": issues,
        "new_files": sorted(after.keys() - before.keys()),
        "pointer_sha256": sha(current_snapshot_path(root, work)),
    }
    write_json(case / "result.json", result)
    return result


def malformed_future(case: Path) -> dict[str, object]:
    case.mkdir()
    root = case / "workspace"
    seed(root)
    activity, session = records()
    work = activity.work_reference
    before = inventory(root)
    future = snapshot_path(root, work, 2)
    future.write_bytes(b"not valid JSON\n")
    planted = inventory(root)
    assert planted.keys() - before.keys() == {future.relative_to(root).as_posix()}
    verify_old_bytes(
        before, planted, current_snapshot_path(root, work).relative_to(root).as_posix(),
        pointer_changed=False,
    )
    # Unlike full-history enumeration, the exact current reader only follows
    # the pointer chain. Test that distinction rather than assuming all reads fail.
    loaded = storage.load_current_record_graph(root, work)
    assert loaded.snapshot_revision == 1 and loaded.graph.sessions == (session,)
    try:
        storage.list_work_snapshots(root, work)
    except ConcordStorageReadError as error:
        enumeration = error_chain(error)
    else:
        raise AssertionError("Malformed future snapshot was not detected")
    blocked = retry(root, 1)
    require_error(blocked, ConcordStorageIntegrityError)
    assert inventory(root) == planted
    result = {
        "stage": "planted-malformed-future",
        "current_graph_read": "PASS",
        "history_enumeration_error": enumeration,
        "write_retry": blocked,
        "diagnostic_codes": [
            item.code for item in collect_storage_issues(root, work)
        ],
    }
    write_json(case / "before.json", before)
    write_json(case / "after-plant.json", planted)
    write_json(case / "result.json", result)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--child", nargs=3, metavar=("ROOT", "STAGE", "READY"))
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    if args.child:
        root, stage, ready = args.child
        child(Path(root), stage, Path(ready))
        return
    if args.output is None:
        parser.error("--output is required")
    origin_check()
    assert git("status", "--porcelain", "--untracked-files=all") == ""
    assert git("rev-parse", f"{BASE}^{{tree}}") == BASE_TREE
    assert git("diff", "--name-only", BASE, "HEAD", "--", "concord") == ""
    output = args.output.resolve()
    if output.is_relative_to(REPO) or REPO.is_relative_to(output):
        raise ValueError("Output must be outside the checkout")
    output.mkdir(parents=True, exist_ok=False)
    profile = output / "isolated-profile"
    profile.mkdir()
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                 "XDG_CONFIG_HOME"):
        os.environ[name] = str(profile)
    os.environ.pop("PDS_WORKSPACE_ROOT", None)
    # Pin source origin in every spawned interpreter, independent of cwd.
    os.environ["PYTHONPATH"] = str(REPO)
    receipt: dict[str, object] = {
        "status": "INCOMPLETE",
        "meaning": "Baseline failure characterization; not recovery qualification",
        "commit": git("rev-parse", "HEAD"),
        "tree": git("rev-parse", "HEAD^{tree}"),
        "production_baseline": BASE,
        "production_baseline_tree": BASE_TREE,
        "python": sys.version,
        "platform": platform.platform(),
        "core": version("pds-core"),
        "source_origin": str(Path(storage.__file__).resolve()),
    }
    results = []
    try:
        for stage in STAGES:
            results.append(run_stage(output / stage, stage))
            print(f"{stage}: BASELINE CHARACTERIZED", flush=True)
        results.append(malformed_future(output / "malformed-future"))
        print("malformed-future: BASELINE CHARACTERIZED", flush=True)
        assert git("status", "--porcelain", "--untracked-files=all") == ""
        receipt["status"] = "BASELINE_CHARACTERIZED"
    finally:
        receipt["results"] = results
        write_json(output / "receipt.json", receipt)
    print("#180 FAILING-BEFORE CHARACTERIZATION COMPLETE", flush=True)


if __name__ == "__main__":
    main()
