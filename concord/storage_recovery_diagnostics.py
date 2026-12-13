"""Read-only observations for reviewed canonical recovery (#180 R1-C).

No result authorizes mutation. A stable observation is not an exclusive
snapshot or a proof of writer inactivity.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pds_core.identifiers import validate_identifier
from pds_core.routing_models import ModuleWorkRef

from concord.record_registry import descriptor_for_kind
from concord.storage import (
    _validate_loaded_graph_standards,
    _validated_snapshot_graph,
    read_canonical_bytes,
)
from concord.storage_errors import (
    ConcordStorageError,
    ConcordStorageIntegrityError,
    ConcordStorageValidationError,
)
from concord.storage_models import ConcordRecordRevisionRef
from concord.storage_paths import work_root
from concord.storage_serialization import (
    current_from_dict,
    marker_from_dict,
    snapshot_from_dict,
    strict_json_loads,
)
from concord.storage_transaction import (
    owner_token,
    parse_prepared,
    parse_publication,
    parse_surviving_publication,
)

EntryKind = Literal[
    "directory", "file", "guard", "derived", "archive", "unknown", "unsafe",
]
Classification = Literal[
    "committed", "unpublished", "pointer_temp", "lock_unknown",
    "directory", "unpublished_directory", "guard", "derived", "unknown", "unsafe",
    "unclassified", "transaction_evidence", "recovery_archive",
]
ClosureStatus = Literal[
    "verified", "empty", "ambiguous_initial", "invalid", "blocked", "unstable",
]
_REVISION = re.compile(r"[1-9][0-9]*\.json\Z", re.ASCII)
_POINTER_TEMP = re.compile(r"\.current\.json\.[A-Za-z0-9_]+\.tmp\Z")


@dataclass(frozen=True, slots=True)
class RecoveryEntry:
    relative_path: str
    classification: Classification
    byte_size: int | None = None
    sha256: str | None = None


@dataclass(frozen=True, slots=True)
class RecoveryObservation:
    work: ModuleWorkRef
    closure_status: ClosureStatus
    stable_observation: bool
    current_revision: int | None
    current_snapshot_sha256: str | None
    entries: tuple[RecoveryEntry, ...]
    blockers: tuple[str, ...]
    transaction_phase: str = "none"
    initial_prepublication_evidence: bool = False

    @property
    def committed_paths(self) -> tuple[str, ...]:
        return tuple(
            item.relative_path
            for item in self.entries
            if item.classification == "committed"
        )


@dataclass(frozen=True, slots=True)
class _Observed:
    kind: EntryKind
    identity: tuple[int, ...]
    size: int | None = None
    digest: str | None = None


def _identity(value: os.stat_result) -> tuple[int, ...]:
    return (
        value.st_dev, value.st_ino, value.st_mode, value.st_size,
        value.st_mtime_ns, value.st_ctime_ns, value.st_nlink,
        getattr(value, "st_file_attributes", 0),
    )


def _unsafe(value: os.stat_result) -> bool:
    # Windows junctions and other reparse points must not be traversed.
    return stat.S_ISLNK(value.st_mode) or bool(
        getattr(value, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _safe_ancestors(path: Path) -> None:
    for ancestor in reversed((path, *path.parents)):
        try:
            value = ancestor.lstat()
        except FileNotFoundError:
            continue
        if _unsafe(value) or not stat.S_ISDIR(value.st_mode):
            raise ConcordStorageIntegrityError("Unsafe recovery directory.")


def _revision_name(name: str) -> bool:
    return _REVISION.fullmatch(name) is not None


def _record_identity(kind: str, identity: str) -> bool:
    try:
        descriptor_for_kind(kind)
        validate_identifier(identity, "record_id")
    except ValueError:
        return False
    return not identity.startswith(".")


def _expected(parts: tuple[str, ...]) -> EntryKind:
    """Recognize the v1 layout without interpreting uncommitted JSON."""
    if not parts:
        return "directory"
    if len(parts) == 1:
        name = parts[0]
        if name in {"records", "snapshots", ".locks"}:
            return "directory"
        if name == "derived":
            return "derived"
        if name == "recovery-history":
            return "archive"
        if name in {"work.json", "current.json"} or _POINTER_TEMP.fullmatch(name):
            return "file"
        return "unknown"
    if parts[0] == "snapshots" and len(parts) == 2:
        return "file" if _revision_name(parts[1]) else "unknown"
    if parts[0] == ".locks" and len(parts) == 2:
        if parts[1] == "canonical.guard":
            return "guard"
        return "file" if parts[1] in {
            "write.lock", "catalog.lock", "transaction.prepared.json",
            "transaction.publication.json",
        } else "unknown"
    if parts[0] == "records":
        if len(parts) == 2:
            try:
                descriptor_for_kind(parts[1])
            except ValueError:
                return "unknown"
            return "directory"
        if not _record_identity(parts[1], parts[2]):
            return "unknown"
        if len(parts) == 3:
            return "directory"
        if parts[3] != "revisions":
            return "unknown"
        if len(parts) == 4:
            return "directory"
        if len(parts) == 5 and _revision_name(parts[4]):
            return "file"
    return "unknown"


def _inventory(state: Path) -> dict[str, _Observed]:
    entries: dict[str, _Observed] = {}
    _safe_ancestors(state)

    def visit(path: Path, parts: tuple[str, ...]) -> None:
        value = path.lstat()
        identity = _identity(value)
        key = "/".join(parts) or "."
        expected = _expected(parts)
        if _unsafe(value):
            entries[key] = _Observed("unsafe", identity)
        elif expected in {"directory", "derived", "archive"} and stat.S_ISDIR(
            value.st_mode
        ):
            entries[key] = _Observed(expected, identity)
            if expected == "directory":
                for child in sorted(path.iterdir(), key=lambda item: item.name):
                    visit(child, (*parts, child.name))
        elif (
            expected == "guard"
            and stat.S_ISREG(value.st_mode)
            and value.st_size == 0
            and value.st_nlink == 1
            and value.st_ino != 0
        ):
            # Do not open/read a locked Windows byte range. This is file
            # identity metadata, not proof of guard ownership or availability.
            entries[key] = _Observed("guard", identity, 0)
        elif (
            expected == "file"
            and stat.S_ISREG(value.st_mode)
            and value.st_nlink == 1
        ):
            data = read_canonical_bytes(path)
            if _identity(path.lstat()) != identity or len(data) != value.st_size:
                raise ConcordStorageIntegrityError("Recovery inventory changed.")
            entries[key] = _Observed(
                "file", identity, len(data), hashlib.sha256(data).hexdigest()
            )
        else:
            # Unknown subtrees are opaque; never follow or read their contents.
            entries[key] = _Observed("unknown", identity)

    try:
        state.lstat()
    except FileNotFoundError:
        return entries
    visit(state, ())
    return entries


def _checked_bytes(
    state: Path, entries: dict[str, _Observed], relative: str
) -> bytes:
    entry = entries.get(relative)
    if entry is None or entry.kind != "file":
        raise ConcordStorageIntegrityError("Required committed file absent or unsafe.")
    data = read_canonical_bytes(state / relative)
    if hashlib.sha256(data).hexdigest() != entry.digest:
        raise ConcordStorageIntegrityError("Observed committed bytes changed.")
    return data


def _committed_closure(
    root: str | Path,
    work: ModuleWorkRef,
    state: Path,
    entries: dict[str, _Observed],
    standards_library: object | None,
) -> tuple[int, str, set[str]]:
    current = current_from_dict(
        strict_json_loads(_checked_bytes(state, entries, "current.json"))
    )
    marker = marker_from_dict(
        strict_json_loads(_checked_bytes(state, entries, "work.json"))
    )
    if current.work != work or marker.work != work:
        raise ConcordStorageIntegrityError("Committed work identity mismatch.")
    # Bound traversal by the observed inventory, not an untrusted huge revision.
    if current.snapshot_revision > len(entries):
        raise ConcordStorageIntegrityError("Committed snapshot chain incomplete.")

    committed = {"work.json", "current.json"}
    prior: dict[tuple[str, str], ConcordRecordRevisionRef] = {}
    previous_digest: str | None = None
    for revision in range(1, current.snapshot_revision + 1):
        relative = f"snapshots/{revision}.json"
        data = _checked_bytes(state, entries, relative)
        snapshot = snapshot_from_dict(strict_json_loads(data))
        if (
            snapshot.work != work
            or snapshot.snapshot_revision != revision
            or snapshot.previous_snapshot_sha256 != previous_digest
        ):
            raise ConcordStorageIntegrityError("Committed predecessor mismatch.")
        previous_digest = hashlib.sha256(data).hexdigest()
        committed.add(relative)
        refs = {(ref.record_kind, ref.record_id): ref for ref in snapshot.records}
        if not prior.keys() <= refs.keys():
            raise ConcordStorageIntegrityError("Committed record identity disappeared.")
        for identity, ref in refs.items():
            old = prior.get(identity)
            if old is None:
                valid = ref.record_revision == 1
            else:
                valid = ref == old or ref.record_revision == old.record_revision + 1
            if not valid:
                raise ConcordStorageIntegrityError(
                    "Committed revision gap or rollback."
                )
            kind, record_id = identity
            if not _record_identity(kind, record_id):
                raise ConcordStorageIntegrityError("Unsafe committed record identity.")
            path = f"records/{kind}/{record_id}/revisions/{ref.record_revision}.json"
            raw = _checked_bytes(state, entries, path)
            if hashlib.sha256(raw).hexdigest() != ref.sha256:
                raise ConcordStorageIntegrityError("Committed record digest mismatch.")
            committed.add(path)
        # Reuse production structural and domain validation for every
        # committed graph, including historical Standards context.
        graph = _validated_snapshot_graph(root, work, snapshot)
        _validate_loaded_graph_standards(graph, standards_library)
        prior = refs

    if previous_digest != current.snapshot_sha256:
        raise ConcordStorageIntegrityError("Committed pointer digest mismatch.")
    return current.snapshot_revision, current.snapshot_sha256, committed


def _classify(
    path: str, entry: _Observed, committed: set[str], verified: bool
) -> Classification:
    if entry.kind == "unsafe":
        return "unsafe"
    if entry.kind == "unknown":
        return "unknown"
    if entry.kind == "derived":
        return "derived"
    if entry.kind == "archive":
        return "recovery_archive"
    if entry.kind == "guard":
        return "guard"
    if entry.kind == "directory":
        if (
            verified
            and path.startswith("records/")
            and not any(item.startswith(path + "/") for item in committed)
        ):
            return "unpublished_directory"
        return "directory"
    if path in {".locks/write.lock", ".locks/catalog.lock"}:
        return "lock_unknown"
    if path in {
        ".locks/transaction.prepared.json", ".locks/transaction.publication.json"
    }:
        return "transaction_evidence"
    if path in committed and verified:
        return "committed"
    if verified and _POINTER_TEMP.fullmatch(path):
        return "pointer_temp"
    if verified and path.startswith(("records/", "snapshots/")):
        return "unpublished"
    return "unclassified"


def _transaction_observation(
    workspace_root: str | Path, state: Path, work: ModuleWorkRef,
    entries: dict[str, _Observed],
) -> tuple[str, bool]:
    fence = ".locks/write.lock"
    prepared = ".locks/transaction.prepared.json"
    publication = ".locks/transaction.publication.json"
    if not any(path in entries for path in (fence, prepared, publication)):
        return "none", False
    try:
        token = owner_token(
            _checked_bytes(state, entries, fence), work, "canonical_commit"
        )
        if prepared not in entries:
            if publication in entries:
                parse_surviving_publication(
                    _checked_bytes(state, entries, publication), work, token,
                )
                return "publication_only", False
            return "owner_only", False
        raw = _checked_bytes(state, entries, prepared)
        intent = parse_prepared(raw, work, token)
        if publication in entries:
            parse_publication(
                _checked_bytes(state, entries, publication), work, token, raw
            )
            return "publication_attempted", False
        # Evidence only, not authorization. Require pristine initial base
        # and the exact planned namespace; never infer that missing pointer
        # after any attempted publication means never committed.
        permitted = {
            ".", ".locks", ".locks/canonical.guard", fence, prepared,
            "records", "snapshots",
        }
        for planned in intent.paths:
            permitted.add(planned)
            parent = Path(planned).parent
            while parent != Path("."):
                permitted.add(parent.as_posix())
                parent = parent.parent
        if "recovery-history" in entries:
            permitted.add("recovery-history")
        initial = (
            intent.base_revision == 0
            and intent.initial_pristine
            and "current.json" not in entries
            and set(entries) <= permitted
            and all(item.kind not in {"unknown", "unsafe"} for item in entries.values())
            and ".locks/canonical.guard" in entries
            and entries[".locks/canonical.guard"].kind == "guard"
        )
        if initial and "recovery-history" in entries:
            from concord.storage_recovery_retained import verify_initial_archives

            try:
                verify_initial_archives(workspace_root, work)
            except (ConcordStorageError, ValueError, OSError):
                initial = False
        return "prepared", initial
    except (ConcordStorageError, ValueError, OSError):
        return "unknown", False


def _inventory_without_recovery(state: Path) -> dict[str, _Observed]:
    """Internal view only after independently validating the admitted journal."""
    entries = _inventory(state)
    entries.pop("recovery", None)
    return entries


def inspect_recovery_state(
    workspace_root: str | Path,
    work: ModuleWorkRef,
    *,
    standards_library: object | None = None,
) -> RecoveryObservation:
    """Read-only observation; never omit the pending recovery namespace."""
    return _inspect_recovery_state(workspace_root, work, standards_library, _inventory)


def _inspect_recovery_state(
    workspace_root: str | Path,
    work: ModuleWorkRef,
    standards_library: object | None,
    inventory: Callable[[Path], dict[str, _Observed]],
) -> RecoveryObservation:
    """Double inventory detects observed change, not all possible races."""
    blockers: set[str] = set()
    before: dict[str, _Observed] = {}
    committed: set[str] = set()
    status: ClosureStatus = "invalid"
    revision: int | None = None
    digest: str | None = None
    stable = False
    phase = "none"
    initial_evidence = False
    try:
        state = work_root(workspace_root, work) / "state"
        before = inventory(state)
        if "current.json" not in before:
            # A missing pointer never proves that prior data was uncommitted.
            evidence = set(before) - {".", "records", "snapshots", ".locks"}
            guard = before.get(".locks/canonical.guard")
            if guard is not None and guard.kind == "guard":
                evidence.discard(".locks/canonical.guard")
            if evidence:
                status = "ambiguous_initial"
                blockers.add("recovery.initial_intent_unproven")
            else:
                status = "empty"
        else:
            try:
                revision, digest, committed = _committed_closure(
                    workspace_root, work, state, before, standards_library
                )
                status = "verified"
            except ConcordStorageValidationError as error:
                if "standards_library is required" in str(error):
                    status = "blocked"
                    blockers.add("recovery.standards_context_required")
                else:
                    blockers.add("recovery.committed_validation_failed")
            except (ConcordStorageError, ValueError, OSError):
                blockers.add("recovery.committed_invalid")
        phase, initial_evidence = _transaction_observation(
            workspace_root, state, work, before,
        )
        stable = before == inventory(state)
        if not stable:
            status = "unstable"
            blockers.add("recovery.observation_changed")
    except (ConcordStorageError, ValueError, OSError):
        status = "blocked"
        blockers.add("recovery.inventory_unavailable")

    if not stable:
        phase = "unknown"
        initial_evidence = False
    if phase not in {"none", "owner_only"}:
        blockers.add("recovery.transaction_requires_review")
    if initial_evidence:
        blockers.discard("recovery.initial_intent_unproven")
        blockers.add("recovery.initial_intent_requires_exclusive_review")
    verified = status == "verified" and stable
    if not verified:
        revision = None
        digest = None
        committed.clear()
    entries = tuple(
        RecoveryEntry(
            path, _classify(path, item, committed, verified), item.size, item.digest
        )
        for path, item in sorted(before.items())
    )
    if "recovery" in before:
        blockers.add("recovery.journal_pending")
    for entry in entries:
        if entry.classification in {"unknown", "unsafe"}:
            blockers.add("recovery.unsupported_path")
        if entry.classification == "lock_unknown":
            blockers.add("recovery.lock_owner_unknown")
    return RecoveryObservation(
        work, status, stable, revision, digest, entries, tuple(sorted(blockers)),
        phase, initial_evidence,
    )
