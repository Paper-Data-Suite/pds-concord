"""R1-I-B1 fixed-after containment witnesses; synthetic local work only."""
from __future__ import annotations

import hashlib
import stat
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from test_storage import storage_case as storage_case

import concord.storage as storage
import concord.storage_catalog as catalog
from concord.storage_errors import ConcordCatalogError, ConcordStorageIntegrityError
from concord.storage_paths import state_path, work_root
from concord.storage_recovery_guard import _is_reparse_or_link


def _inventory(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    pending = [root]
    while pending:
        path = pending.pop()
        value = path.lstat()
        name = path.relative_to(root).as_posix()
        if _is_reparse_or_link(value):
            result[name] = "link"
        elif stat.S_ISDIR(value.st_mode):
            result[name] = "directory"
            pending.extend(path.iterdir())
        else:
            assert stat.S_ISREG(value.st_mode)
            result[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _redirect(link: Path, target: Path) -> None:
    if sys.platform == "win32":
        process = subprocess.run(
            ["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True, check=False, timeout=30,
        )
        assert process.returncode == 0, (process.stdout, process.stderr)
    else:
        link.symlink_to(target, target_is_directory=True)
    assert _is_reparse_or_link(link.lstat())
    if sys.platform == "win32":
        # This is the precise case missed by the old implementation.
        assert not link.is_symlink()


def _unlink_redirect(link: Path) -> None:
    if sys.platform == "win32":
        link.rmdir()
    else:
        link.unlink()


@pytest.mark.parametrize("location", [
    "workspace", "class", "work", "state", "records", "snapshots", "derived",
    ".locks", "nested-revisions",
])
def test_redirect_refused_before_mutation(storage_case, tmp_path, location):
    root, activity, session = storage_case
    work = activity.work_reference
    storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None,
    )
    state = state_path(root, work)
    catalog.rebuild_catalog(root, work)
    paths = {
        "workspace": root,
        "class": root / "classes" / work.class_id,
        "work": work_root(root, work),
        "state": state,
        "records": state / "records",
        "snapshots": state / "snapshots",
        "derived": state / "derived",
        ".locks": state / ".locks",
        "nested-revisions": (
            state / "records" / "session" / session.session_id / "revisions"
        ),
    }
    link = paths[location]
    external = tmp_path / "outside-sentinel"
    link.rename(external)
    (external / ".synthetic-sentinel").write_bytes(b"never change")
    _redirect(link, external)
    try:
        before = _inventory(tmp_path)
        with pytest.raises(ConcordStorageIntegrityError, match="reparse point"):
            storage.commit_record_batch(
                root, work, (replace(session, notes="must not escape"),),
                expected_snapshot_revision=1,
            )
        assert _inventory(tmp_path) == before
        with pytest.raises(ConcordCatalogError):
            catalog.rebuild_catalog(root, work)
        assert _inventory(tmp_path) == before
    finally:
        # Never recursively remove a link or its external target.
        _unlink_redirect(link)
        external.rename(link)
    assert storage.load_current_record_graph(root, work).snapshot_revision == 1


def test_link_checked_before_guard_creation(storage_case, tmp_path, monkeypatch):
    root, activity, session = storage_case
    work = activity.work_reference
    state = state_path(root, work)
    state.mkdir(parents=True)
    external = tmp_path / "outside-sentinel"
    external.mkdir()
    (external / "sentinel").write_bytes(b"unchanged")
    link = state / "records"
    _redirect(link, external)
    try:
        before = _inventory(tmp_path)

        def unexpected_guard(*args, **kwargs):
            pytest.fail("guard reached before rejecting unsafe namespace")

        monkeypatch.setattr(storage, "exclusive_local_guard", unexpected_guard)
        with pytest.raises(ConcordStorageIntegrityError, match="reparse point"):
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None,
            )
        assert not (state / ".locks").exists()
        assert _inventory(tmp_path) == before
    finally:
        _unlink_redirect(link)
