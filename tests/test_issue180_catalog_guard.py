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
from test_issue180_canonical_guard import _CHILD as WRITER_CHILD
from test_storage import storage_case as storage_case

from concord.storage import commit_record_batch, load_current_record_graph
from concord.storage_catalog import query_catalog_records, rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogBuildError,
    ConcordCatalogConflictError,
    ConcordCatalogSourceError,
)
from concord.storage_paths import (
    canonical_guard_path,
    catalog_lock_path,
    catalog_path,
    current_snapshot_path,
    write_lock_path,
)
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard

pytestmark = pytest.mark.skipif(
    sys.platform not in {"win32", "linux"},
    reason="Local canonical guard supports Windows and Linux",
)

_CATALOG_CHILD = """
import json
import os
import sys
import threading
from pathlib import Path
from unittest.mock import patch
from pds_core.routing_models import ModuleWorkRef
import concord.storage_catalog as catalog

root, marker = map(Path, sys.argv[1:3])
work = ModuleWorkRef(
    module_id="concord", class_id="class-1", work_id="evidence-activity"
)
original = catalog.canonical_source_inventory

def pause(*args, **kwargs):
    temporary = marker.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "stage": "catalog-held", "pid": os.getpid(), "ppid": os.getppid()
    }), encoding="utf-8")
    temporary.replace(marker)
    threading.Event().wait(120)
    os._exit(124)

with patch.object(catalog, "canonical_source_inventory", pause):
    catalog.rebuild_catalog(root, work)
"""


def _seed(case):
    root, activity, session = case
    work = activity.work_reference
    commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    return root, work, session


def _inventory(root: Path) -> dict[str, str]:
    entries = {}
    for path in root.rglob("*"):
        relative = path.relative_to(root).as_posix()
        if path.is_dir():
            entries[relative] = "dir"
        elif path.name == "canonical.guard":
            info = path.stat()
            entries[relative] = f"guard:{info.st_dev}:{info.st_ino}:{info.st_size}"
        else:
            entries[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return entries


def test_catalog_rebuild_refuses_held_guard_without_mutation(storage_case):
    root, work, _ = _seed(storage_case)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        before = _inventory(root)
        with pytest.raises(ConcordCatalogConflictError):
            rebuild_catalog(root, work)
        assert _inventory(root) == before
        assert not catalog_lock_path(root, work).exists()
    rebuild_catalog(root, work)
    assert len(query_catalog_records(root, work)) == 2


def test_catalog_refuses_unknown_write_fence(storage_case):
    root, work, _ = _seed(storage_case)
    rebuild_catalog(root, work)
    fence = write_lock_path(root, work)
    fence.write_bytes(b"legacy or interrupted")
    before = _inventory(root)
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    assert _inventory(root) == before


def test_catalog_never_indexes_valid_but_unpublished_snapshot(storage_case):
    root, work, session = _seed(storage_case)
    existing = rebuild_catalog(root, work).read_bytes()
    pointer = current_snapshot_path(root, work)
    old = pointer.read_bytes()
    commit_record_batch(
        root, work, (replace(session, notes="Future"),),
        expected_snapshot_revision=1,
    )
    # Planted test state, not an actual interrupted transaction.
    pointer.write_bytes(old)
    with pytest.raises(ConcordCatalogBuildError):
        rebuild_catalog(root, work)
    assert catalog_path(root, work).read_bytes() == existing
    assert not catalog_lock_path(root, work).exists()
    assert load_current_record_graph(root, work).snapshot_revision == 1


def test_stale_catalog_fence_does_not_block_canonical_commit(storage_case):
    root, work, session = _seed(storage_case)
    rebuild_catalog(root, work)
    fence = catalog_lock_path(root, work)
    fence.write_bytes(b"unknown legacy catalog lock")
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    result = commit_record_batch(
        root, work, (replace(session, notes="New revision"),),
        expected_snapshot_revision=1,
    )
    assert result.snapshot_revision == 2
    assert fence.read_bytes() == b"unknown legacy catalog lock"
    with pytest.raises(ConcordCatalogSourceError):
        query_catalog_records(root, work)


@pytest.mark.parametrize("holder", ["writer", "catalog"])
def test_actual_cross_process_catalog_writer_exclusion(storage_case, tmp_path, holder):
    root, work, session = _seed(storage_case)
    ready = tmp_path / "boundary.json"
    log_path = tmp_path / "child.log"
    guard = canonical_guard_path(root, work)
    identity = guard.stat().st_dev, guard.stat().st_ino
    if holder == "writer":
        code, stage = WRITER_CHILD, "before-pointer"
        fence = write_lock_path(root, work)
    else:
        code, stage = _CATALOG_CHILD, "catalog-held"
        fence = catalog_lock_path(root, work)
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", code, str(root), str(ready), stage],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while not ready.is_file():
                assert process.poll() is None, log_path.read_text(
                    encoding="utf-8", errors="replace"
                )
                assert time.monotonic() < deadline, "Child boundary not reached"
                time.sleep(0.05)
            marker = json.loads(ready.read_text(encoding="utf-8"))
            with paused_writer(process, marker, stage):
                assert fence.is_file()
                before = _inventory(root)
                with pytest.raises(ConcordCatalogConflictError):
                    rebuild_catalog(root, work)
                with pytest.raises(RecoveryGuardBusy):
                    commit_record_batch(
                        root, work, (replace(session, notes="Competing"),),
                        expected_snapshot_revision=1,
                    )
                assert _inventory(root) == before
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    assert _inventory(root) == before
    assert load_current_record_graph(root, work).snapshot_revision == 1
    with exclusive_local_guard(guard):
        assert (guard.stat().st_dev, guard.stat().st_ino) == identity
    # Kernel release is not authorization to erase either durable fence.
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    assert _inventory(root) == before
