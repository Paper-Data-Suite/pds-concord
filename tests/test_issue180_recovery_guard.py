from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from issue180_crash_witness import paused_writer

from concord.storage_recovery_guard import (
    RecoveryGuardBusy,
    RecoveryGuardUnavailable,
    exclusive_local_guard,
)

pytestmark = pytest.mark.skipif(
    sys.platform not in {"win32", "linux"},
    reason="Prototype supports Windows and Linux only",
)

_CHILD = """
import json
import os
import sys
import threading
from pathlib import Path
from concord.storage_recovery_guard import exclusive_local_guard

path, marker = map(Path, sys.argv[1:])
with exclusive_local_guard(path):
    temporary = marker.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "stage": "guard-held", "pid": os.getpid(), "ppid": os.getppid()
    }), encoding="utf-8")
    temporary.replace(marker)
    threading.Event().wait(120)
    os._exit(124)
"""


def _identity(path: Path) -> tuple[int, int]:
    value = path.stat()
    return value.st_dev, value.st_ino


def test_persistent_inode_and_nonblocking_nested_conflict(tmp_path):
    path = tmp_path / "guard"
    with exclusive_local_guard(path):
        original = _identity(path)
        with pytest.raises(RecoveryGuardBusy):
            with exclusive_local_guard(path):
                pytest.fail("Nested acquisition was permitted")
        assert path.stat().st_size == 0
    with exclusive_local_guard(path):
        assert _identity(path) == original
    assert path.is_file() and path.read_bytes() == b""


def test_exception_releases_guard_without_unlinking(tmp_path):
    path = tmp_path / "guard"
    with pytest.raises(RuntimeError, match="protected operation failed"):
        with exclusive_local_guard(path):
            original = _identity(path)
            raise RuntimeError("protected operation failed")
    with exclusive_local_guard(path):
        assert _identity(path) == original


def test_threads_contend_on_same_guard(tmp_path):
    path = tmp_path / "guard"

    def contend():
        with pytest.raises(RecoveryGuardBusy):
            with exclusive_local_guard(path):
                pytest.fail("Competing thread acquired guard")

    with exclusive_local_guard(path):
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(contend).result(timeout=5)
    with exclusive_local_guard(path):
        pass


def test_independent_guards_do_not_conflict(tmp_path):
    with exclusive_local_guard(tmp_path / "first"):
        with exclusive_local_guard(tmp_path / "second"):
            assert (tmp_path / "first").is_file()
            assert (tmp_path / "second").is_file()


def test_actual_writer_conflict_and_forced_death_release(tmp_path):
    path = tmp_path / "guard"
    ready = tmp_path / "boundary.json"
    log_path = tmp_path / "child.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(path), str(ready)],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while not ready.is_file():
                assert process.poll() is None, log_path.read_text(
                    encoding="utf-8", errors="replace"
                )
                assert time.monotonic() < deadline, "Guard child did not become ready"
                time.sleep(0.05)
            marker = json.loads(ready.read_text(encoding="utf-8"))
            with paused_writer(process, marker, "guard-held"):
                original = _identity(path)
                before = path.stat().st_size
                with pytest.raises(RecoveryGuardBusy):
                    with exclusive_local_guard(path):
                        pytest.fail("Live writer was not excluded")
                assert _identity(path) == original
                assert path.stat().st_size == before
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    with exclusive_local_guard(path):
        assert _identity(path) == original and path.stat().st_size == before == 0
    assert path.read_bytes() == b""


def test_missing_parent_does_not_create_directories(tmp_path):
    path = tmp_path / "missing" / "guard"
    with pytest.raises(RecoveryGuardUnavailable):
        with exclusive_local_guard(path):
            pytest.fail("Unexpected guard acquisition")
    assert not path.parent.exists()


def test_nonempty_file_never_truncated(tmp_path):
    path = tmp_path / "guard"
    path.write_bytes(b"existing private bytes")
    with pytest.raises(RecoveryGuardUnavailable):
        with exclusive_local_guard(path):
            pytest.fail("Nonempty guard was accepted")
    assert path.read_bytes() == b"existing private bytes"


def test_directory_at_guard_path_is_refused(tmp_path):
    path = tmp_path / "guard"
    path.mkdir()
    with pytest.raises(RecoveryGuardUnavailable):
        with exclusive_local_guard(path):
            pytest.fail("Directory was accepted as guard")
    assert path.is_dir()


def test_hard_link_is_refused(tmp_path):
    target = tmp_path / "target"
    target.touch()
    path = tmp_path / "guard"
    try:
        os.link(target, path)
    except (OSError, NotImplementedError):
        pytest.skip("Hard-link creation unavailable")
    with pytest.raises(RecoveryGuardUnavailable):
        with exclusive_local_guard(path):
            pytest.fail("Hard-linked guard was accepted")
    assert target.stat().st_nlink == 2


def test_symlink_is_refused(tmp_path):
    target = tmp_path / "target"
    target.touch()
    path = tmp_path / "guard"
    try:
        path.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("Symbolic-link creation unavailable")
    with pytest.raises(RecoveryGuardUnavailable):
        with exclusive_local_guard(path):
            pytest.fail("Symbolic-link guard was accepted")
    assert path.is_symlink() and target.read_bytes() == b""


def test_relative_guard_path_is_refused():
    with pytest.raises(RecoveryGuardUnavailable):
        with exclusive_local_guard(Path("unqualified-relative-guard")):
            pytest.fail("Relative guard path was accepted")
