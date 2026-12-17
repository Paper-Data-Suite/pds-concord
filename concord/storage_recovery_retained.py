"""Read retained recovery admission and archive evidence (#180 R1-F3).

A recorded approval is evidence, not authentication or current custody.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import cast

from pds_core.routing_models import ModuleWorkRef, module_work_ref_from_dict

from concord.storage_errors import ConcordStorageError
from concord.storage_paths import work_root
from concord.storage_recovery_diagnostics import (
    _POINTER_TEMP,
    _expected,
    _safe_ancestors,
)
from concord.storage_recovery_execution import _regular_bytes
from concord.storage_recovery_finalization import (
    RecoveryCompletion,
    _check_action_scope,
    _digest,
)
from concord.storage_recovery_journal import (
    Filesystem,
    RecoveryApproval,
    _check_approval,
    _journal_bytes,
)
from concord.storage_recovery_plan import (
    ActionKind,
    PlanEntry,
    PlanMode,
    PreservationAction,
    RecoveryPlan,
    RecoveryPlanBlocked,
)
from concord.storage_recovery_replay import resume_recovery
from concord.storage_recovery_restart import (
    _exists,
    _expected_journal,
    _journal_inventory,
)
from concord.storage_serialization import strict_json_loads


@dataclass(frozen=True, slots=True)
class RetainedAdmission:
    plan: RecoveryPlan
    approval: RecoveryApproval
    admission_sha256: str
    archived: bool


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise RecoveryPlanBlocked(code)


def _obj(value: object) -> dict[str, object]:
    _require(isinstance(value, dict), "recovery.retained.object")
    return cast(dict[str, object], value)


def _str(value: object) -> str:
    _require(isinstance(value, str), "recovery.retained.string")
    return cast(str, value)


def _int(value: object) -> int:
    _require(type(value) is int, "recovery.retained.integer")
    return cast(int, value)


def _size(value: object) -> int | None:
    if value is None:
        return None
    number = _int(value)
    _require(number >= 0, "recovery.retained.negative_size")
    return number


def _hash(value: object) -> str:
    digest = _str(value)
    _require(
        re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
        "recovery.retained.hash",
    )
    return digest


def _maybe_hash(value: object) -> str | None:
    return None if value is None else _hash(value)


def _array(value: object) -> list[object]:
    _require(isinstance(value, list), "recovery.retained.array")
    return cast(list[object], value)


def _path(value: object) -> str:
    name = _str(value)
    path = PurePosixPath(name)
    _require(
        not path.is_absolute() and path.as_posix() == name
        and ".." not in path.parts and "\\" not in name and ":" not in name
        and all(part.isprintable() for part in path.parts),
        "recovery.retained.path",
    )
    return name


def _entry(value: object) -> PlanEntry:
    e = _obj(value)
    name = _path(e["relative_path"])
    kind = _expected(PurePosixPath(name).parts)
    label = _str(e["classification"])
    identity = tuple(_int(n) for n in _array(e["identity"]))
    size, digest = _size(e["byte_size"]), _maybe_hash(e["sha256"])
    _require(len(identity) == 8, "recovery.retained.identity")
    labels = {
        "file": {"committed", "unpublished", "transaction_evidence",
                 "lock_unknown", "unclassified", "pointer_temp"},
        "directory": {"directory", "unpublished_directory"},
        "guard": {"guard"},
        "derived": {"derived"},
        "archive": {"recovery_archive"},
    }
    _require(label in labels.get(kind, set()), "recovery.retained.entry_kind")
    _require(
        label != "pointer_temp" or _POINTER_TEMP.fullmatch(name) is not None,
        "recovery.retained.pointer_temp_name",
    )
    _require(
        (kind == "file" and size is not None and digest is not None)
        or (kind == "guard" and size == 0 and digest is None)
        or (kind in {"directory", "derived", "archive"}
            and size is None and digest is None),
        "recovery.retained.entry_fingerprint",
    )
    return PlanEntry(name, label, identity, size, digest)


def _action(value: object) -> PreservationAction:
    a = _obj(value)
    kind = _str(a["kind"])
    _require(
        kind in {"preserve_file", "remove_empty_directory", "finalize_fence"},
        "recovery.retained.action_kind",
    )
    return PreservationAction(
        cast(ActionKind, kind), _path(a["source"]),
        None if a["destination"] is None else _path(a["destination"]),
        _size(a["byte_size"]), _maybe_hash(a["sha256"]),
    )


def _decode(
    raw: bytes, work: ModuleWorkRef, state: Path, token: str,
) -> RetainedAdmission:
    value = strict_json_loads(raw)
    p = _obj(value["plan"])
    mode = _str(p["mode"])
    _require(
        mode in {
            "initial_prepublication", "preserve_base", "preserve_published",
            "owner_only", "publication_only", "pointer_cleanup",
        },
        "recovery.retained.mode",
    )
    plan = RecoveryPlan(
        module_work_ref_from_dict(_obj(p["work"])), _hash(p["state_binding"]),
        _str(p["transaction_token"]), cast(PlanMode, mode),
        _size(p["current_revision"]), _maybe_hash(p["current_snapshot_sha256"]),
        tuple(_entry(item) for item in _array(p["entries"])),
        tuple(_action(item) for item in _array(p["actions"])),
    )
    _require(
        plan.work == work and plan.transaction_token == token
        and plan.state_binding == _digest(str(state).encode("utf-8")),
        "recovery.retained.binding",
    )
    _require(
        (mode in {"initial_prepublication", "owner_only"}
         and plan.current_revision is None and plan.current_snapshot_sha256 is None)
        or (mode != "initial_prepublication" and plan.current_revision is not None
            and plan.current_revision > 0 and plan.current_snapshot_sha256 is not None),
        "recovery.retained.revision",
    )
    _check_action_scope(plan)
    entries = {entry.relative_path: entry for entry in plan.entries}
    _require(
        tuple(entries) == tuple(sorted(entries))
        and "." in entries and ".locks/canonical.guard" in entries,
        "recovery.retained.entry_order",
    )
    files = {
        name for name, entry in entries.items()
        if entry.sha256 is not None and entry.classification != "committed"
    }
    _require(
        files == {a.source for a in plan.actions if a.destination is not None},
        "recovery.retained.file_scope",
    )
    a = _obj(value["approval"])
    filesystem = _str(a["filesystem_attested"])
    _require(
        filesystem in {"ntfs", "ext4"} and a["approved"] is True
        and a["exclusive_local_custody_attested"] is True,
        "recovery.retained.approval",
    )
    approval = RecoveryApproval(
        _hash(a["reviewed_plan_sha256"]), _str(a["actor"]), True, True,
        cast(Filesystem, filesystem),
    )
    _check_approval(plan, approval)
    # Exact round-trip checks every field, schema, digest and canonical encoding.
    _require(raw == _journal_bytes(plan, approval), "recovery.retained.admission_bytes")
    return RetainedAdmission(plan, approval, _digest(raw), False)


def _load(
    root: str | Path, work: ModuleWorkRef, token: str | None,
    *, archived: bool,
) -> tuple[RetainedAdmission, Path]:
    state = work_root(root, work) / "state"
    if archived:
        _require(token is not None, "recovery.retained.archive_token_required")
    if token is None:
        namespace = state / "recovery"
        _safe_ancestors(namespace)
        children = tuple(namespace.iterdir())
        _require(len(children) == 1, "recovery.retained.ambiguous_active")
        token = children[0].name
    _require(
        re.fullmatch(r"[0-9a-f]{32}", token) is not None,
        "recovery.retained.token",
    )
    archive = state / "recovery-history" / token
    namespace = archive if archived else state / "recovery"
    _safe_ancestors(namespace)
    _require(
        {child.name for child in namespace.iterdir()} == {token},
        "recovery.retained.namespace",
    )
    if not archived:
        _require(not _exists(archive), "recovery.retained.archive_collision")
    transaction = namespace / token
    _safe_ancestors(transaction)
    journal = transaction / "admission.json"
    raw, identity = _regular_bytes(journal)
    retained = _decode(raw, work, state, token)
    _require(
        _regular_bytes(journal) == (raw, identity),
        "recovery.retained.admission_changed",
    )
    return RetainedAdmission(
        retained.plan, retained.approval, retained.admission_sha256, archived,
    ), transaction


def load_retained_admission(
    workspace_root: str | Path, work: ModuleWorkRef,
    *, token: str | None = None, archived: bool = False,
) -> RetainedAdmission:
    """Read exact admission only; not an assessment or authority to mutate."""
    try:
        return _load(workspace_root, work, token, archived=archived)[0]
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, OSError, ValueError, TypeError, KeyError) as error:
        raise RecoveryPlanBlocked("recovery.retained.invalid_admission") from error


def resume_retained_recovery(
    workspace_root: str | Path, work: ModuleWorkRef, *,
    reviewed_plan_sha256: str, actor: str, exclusive_local_custody: bool,
    standards_library: object | None = None,
) -> RecoveryCompletion:
    """Renew exact approval; replay repeats validation under the existing guard."""
    retained = load_retained_admission(workspace_root, work)
    _require(
        reviewed_plan_sha256 == retained.plan.sha256
        and actor == retained.approval.actor and exclusive_local_custody is True,
        "recovery.retained.renewed_approval_required",
    )
    return resume_recovery(
        workspace_root, retained.plan, retained.approval,
        standards_library=standards_library,
    )


def read_historical_completion(
    workspace_root: str | Path, work: ModuleWorkRef, *,
    token: str, reviewed_plan_sha256: str,
) -> RecoveryCompletion:
    """Verify historical archived evidence, never the current canonical state.

    Later commits or other active recoveries do not authorize old actions.
    """
    try:
        retained, transaction = _load(workspace_root, work, token, archived=True)
        plan, approval = retained.plan, retained.approval
        _require(
            plan.sha256 == reviewed_plan_sha256,
            "recovery.retained.reviewed_digest_mismatch",
        )
        records, copies = _expected_journal(plan, approval)
        inventory = _journal_inventory(transaction, records, copies)
        _require(
            set(records) | set(copies) <= set(inventory)
            and inventory == _journal_inventory(transaction, records, copies)
            and _regular_bytes(transaction / "admission.json")[0] == records[
                "admission.json"
            ],
            "recovery.retained.archive_incomplete",
        )
        return RecoveryCompletion(
            plan.sha256, _digest(records["completion.json"]),
            _digest(records["finalization.json"]), f"recovery-history/{token}",
        )
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, OSError, ValueError, TypeError, KeyError) as error:
        raise RecoveryPlanBlocked("recovery.retained.invalid_archive") from error


def verify_initial_archives(
    workspace_root: str | Path, work: ModuleWorkRef,
) -> None:
    """Verify every prior archive is complete evidence of an empty recovery base.

    No inference from an empty/missing pointer, an archive directory alone,
    or a historical receipt for a published revision. This is local custody
    evidence, not externally authenticated proof of historical absence.
    """
    try:
        parent = work_root(workspace_root, work) / "state" / "recovery-history"
        _safe_ancestors(parent)
        before = tuple(sorted(child.name for child in parent.iterdir()))
        _require(bool(before), "recovery.retained.initial_archives_empty")
        for token in before:
            retained = load_retained_admission(
                workspace_root, work, token=token, archived=True,
            )
            _require(
                retained.plan.current_revision is None
                and retained.plan.current_snapshot_sha256 is None
                and retained.plan.mode in {"initial_prepublication", "owner_only"}
                and not any(
                    entry.classification == "committed"
                    for entry in retained.plan.entries
                ),
                "recovery.retained.initial_archive_published",
            )
            read_historical_completion(
                workspace_root, work, token=token,
                reviewed_plan_sha256=retained.plan.sha256,
            )
        _require(
            before == tuple(sorted(child.name for child in parent.iterdir())),
            "recovery.retained.initial_archives_changed",
        )
    except RecoveryPlanBlocked:
        raise
    except (ConcordStorageError, OSError, ValueError, TypeError, KeyError) as error:
        raise RecoveryPlanBlocked(
            "recovery.retained.initial_archives_invalid"
        ) from error
