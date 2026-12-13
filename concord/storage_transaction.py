"""Versioned, privacy-minimized transaction evidence, not recovery authority."""

from __future__ import annotations

import hashlib
import os
import re
import socket
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from pds_core.identifiers import validate_identifier
from pds_core.routing_models import ModuleWorkRef, module_work_ref_to_dict

from concord.record_registry import descriptor_for_kind
from concord.storage_errors import ConcordStorageValidationError
from concord.storage_serialization import canonical_json_bytes, strict_json_loads

_TOKEN = re.compile(r"[0-9a-f]{32}")
_DIGEST = re.compile(r"[0-9a-f]{64}")
_REVISION = re.compile(r"[1-9][0-9]*\.json")


def _require(condition: bool) -> None:
    if not condition:
        raise ConcordStorageValidationError("Invalid transaction evidence.")


def _valid_digest(value: object) -> bool:
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def owner_payload(work: ModuleWorkRef, purpose: str) -> dict[str, object]:
    _require(purpose in {"canonical_commit", "catalog_rebuild"})
    return {
        "schema_version": "2",
        "record_type": "concord_storage_lock",
        "work": module_work_ref_to_dict(work),
        "purpose": purpose,
        "protocol": "local_guard_v1",
        "token": uuid4().hex,
        "host": socket.gethostname(),
        "pid": os.getpid(),
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
    }


def owner_token(data: bytes, work: ModuleWorkRef, purpose: str) -> str:
    value = strict_json_loads(data)
    _require(
        set(value) == {
            "schema_version", "record_type", "work", "purpose", "protocol",
            "token", "host", "pid", "created_at_utc",
        }
        and canonical_json_bytes(value) == data
        and value["schema_version"] == "2"
        and value["record_type"] == "concord_storage_lock"
        and value["work"] == module_work_ref_to_dict(work)
        and value["purpose"] == purpose
        and value["protocol"] == "local_guard_v1"
        and isinstance(value["token"], str)
        and _TOKEN.fullmatch(value["token"]) is not None
        and isinstance(value["host"], str)
        and bool(value["host"])
        and type(value["pid"]) is int
        and value["pid"] > 0
        and isinstance(value["created_at_utc"], str)
    )
    created = datetime.fromisoformat(value["created_at_utc"])
    _require(created.tzinfo is not None)
    return str(value["token"])


def _planned_path(path: str) -> bool:
    if path == "work.json":
        return True
    parts = path.split("/")
    if len(parts) == 2 and parts[0] == "snapshots":
        return _REVISION.fullmatch(parts[1]) is not None
    if len(parts) != 5 or parts[0] != "records" or parts[3] != "revisions":
        return False
    try:
        descriptor_for_kind(parts[1])
        validate_identifier(parts[2], "record_id")
    except ValueError:
        return False
    return not parts[2].startswith(".") and _REVISION.fullmatch(parts[4]) is not None


@dataclass(frozen=True, slots=True)
class PreparedIntent:
    base_revision: int
    base_snapshot_sha256: str | None
    base_pointer_sha256: str | None
    initial_pristine: bool
    paths: tuple[str, ...]


def prepared_bytes(
    work: ModuleWorkRef, token: str, intent: PreparedIntent
) -> bytes:
    return canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_transaction_prepared",
        "work": module_work_ref_to_dict(work),
        "token": token,
        "base_revision": intent.base_revision,
        "base_snapshot_sha256": intent.base_snapshot_sha256,
        "base_pointer_sha256": intent.base_pointer_sha256,
        "initial_pristine": intent.initial_pristine,
        "paths": list(intent.paths),
    })


def parse_prepared(data: bytes, work: ModuleWorkRef, token: str) -> PreparedIntent:
    value = strict_json_loads(data)
    _require(
        set(value) == {
            "schema_version", "record_type", "work", "token", "base_revision",
            "base_snapshot_sha256", "base_pointer_sha256", "initial_pristine",
            "paths",
        }
        and canonical_json_bytes(value) == data
        and value["schema_version"] == "1"
        and value["record_type"] == "concord_transaction_prepared"
        and value["work"] == module_work_ref_to_dict(work)
        and value["token"] == token
        and type(value["base_revision"]) is int
        and value["base_revision"] >= 0
        and type(value["initial_pristine"]) is bool
        and isinstance(value["paths"], list)
        and all(isinstance(path, str) for path in value["paths"])
    )
    base = int(value["base_revision"])
    paths = tuple(str(path) for path in value["paths"])
    _require(
        paths == tuple(sorted(set(paths)))
        and all(_planned_path(path) for path in paths)
        and tuple(path for path in paths if path.startswith("snapshots/"))
        == (f"snapshots/{base + 1}.json",)
        and any(path.startswith("records/") for path in paths)
        and (
            base == 0
            and value["base_snapshot_sha256"] is None
            and value["base_pointer_sha256"] is None
            and "work.json" in paths
            or base > 0
            and _valid_digest(value["base_snapshot_sha256"])
            and _valid_digest(value["base_pointer_sha256"])
            and "work.json" not in paths
            and not value["initial_pristine"]
        )
    )
    if base == 0:
        _require(all(
            not path.startswith("records/") or path.endswith("/1.json")
            for path in paths
        ))
    return PreparedIntent(
        base,
        None if base == 0 else str(value["base_snapshot_sha256"]),
        None if base == 0 else str(value["base_pointer_sha256"]),
        bool(value["initial_pristine"]),
        paths,
    )


def publication_bytes(
    work: ModuleWorkRef,
    token: str,
    prepared: bytes,
    revision: int,
    snapshot_digest: str,
) -> bytes:
    return canonical_json_bytes({
        "schema_version": "1",
        "record_type": "concord_transaction_publication_attempt",
        "work": module_work_ref_to_dict(work),
        "token": token,
        "prepared_sha256": hashlib.sha256(prepared).hexdigest(),
        "snapshot_revision": revision,
        "snapshot_sha256": snapshot_digest,
    })


def parse_publication(
    data: bytes, work: ModuleWorkRef, token: str, prepared: bytes
) -> str:
    intent = parse_prepared(prepared, work, token)
    value = strict_json_loads(data)
    _require(
        set(value) == {
            "schema_version", "record_type", "work", "token", "prepared_sha256",
            "snapshot_revision", "snapshot_sha256",
        }
        and canonical_json_bytes(value) == data
        and value["schema_version"] == "1"
        and value["record_type"] == "concord_transaction_publication_attempt"
        and value["work"] == module_work_ref_to_dict(work)
        and value["token"] == token
        and value["prepared_sha256"] == hashlib.sha256(prepared).hexdigest()
        and type(value["snapshot_revision"]) is int
        and value["snapshot_revision"] == intent.base_revision + 1
        and _valid_digest(value["snapshot_sha256"])
    )
    return str(value["snapshot_sha256"])


def parse_surviving_publication(
    data: bytes, work: ModuleWorkRef, token: str,
) -> tuple[int, str]:
    """Validate a surviving publication record without claiming intent linkage.

    Its prepared digest is syntax-checked only; the prepared bytes are absent.
    A caller must independently verify the complete current academic closure.
    """
    value = strict_json_loads(data)
    _require(
        set(value) == {
            "schema_version", "record_type", "work", "token", "prepared_sha256",
            "snapshot_revision", "snapshot_sha256",
        }
        and canonical_json_bytes(value) == data
        and value["schema_version"] == "1"
        and value["record_type"] == "concord_transaction_publication_attempt"
        and value["work"] == module_work_ref_to_dict(work)
        and value["token"] == token
        and _valid_digest(value["prepared_sha256"])
        and type(value["snapshot_revision"]) is int
        and value["snapshot_revision"] > 0
        and _valid_digest(value["snapshot_sha256"])
    )
    return int(value["snapshot_revision"]), str(value["snapshot_sha256"])
