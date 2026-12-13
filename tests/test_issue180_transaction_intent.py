from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest
from issue180_crash_witness import paused_writer
from test_storage import storage_case as storage_case

import concord.storage as storage
from concord.storage_catalog import rebuild_catalog
from concord.storage_errors import (
    ConcordCatalogConflictError,
    ConcordStorageConflictError,
    ConcordStoragePartialSuccessError,
    ConcordStorageValidationError,
)
from concord.storage_paths import (
    current_snapshot_path,
    state_path,
    transaction_prepared_path,
    transaction_publication_path,
    write_lock_path,
)
from concord.storage_recovery_diagnostics import inspect_recovery_state
from concord.storage_serialization import canonical_json_bytes, strict_json_loads
from concord.storage_transaction import (
    owner_payload,
    owner_token,
    parse_prepared,
    parse_publication,
)

_CHILD = """
import json
import os
import sys
import threading
from pathlib import Path
from unittest.mock import patch
from concord.model_conversion import record_from_dict
import concord.storage as storage

root, ready, fixture = map(Path, sys.argv[1:4])
stage = sys.argv[4]
records = json.loads(fixture.read_text(encoding="utf-8"))["records"]
activity = record_from_dict("activity", records[0]["body"])
session = record_from_dict("session", records[1]["body"])
work = activity.work_reference
write = storage._write_exclusive
publish = storage._publish

def pause():
    temporary = ready.with_suffix(".tmp")
    temporary.write_text(json.dumps({
        "stage": stage, "pid": os.getpid(), "ppid": os.getppid()
    }), encoding="utf-8")
    temporary.replace(ready)
    threading.Event().wait(120)
    os._exit(124)

def at_write(path, data):
    write(path, data)
    if stage == "prepared" and path.name == "transaction.prepared.json":
        pause()
    if stage == "marker" and path.name == "work.json":
        pause()

def at_publish(path, data):
    if stage == "publication-attempt":
        pause()
    publish(path, data)
    pause()

with patch.object(storage, "_write_exclusive", at_write):
    with patch.object(storage, "_publish", at_publish):
        storage.commit_record_batch(
            root, work, (activity, session), expected_snapshot_revision=None
        )
"""


@pytest.mark.parametrize(
    "stage", ["prepared", "marker", "publication-attempt", "published"]
)
def test_actual_first_commit_transaction_evidence(storage_case, tmp_path, stage):
    root, activity, _ = storage_case
    work = activity.work_reference
    ready = tmp_path / "ready.json"
    log_path = tmp_path / "child.log"
    fixture = (
        Path(__file__).parent / "fixtures" / "native_records"
        / "evidence_only_activity.json"
    )
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [sys.executable, "-c", _CHILD, str(root), str(ready), str(fixture), stage],
            stdout=log, stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 30
            while not ready.is_file():
                assert process.poll() is None, log_path.read_text(
                    encoding="utf-8", errors="replace"
                )
                assert time.monotonic() < deadline, "Child did not reach boundary"
                time.sleep(0.05)
            marker = json.loads(ready.read_text(encoding="utf-8"))
            with paused_writer(process, marker, stage):
                assert write_lock_path(root, work).is_file()
        finally:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=30)
    assert process.returncode != 0
    owner = write_lock_path(root, work).read_bytes()
    token = owner_token(owner, work, "canonical_commit")
    prepared = transaction_prepared_path(root, work).read_bytes()
    intent = parse_prepared(prepared, work, token)
    assert intent.base_revision == 0 and intent.initial_pristine
    observed = inspect_recovery_state(root, work)
    if stage in {"prepared", "marker"}:
        assert observed.transaction_phase == "prepared"
        assert observed.initial_prepublication_evidence
        assert observed.closure_status == "ambiguous_initial"
        assert not observed.committed_paths
        # Negative witnesses use copies, retaining the actual interrupted state.
        copy = tmp_path / "foreign-material"
        shutil.copytree(root, copy)
        (state_path(copy, work) / "unknown.json").write_bytes(b"unknown")
        assert not inspect_recovery_state(copy, work).initial_prepublication_evidence
        copy = tmp_path / "wrong-token"
        shutil.copytree(root, copy)
        phase = transaction_prepared_path(copy, work)
        value = strict_json_loads(phase.read_bytes())
        value["token"] = "0" * 32 if token != "0" * 32 else "1" * 32
        phase.write_bytes(canonical_json_bytes(value))
        wrong = inspect_recovery_state(copy, work)
        assert wrong.transaction_phase == "unknown"
        assert not wrong.initial_prepublication_evidence
        copy = tmp_path / "partial-publication"
        shutil.copytree(root, copy)
        transaction_publication_path(copy, work).write_bytes(b"{")
        partial = inspect_recovery_state(copy, work)
        assert partial.transaction_phase == "unknown"
        assert not partial.initial_prepublication_evidence
    else:
        publication = transaction_publication_path(root, work).read_bytes()
        digest = parse_publication(publication, work, token, prepared)
        assert observed.transaction_phase == "publication_attempted"
        assert not observed.initial_prepublication_evidence
        if stage == "published":
            assert observed.current_snapshot_sha256 == digest
            assert observed.closure_status == "verified"
            # Simulate a lost pointer only in a separate synthetic copy.
            copy = tmp_path / "lost-pointer"
            shutil.copytree(root, copy)
            current_snapshot_path(copy, work).unlink()
            missing = inspect_recovery_state(copy, work)
            assert missing.closure_status == "ambiguous_initial"
            assert not missing.initial_prepublication_evidence
            assert current_snapshot_path(root, work).is_file()


def test_success_and_noop_leave_no_transaction_evidence(storage_case):
    root, activity, session = storage_case
    work = activity.work_reference
    storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    result = storage.commit_record_batch(
        root, work, (session,), expected_snapshot_revision=1
    )
    assert result.no_op
    for path in (
        transaction_prepared_path(root, work),
        transaction_publication_path(root, work),
        write_lock_path(root, work),
    ):
        assert not path.exists()
    assert inspect_recovery_state(root, work).transaction_phase == "none"


def test_controlled_failure_retains_phase_and_fence(storage_case, monkeypatch):
    root, activity, session = storage_case
    work = activity.work_reference

    def fail_publish(*args):
        raise OSError("synthetic publication failure")

    monkeypatch.setattr(storage, "_publish", fail_publish)
    with pytest.raises(ConcordStoragePartialSuccessError) as captured:
        storage.commit_record_batch(
            root, work, (activity, session), expected_snapshot_revision=None
        )
    assert not captured.value.pointer_published
    for path in (
        transaction_prepared_path(root, work),
        transaction_publication_path(root, work),
        write_lock_path(root, work),
    ):
        assert path.is_file()
        assert str(path) in captured.value.durable_paths
    assert not inspect_recovery_state(root, work).initial_prepublication_evidence


def test_pending_evidence_without_fence_blocks_writer_and_catalog(storage_case):
    root, activity, session = storage_case
    work = activity.work_reference
    storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    prepared = transaction_prepared_path(root, work)
    prepared.write_bytes(b"uncertain intent")
    with pytest.raises(ConcordStorageConflictError, match="transaction evidence"):
        storage.commit_record_batch(
            root, work, (replace(session, notes="Blocked"),),
            expected_snapshot_revision=1,
        )
    with pytest.raises(ConcordCatalogConflictError):
        rebuild_catalog(root, work)
    assert prepared.read_bytes() == b"uncertain intent"
    assert inspect_recovery_state(root, work).transaction_phase == "unknown"


@pytest.mark.parametrize("field,value", [
    ("schema_version", "1"),
    ("token", "bad"),
    ("protocol", "foreign"),
    ("pid", True),
    ("created_at_utc", "2026-01-01T00:00:00"),
    ("purpose", "catalog_rebuild"),
])
def test_owner_metadata_rejects_invalid_fields(storage_case, field, value):
    _, activity, _ = storage_case
    work = activity.work_reference
    owner = owner_payload(work, "canonical_commit")
    valid = canonical_json_bytes(owner)
    assert owner_token(valid, work, "canonical_commit") == owner["token"]
    owner[field] = value
    with pytest.raises(ConcordStorageValidationError):
        owner_token(canonical_json_bytes(owner), work, "canonical_commit")


def test_phase_cleanup_failure_never_leaves_prepublication_evidence(
    storage_case, monkeypatch
):
    root, activity, session = storage_case
    work = activity.work_reference
    publication = transaction_publication_path(root, work)
    original = Path.unlink

    def fail_publication_cleanup(path, *args, **kwargs):
        if path == publication:
            raise OSError("synthetic publication cleanup failure")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as fault:
        fault.setattr(Path, "unlink", fail_publication_cleanup)
        with pytest.raises(ConcordStoragePartialSuccessError) as captured:
            storage.commit_record_batch(
                root, work, (activity, session), expected_snapshot_revision=None
            )
    assert captured.value.pointer_published
    assert not transaction_prepared_path(root, work).exists()
    assert publication.exists()
    assert write_lock_path(root, work).exists()
    assert str(publication) in captured.value.durable_paths
    assert str(write_lock_path(root, work)) in captured.value.durable_paths
    observed = inspect_recovery_state(root, work)
    assert observed.closure_status == "verified"
    assert observed.transaction_phase == "publication_only"
    assert not observed.initial_prepublication_evidence


def test_advancing_intent_binds_base_and_never_implies_initial_creation(
    storage_case, monkeypatch
):
    root, activity, session = storage_case
    work = activity.work_reference
    base = storage.commit_record_batch(
        root, work, (activity, session), expected_snapshot_revision=None
    )
    original_pointer = current_snapshot_path(root, work).read_bytes()

    def fail_publish(*args):
        raise OSError("synthetic advancing publication failure")

    monkeypatch.setattr(storage, "_publish", fail_publish)
    with pytest.raises(ConcordStoragePartialSuccessError):
        storage.commit_record_batch(
            root, work, (replace(session, notes="Unpublished revision"),),
            expected_snapshot_revision=1,
        )
    token = owner_token(
        write_lock_path(root, work).read_bytes(), work, "canonical_commit"
    )
    intent = parse_prepared(
        transaction_prepared_path(root, work).read_bytes(), work, token
    )
    assert intent.base_revision == 1
    assert intent.base_snapshot_sha256 == base.snapshot_sha256
    assert intent.base_pointer_sha256 == hashlib.sha256(original_pointer).hexdigest()
    assert not intent.initial_pristine
    assert "work.json" not in intent.paths
    observed = inspect_recovery_state(root, work)
    assert observed.closure_status == "verified"
    assert observed.current_revision == 1
    assert observed.transaction_phase == "publication_attempted"
    assert not observed.initial_prepublication_evidence
    assert current_snapshot_path(root, work).read_bytes() == original_pointer
