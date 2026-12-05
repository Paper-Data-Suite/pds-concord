"""#155 E1a: explicit publication of the connected evidence-backed Scores."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace

import pypdfium2 as pdfium
import pytest
from issue140_slice2_fixtures import STANDARD_ID, WitnessWorkspace
from issue155_collection import cluster_one_artifact
from issue155_harness import require_delta, run_menu, snapshot_tree
from pds_core.academic_work_registration_storage import (
    list_academic_work_registration_revisions,
    load_current_academic_work_registration,
)
from pds_core.publication_compatibility import evaluate_publication_compatibility
from pds_core.publication_storage import (
    get_current_publication_record,
    list_publication_record_set,
    load_publication_record,
    verify_publication_manifest,
)
from pds_core.routing_models import ModuleRecordRef, ModuleWorkRef
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    PAUSE,
    entry,
    open_activity_steps,
    step,
)

from concord.academic_result_artifacts import (
    AcademicResultArtifactAuthorizationDecision,
    AcademicResultArtifactAuthorizationRequest,
    ConcordAcademicResultArtifactAuthorizationError,
    read_authorized_academic_result_artifact,
)
from concord.academic_result_manifest import AcademicResultManifest
from concord.academic_result_manifest_generation import (
    GenerateAcademicResultManifestRequest,
    load_academic_result_manifest_head,
)
from concord.academic_result_publication import publish_concord_academic_results
from concord.academic_result_reader import (
    list_academic_result_scores_for_target,
    read_academic_result_manifest,
)
from concord.academic_work_registration import register_concord_academic_work
from concord.pds_contract import (
    ACADEMIC_RESULT_MANIFEST_CONTRACT_VERSION,
    CONCORD_ACADEMIC_RESULT_RECORD_SET_ID,
    CONCORD_ACADEMIC_WORK_CONTRACT_VERSION,
    CONCORD_ACADEMIC_WORK_KIND,
    CONCORD_ACTIVITY_CONTRACT_VERSION,
    CONCORD_ACTIVITY_RECORD_KIND,
)
from concord.pds_publication import get_publication_producer_profile
from concord.storage import load_current_record_graph
from concord.workflows import ActivitySummary, WorkflowActor

PURPOSE = "Synthetic authorized assessment review"


@dataclass(frozen=True)
class ExactGate:
    """Fixture-owned authorization policy; producer and native I/O remain real."""

    expected: AcademicResultArtifactAuthorizationRequest

    def authorize(
        self, request: AcademicResultArtifactAuthorizationRequest,
    ) -> AcademicResultArtifactAuthorizationDecision:
        return AcademicResultArtifactAuthorizationDecision(
            "allowed" if request == self.expected else "denied"
        )


def qualify_bounded_artifact(
    fixture: WitnessWorkspace, manifest: AcademicResultManifest,
    artifact_id: str,
) -> None:
    root = fixture.root
    snapshot = snapshot_tree(root)
    assert len(manifest.score_evidence_links) == 2
    for link in manifest.score_evidence_links:
        request = AcademicResultArtifactAuthorizationRequest(
            work=manifest.work,
            record_set_id=manifest.record_set.record_set_id,
            record_set_revision=manifest.record_set.revision,
            source_snapshot_revision=manifest.projection.source_snapshot_revision,
            score_record_id=link.score_record_id,
            score_evidence_link_id=link.score_evidence_link_id,
            evidence_reference=link.evidence_reference,
            purpose=PURPOSE,
        )
        result = read_authorized_academic_result_artifact(
            root, manifest, link.score_evidence_link_id,
            purpose=PURPOSE, authorization_gate=ExactGate(request),
        )
        assert result.work == manifest.work
        assert result.record_set_revision == manifest.record_set.revision
        assert result.source_snapshot_revision == request.source_snapshot_revision
        assert result.score_record_id == link.score_record_id
        assert result.score_evidence_link_id == link.score_evidence_link_id
        assert result.evidence_reference == link.evidence_reference
        assert result.artifact.artifact_instance_id == artifact_id
        assert [page.page_number for page in result.artifact.pages] == [1, 2]
        assert result.representation == "returned_artifact_pdf"
        assert result.media_type == "application/pdf"
        assert result.byte_size == len(result.content)
        assert result.sha256 == hashlib.sha256(result.content).hexdigest()
        pdf = pdfium.PdfDocument(result.content)
        try:
            assert len(pdf) == 2
        finally:
            pdf.close()
        for projection in (result.artifact, *result.artifact.pages,
                           *result.authors, *result.subjects):
            for field in (
                "retained_source_relative_path", "retained_source_path",
                "retained_source_sha256", "scan_reference_id", "source_scan_id",
                "source_filename", "route_id", "route_payload",
            ):
                assert not hasattr(projection, field)
        for wrong in (
            replace(request, work=ModuleWorkRef(
                "concord", fixture.source.class_id, manifest.work.work_id,
            )),
            replace(request, work=ModuleWorkRef(
                "concord", manifest.work.class_id, "different-work",
            )),
            replace(request, record_set_revision=request.record_set_revision + 1),
            replace(
                request, source_snapshot_revision=request.source_snapshot_revision + 1,
            ),
            replace(request, purpose="Different purpose"),
        ):
            with pytest.raises(ConcordAcademicResultArtifactAuthorizationError):
                read_authorized_academic_result_artifact(
                    root, manifest, link.score_evidence_link_id,
                    purpose=PURPOSE, authorization_gate=ExactGate(wrong),
                )
    require_delta(snapshot, snapshot_tree(root), {})


def qualify_initial_publication(
    fixture: WitnessWorkspace, source: ActivitySummary, target: ActivitySummary,
) -> None:
    root = fixture.root
    work = ModuleWorkRef("concord", target.class_id, target.activity_id)
    local_work = ModuleWorkRef("concord", source.class_id, source.activity_id)
    record_set = CONCORD_ACADEMIC_RESULT_RECORD_SET_ID
    kind = "academic_result_set"
    native = load_current_record_graph(root, work, standards_library=fixture.standards)
    local = load_current_record_graph(
        root, local_work, standards_library=fixture.standards,
    )
    assert len(native.graph.score_records) == 2
    assert len(native.graph.score_evidence_links) == 2
    assert load_current_academic_work_registration(root, work) is None
    assert load_current_academic_work_registration(root, local_work) is None
    assert get_current_publication_record(root, work, kind, record_set) is None
    assert load_academic_result_manifest_head(root, work) is None
    source_before = snapshot_tree(root / "classes" / source.class_id)
    prefix = (
        *open_activity_steps(root, target),
        step("share", "6", "6. Share"),
    )
    registration_steps = (
        *prefix,
        step("setup", "1", "1. Set up sharing"),
        step("register", "2", "2. Set up this Activity for sharing"),
        step("intent", "2", "2. Summative"),
        step("lifecycle", "2", "2. Active"),
    )
    registration_anchors = (
        f"Activity: {target.title}", f"Work: {target.class_id}/{target.activity_id}",
        "Academic intent: summative", "Lifecycle: active",
    )
    before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *registration_steps,
            step("cancel", "", *registration_anchors, prompt=CONFIRM),
            step("quit", "q", "2. Set up this Activity for sharing"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *registration_steps,
            step("confirm", "REGISTER", *registration_anchors, prompt=CONFIRM),
            step("receipt", "", "Registration Result", "Disposition: created",
                 "Registration revision: 1", prompt=PAUSE),
            step("quit", "q", "2. Set up this Activity for sharing"),
        ),
    )
    registration = load_current_academic_work_registration(root, work)
    assert registration is not None
    assert registration.work == work
    assert registration.title == target.title
    assert registration.registration_revision == 1
    assert registration.academic_intent == "summative"
    assert registration.lifecycle == "active"
    assert registration.work_kind == CONCORD_ACADEMIC_WORK_KIND
    assert registration.producer_contract_version == (
        CONCORD_ACADEMIC_WORK_CONTRACT_VERSION
    )
    expected_source = ModuleRecordRef(
        module_id="concord", record_kind=CONCORD_ACTIVITY_RECORD_KIND,
        record_id=target.activity_id,
        contract_version=CONCORD_ACTIVITY_CONTRACT_VERSION,
    )
    assert registration.source_records == (expected_source,)
    assert list_academic_work_registration_revisions(root, work) == (1,)
    assert get_current_publication_record(root, work, kind, record_set) is None
    assert load_academic_result_manifest_head(root, work) is None

    anchors = (
        f"Activity: {target.title}", "Academic intent: Summative",
        "Activity status: Active", "Scores included: 2",
        "Current / historical Scores: 2 / 0",
        "Standards-backed / Activity-specific Scores: 1 / 1",
        "Non-score records included: 0",
    )
    before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("preview", "2", "2. Review what will be shared"),
            step("receipt", "", "Review What Will Be Shared", *anchors, prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    share = (*prefix, step("publish", "3", "3. Share results"))
    run_menu(
        entry,
        (
            *share,
            step("cancel", "", *anchors, ACTOR, prompt=CONFIRM),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *share,
            step("confirm", "SHARE", *anchors, ACTOR, prompt=CONFIRM),
            step("receipt", "", "Results Shared", "Shared revision: 1", prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    publication = get_current_publication_record(root, work, kind, record_set)
    assert publication is not None
    assert load_publication_record(root, publication.publication_id) == publication
    assert publication.work == work
    assert publication.source_record == expected_source
    assert publication.publication_kind == kind
    assert publication.record_set_id == record_set
    assert publication.record_set_revision == 1
    assert publication.academic_work_registration_revision == 1
    assert publication.supersedes_publication_id is None
    assert publication.manifest_contract_version == (
        ACADEMIC_RESULT_MANIFEST_CONTRACT_VERSION
    )
    assert publication.capabilities == ("criterion_scores", "standards_ratings")
    assert publication.manifest_digest_algorithm == "sha256"
    compatibility = evaluate_publication_compatibility(
        publication, get_publication_producer_profile(), registration,
    )
    assert compatibility.compatible and compatibility.codes == ()
    path = verify_publication_manifest(root, publication)
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == publication.manifest_digest
    head = load_academic_result_manifest_head(root, work)
    assert head is not None and head.content == raw and head.path == path
    assert head.relative_path == publication.manifest_path
    manifest = read_academic_result_manifest(raw)
    assert manifest == head.manifest
    assert manifest.work == work
    assert manifest.source_activity == expected_source
    assert manifest.record_set.revision == 1
    assert manifest.projection.source_snapshot_revision == native.snapshot_revision
    assert manifest.projection.generated_by.actor_id == ACTOR
    assert manifest.projection.revision_reason == "initial"
    assert manifest.activity_context.focus_standard_ids == (STANDARD_ID,)
    assert len(manifest.scores) == len(native.graph.score_records) == 2
    projected = {score.score_record_id: score for score in manifest.scores}
    assert set(projected) == {
        score.score_record_id for score in native.graph.score_records
    }
    for score in native.graph.score_records:
        item = projected[score.score_record_id]
        assert item.target_reference.target_kind == score.target_reference.target_kind
        assert item.target_reference.target_id == score.target_reference.target_id
        assert item.target_reference.owning_system == (
            score.target_reference.owning_system
        )
        assert item.criterion_id == score.criterion_id
        assert item.scoring_scale_id == score.scoring_scale_id
        assert item.standard_id == score.standard_id
        assert item.score_kind == score.score_kind
        assert type(item.value) is int and item.value == score.value
        assert item.scorer.actor_id == ACTOR
        assert item.current_state == "current"
        assert list_academic_result_scores_for_target(
            manifest, item.target_reference,
        ) == (item,)
    (standard,) = manifest.standards_result_projection
    assert standard.standard_id == STANDARD_ID
    assert (
        projected[standard.score_record_id].target_reference.target_kind
        == "core_student"
    )
    assert len(manifest.score_evidence_links) == 2
    native_links = {
        link.score_evidence_link_id: link for link in native.graph.score_evidence_links
    }
    artifact_id = cluster_one_artifact(fixture, target)
    for link in manifest.score_evidence_links:
        original = native_links[link.score_evidence_link_id]
        assert link.score_record_id == original.score_record_id
        assert link.evidence_reference.record_id == artifact_id
        assert link.evidence_locator is None
        assert len(link.subject_context) == 1
        assert link.subject_context[0].subject_id == (
            original.subject_context[0].subject_id
        )
    for forbidden in (
        b"retained_source_relative_path", b"retained_source_sha256",
        b"source_scan_id", b"route_payload", b"group_plan",
        str(root).encode(),
    ):
        assert forbidden not in raw

    before = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("history", "4", "4. View sharing history"),
            step("receipt", "", "Shared revisions: 1", "Currently shared: yes",
                 "Revision 1: current", prompt=PAUSE),
            step("quit", "q", "3. Share results"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    qualify_bounded_artifact(fixture, manifest, artifact_id)

    replay_registration = register_concord_academic_work(
        root, target.class_id, target.activity_id,
        academic_intent="summative", lifecycle="active",
    )
    assert replay_registration.disposition == "existing"
    assert replay_registration.registration == registration
    replay = publish_concord_academic_results(
        GenerateAcademicResultManifestRequest(
            class_id=target.class_id, activity_id=target.activity_id,
            expected_snapshot_revision=native.snapshot_revision,
            actor=WorkflowActor(actor_id=ACTOR), revision_reason="initial",
        ),
        workspace_root=root, standards_library=fixture.standards,
        clock=lambda: manifest.generated_at,
    )
    assert replay.disposition == "existing"
    assert replay.publication == publication
    assert replay.manifest_generation.content == raw
    assert list_publication_record_set(root, work, kind, record_set) == (publication,)
    assert list_academic_work_registration_revisions(root, work) == (1,)
    assert path.read_bytes() == raw
    assert load_current_record_graph(
        root, work, standards_library=fixture.standards,
    ) == native
    assert load_current_record_graph(
        root, local_work, standards_library=fixture.standards,
    ) == local
    assert load_current_academic_work_registration(root, local_work) is None
    assert get_current_publication_record(root, local_work, kind, record_set) is None
    assert load_academic_result_manifest_head(root, local_work) is None
    require_delta(source_before, snapshot_tree(root / "classes" / source.class_id), {})
