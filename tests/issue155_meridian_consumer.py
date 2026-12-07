"""#155 E2: real installed Meridian reader on a retained synthetic E1b copy.

Standalone opt-in probe. No pytest, source imports, or real classroom data.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
from pathlib import Path
from time import perf_counter

import meridian
import pds_core
from meridian.diagnostics import default_diagnostics_dependencies
from meridian.evidence import NativeScaledValue
from meridian.ingestion import (
    PublicationAuthorizationDecision,
    PublicationAuthorizationDeniedError,
    PublicationAuthorizationRequest,
    PublicationDiscoveryRequest,
    discover_publication_candidates,
    prepare_publication_invocation,
)
from pds_core.academic_catalog import PublicationCatalogQuery
from pds_core.publication_storage import (
    get_current_publication_record,
    list_publication_record_set,
    load_publication_withdrawal,
    verify_publication_manifest,
)
from pds_core.routing_models import ModuleWorkRef
from pds_core.standards import load_workspace_standards_library

import concord
from concord.academic_result_manifest_generation import (
    GenerateAcademicResultManifestRequest,
)
from concord.academic_result_publication import (
    republish_concord_academic_results_after_withdrawal,
)
from concord.academic_result_reader import read_academic_result_manifest
from concord.storage import load_current_record_graph
from concord.workflows import (
    ReplaceScoreRequest,
    ScoreEvidenceLinkSpec,
    WorkflowActor,
    list_activities,
    replace_score,
)

SOURCE = "issue140-synthetic-period2"
TARGET = "issue140-synthetic-period4"
STUDENT = TARGET + "-student-01"
STANDARD = "SL.PE.11-12.1"
ACTOR = "issue155-synthetic-teacher"
PURPOSE = "issue155_installed_consumer"
KIND = "academic_result_set"
SERIES = "academic_results"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def file_map(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        info = path.lstat()
        if path.is_symlink() or (
            getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("Unexpected link/reparse point in synthetic workspace.")
        result[path.relative_to(root).as_posix()] = (
            "directory" if path.is_dir() else digest(path)
        )
    return result


def checked_fixture(path: Path) -> Path:
    root = path.resolve(strict=True)
    assert root.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert root.name == "issue140_disposable_workspace"
    assert root.parent.name.startswith("test_real_create_cancel_copy_r")
    assert re.fullmatch(r"pytest-\d+", root.parent.parent.name)
    assert {item.name for item in (root / "classes").iterdir() if item.is_dir()} == {
        SOURCE, TARGET,
    }
    return root


class CurrentOnly:
    """Narrow test policy, not a deployed Meridian authorization configuration."""

    def __init__(self, work: ModuleWorkRef) -> None:
        self.work = work
        self.requests: list[PublicationAuthorizationRequest] = []

    def authorize(
        self, request: PublicationAuthorizationRequest,
    ) -> PublicationAuthorizationDecision:
        self.requests.append(request)
        allowed = (
            request.publication.work == self.work
            and request.canonical_state == "current_selectable"
            and request.operation == "project_evidence"
            and request.purpose_id == PURPOSE
            and not request.requested_student_ids
        )
        return PublicationAuthorizationDecision(
            allowed, "issue155_current_only", "1",
            () if allowed else ("synthetic.scope_denied",),
        )


def candidates(root: Path, state: str):
    return discover_publication_candidates(
        root, PublicationDiscoveryRequest(
            PublicationCatalogQuery(module_id="concord", state=state, limit=20)
        ),
    ).candidates


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    parser.add_argument("run", type=Path)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--tree", required=True)
    parser.add_argument("--wheels", nargs=3, type=Path, required=True)
    args = parser.parse_args()
    run = args.run.resolve(strict=True)
    root = run / "workspace"
    assert not root.exists()
    assert Path(os.environ["PDS_WORKSPACE_ROOT"]).resolve() == root
    assert Path.cwd().resolve() == run
    versions = {}
    for name, module, expected in (
        ("pds-concord", concord, "0.3.4"),
        ("pds-core", pds_core, "0.6.7"),
        ("pds-meridian", meridian, "0.4.3"),
    ):
        version = importlib.metadata.version(name)
        origin = Path(module.__file__).resolve(strict=True)
        assert version == expected
        assert origin.is_relative_to(Path(sys.prefix).resolve())
        versions[name] = {"version": version, "origin": str(origin)}
    receipt = {
        "commit": args.commit, "tree": args.tree,
        "python": sys.version, "machine": platform.machine(),
        "packages": versions,
        "wheels": {path.name: digest(path) for path in args.wheels},
        "fixture": "retained E1b synthetic workspace; copied before mutation",
        "authorization": "fixture-owned current-only policy",
        "stages": {},
    }
    stages = receipt["stages"]
    start = perf_counter()
    original = checked_fixture(args.fixture)
    original_bytes = file_map(original)
    shutil.copytree(original, root)
    assert file_map(root) == original_bytes
    activities = list_activities(workspace_root=root)
    assert len(activities) == 3
    target = next(item for item in activities
                  if item.title == "Synthetic Qualification Target")
    source = next(item for item in activities
                  if item.title == "Synthetic Qualification Source")
    assert target.class_id == TARGET and source.class_id == SOURCE
    work = ModuleWorkRef("concord", TARGET, target.activity_id)
    library = load_workspace_standards_library(root)
    before = load_current_record_graph(root, work, standards_library=library)
    series = list_publication_record_set(root, work, KIND, SERIES)
    assert len(series) == 2
    first, second = sorted(series, key=lambda item: item.record_set_revision)
    assert (first.record_set_revision, second.record_set_revision) == (1, 2)
    assert second.supersedes_publication_id == first.publication_id
    assert load_publication_withdrawal(root, second.publication_id) is not None
    assert get_current_publication_record(root, work, KIND, SERIES) is None
    assert len(before.graph.score_records) == 3
    old = next(item for item in before.graph.score_records
               if item.score_record_id == "issue155-synthetic-cluster-score-successor")
    assert old.value == 3 and old.target_reference.target_kind == "concord_group"
    individual = next(item for item in before.graph.score_records
                      if item.target_reference.target_kind == "core_student")
    assert individual.target_reference.target_id == STUDENT
    assert individual.standard_id == STANDARD and individual.value == 3
    immutable = {verify_publication_manifest(root, pub): pub.manifest_digest
                 for pub in series}
    source_tree = file_map(root / "classes" / SOURCE)
    stages["fixture_copy_and_validation_s"] = round(perf_counter() - start, 3)

    start = perf_counter()
    auth = CurrentOnly(work)
    deps = default_diagnostics_dependencies(authorizer=auth, workspace_root=root)
    assert deps.producer_registry is not None
    assert not candidates(root, "current")
    historical = candidates(root, "all")
    assert {item.publication_id for item in historical} == {
        first.publication_id, second.publication_id,
    }
    snapshot = file_map(root)
    for candidate in historical:
        try:
            prepare_publication_invocation(
                root, candidate, producer_registry=deps.producer_registry,
                adapter_registry=deps.adapter_registry, authorizer=auth,
                authorization_purpose_id=PURPOSE,
            )
        except PublicationAuthorizationDeniedError:
            pass
        else:
            raise AssertionError("Noncurrent publication was authorized.")
    assert {request.canonical_state for request in auth.requests} == {
        "historical", "withdrawn_head",
    }
    assert file_map(root) == snapshot
    stages["withdrawn_discovery_and_denial_s"] = round(perf_counter() - start, 3)

    start = perf_counter()
    # Deliberate service-driven correction on the disposable copy only.
    (old_link,) = tuple(link for link in before.graph.score_evidence_links
                        if link.score_record_id == old.score_record_id)
    actor = WorkflowActor(actor_id=ACTOR)
    changed = replace_score(
        ReplaceScoreRequest(
            class_id=TARGET, activity_id=work.work_id,
            score_record_id=old.score_record_id,
            replacement_score_record_id="issue155-e2-cluster-corrected",
            correction_id="issue155-e2-correction",
            reason="Synthetic corrected republication for installed consumer.",
            target_reference=old.target_reference, criterion_id=old.criterion_id,
            scoring_scale_id=old.scoring_scale_id, session_id=old.session_id,
            disposition="scored", value=2, basis=old.basis,
            privacy_policy=old.privacy_policy,
            expected_snapshot_revision=before.snapshot_revision, actor=actor,
            evidence_links=(ScoreEvidenceLinkSpec(
                score_evidence_link_id="issue155-e2-link",
                evidence_reference=old_link.evidence_reference,
                evidence_locator=old_link.evidence_locator,
                subject_context=old_link.subject_context,
                relevance_description=old_link.relevance_description,
                significance=old_link.significance,
                moderation_record_id=old_link.moderation_record_id,
            ),),
        ),
        workspace_root=root, standards_library=library,
    )
    assert changed.commit.snapshot_revision == before.snapshot_revision + 1
    assert not candidates(root, "current")
    published = republish_concord_academic_results_after_withdrawal(
        GenerateAcademicResultManifestRequest(
            class_id=TARGET, activity_id=work.work_id,
            expected_snapshot_revision=changed.commit.snapshot_revision,
            actor=actor, revision_reason="native_state_change",
        ),
        expected_withdrawn_head_publication_id=second.publication_id,
        workspace_root=root, standards_library=library,
    )
    third = published.publication
    assert third.record_set_revision == 3
    assert third.supersedes_publication_id == second.publication_id
    assert get_current_publication_record(root, work, KIND, SERIES) == third
    for path, sha in immutable.items():
        assert digest(path) == sha
    assert file_map(root / "classes" / SOURCE) == source_tree
    stages["corrected_republication_s"] = round(perf_counter() - start, 3)

    start = perf_counter()
    (current,) = candidates(root, "current")
    assert current.publication_id == third.publication_id
    snapshot = file_map(root)
    # Wrong-purpose request cannot obtain manifest bytes.
    try:
        prepare_publication_invocation(
            root, current, producer_registry=deps.producer_registry,
            adapter_registry=deps.adapter_registry, authorizer=auth,
            authorization_purpose_id="issue155_wrong_purpose",
        )
    except PublicationAuthorizationDeniedError:
        pass
    else:
        raise AssertionError("Wrong-purpose publication was authorized.")
    prepared = prepare_publication_invocation(
        root, current, producer_registry=deps.producer_registry,
        adapter_registry=deps.adapter_registry, authorizer=auth,
        authorization_purpose_id=PURPOSE,
    )
    assert prepared.producer_reader_version == "0.3.4"
    assert prepared.compatibility.compatible
    assert prepared.canonical_context.canonical_state == "current_selectable"
    assert prepared.projection_request.publication == third
    raw = verify_publication_manifest(root, third).read_bytes()
    assert prepared.projection_request.manifest_bytes == raw
    manifest = read_academic_result_manifest(raw)
    assert manifest.projection.source_snapshot_revision == (
        changed.commit.snapshot_revision
    )
    # Actual installed adapter registry, real installed distribution resolver.
    inventory = deps.adapter_registry.invoke(
        prepared.projection_request, producer_profile=prepared.producer_profile,
    )
    assert len(inventory.items) == len(manifest.scores) == 4
    projections = {item.score_record_id: item for item in manifest.scores}
    observed = {}
    for item in inventory.items:
        refs = item.provenance.native.references
        (score_id,) = tuple(ref.identifier for ref in refs
                            if ref.kind == "score_record")
        assert score_id not in observed
        score = projections[score_id]
        assert item.provenance.publication == third
        assert item.eligibility.status == "unevaluated"
        assert isinstance(item.value, NativeScaledValue)
        assert type(item.value.value) is int and item.value.value == score.value
        assert item.target.target_kind == score.target_reference.target_kind
        assert item.target.target_id == score.target_reference.target_id
        assert tuple(ref.identifier for ref in refs
                     if ref.kind == "score_current_state") == (score.current_state,)
        assert {
            ref.identifier for ref in refs if ref.kind == "score_evidence_link"
        } == {
            link.score_evidence_link_id for link in manifest.score_evidence_links
            if link.score_record_id == score_id
        }
        if score.target_reference.target_kind == "core_student":
            assert item.subject is not None and item.subject.student_id == STUDENT
            assert item.target.standard_ids == (STANDARD,)
            assert item.result_kind == "standard_backed_score"
        else:
            assert item.subject is None
            assert item.target.standard_ids == ()
            assert item.result_kind == "local_score"
        observed[score_id] = {
            "target": item.target.target_kind, "value": item.value.value,
            "state": score.current_state,
            "has_student_subject": item.subject is not None,
        }
    assert set(observed) == set(projections)
    assert sum(item["has_student_subject"] for item in observed.values()) == 1
    assert observed["issue155-e2-cluster-corrected"]["value"] == 2
    assert observed["issue155-e2-cluster-corrected"]["state"] == "current"
    assert sum(item["state"] == "current" for item in observed.values()) == 2
    assert file_map(root) == snapshot
    assert file_map(original) == original_bytes
    stages["current_discovery_projection_s"] = round(perf_counter() - start, 3)
    receipt["status"] = "PASS"
    receipt["publication_revisions"] = [1, 2, 3]
    receipt["projected_scores"] = observed
    receipt["consumer_workspace_unchanged"] = True
    receipt["original_fixture_unchanged"] = True
    receipt["scope"] = "Installed discovery/authorization/projection; no Grade policy"
    (run / "e2-receipt.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8",
    )
    print(json.dumps(receipt, indent=2))
    print("E2 INSTALLED MERIDIAN QUALIFICATION PASSED.")


if __name__ == "__main__":
    main()
