"""Real Standards-backed Review and Moderation reader regression."""

from __future__ import annotations

from pathlib import Path

import pytest
from issue140_slice2_fixtures import ACTIVITY_ID, ACTOR, SOURCE_CLASS, build_workspace
from issue155_harness import require_delta, snapshot_tree
from pds_core.standards import (
    load_workspace_standards_library,
    write_workspace_standards_library,
)

from concord.models import EvidenceReference, PrivacyPolicy
from concord.storage_errors import ConcordStorageGraphIntegrityError
from concord.workflows import (
    AddArtifactReviewRequest,
    AddModerationRecordRequest,
    ArtifactPagePlan,
    PrepareArtifactPagesRequest,
    add_artifact_review,
    add_moderation_record,
    assess_moderation_requirement,
    current_artifact_review,
    list_applicable_moderation_records,
    list_artifact_reviews,
    list_moderation_records,
    prepare_artifact_pages,
    show_artifact_review,
    show_moderation_record,
)


@pytest.mark.parametrize("orientation", ["mixed", "standards_based", "evidence_only"])
def test_review_moderation_readers_use_canonical_standards(
    tmp_path: Path, orientation: str,
) -> None:
    fixture = build_workspace(tmp_path, orientation=orientation)
    root = fixture.root
    library = fixture.standards
    privacy = PrivacyPolicy(classification="teacher_restricted")
    artifact_id = "synthetic-reader-artifact"
    evidence = EvidenceReference(
        evidence_kind="artifact_instance", owning_system="concord",
        record_id=artifact_id,
    )
    prepared = prepare_artifact_pages(
        PrepareArtifactPagesRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            artifact_instance_id=artifact_id,
            template_version_id="synthetic-template",
            artifact_category="observation",
            expected_snapshot_revision=1, actor=ACTOR,
            pages=(ArtifactPagePlan(
                page_number=1, artifact_page_id="synthetic-reader-page",
                return_expected=False, route_required=False,
            ),),
            expected_return_status="return_not_expected", privacy_policy=privacy,
        ),
        workspace_root=root, standards_library=library,
    )
    reviewed = add_artifact_review(
        AddArtifactReviewRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            artifact_instance_id=artifact_id, artifact_review_id="synthetic-review",
            readability_judgment="readable", page_completeness_judgment="complete",
            filing_judgment="correct", author_judgment="confirmed",
            subject_judgment="confirmed", privacy_judgment="teacher_restricted",
            relevance_judgment="relevant", moderation_requirement="not_required",
            scoring_readiness="ready", review_outcome="ready",
            privacy_policy=privacy, actor=ACTOR,
            expected_snapshot_revision=prepared.commit.snapshot_revision,
        ),
        workspace_root=root, standards_library=library,
    )
    moderated = add_moderation_record(
        AddModerationRecordRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            moderation_record_id="synthetic-moderation",
            target_evidence_reference=evidence, target_subject_references=(),
            status="accepted", permitted_use="corroborate_only",
            rationale="Synthetic reader regression.", privacy_policy=privacy,
            actor=ACTOR, expected_snapshot_revision=reviewed.commit.snapshot_revision,
        ),
        workspace_root=root, standards_library=library,
    )
    args = (SOURCE_CLASS, ACTIVITY_ID)

    def readers():
        return (
            lambda: current_artifact_review(*args, artifact_id, workspace_root=root),
            lambda: list_artifact_reviews(*args, workspace_root=root),
            lambda: show_artifact_review(
                *args, "synthetic-review", workspace_root=root
            ),
            lambda: list_moderation_records(*args, workspace_root=root),
            lambda: show_moderation_record(
                *args, "synthetic-moderation", workspace_root=root
            ),
            lambda: list_applicable_moderation_records(
                *args, evidence, workspace_root=root
            ),
            lambda: assess_moderation_requirement(
                *args, evidence, workspace_root=root
            ),
        )

    before = snapshot_tree(root)
    if orientation != "evidence_only":
        # Both admitted Core releases return an empty library when absent.
        empty = load_workspace_standards_library(root)
        assert not empty.standards and not empty.profiles
        for read in readers():
            with pytest.raises(ConcordStorageGraphIntegrityError) as caught:
                read()
            assert [
                (issue.code, issue.record_kind, issue.record_id, issue.field_path)
                for issue in caught.value.issues
            ] == [
                ("standards.profile.missing", "activity", ACTIVITY_ID,
                 ("standards_profile_id",)),
            ]
        assert list_artifact_reviews(
            *args, workspace_root=root, standards_library=library
        )[0].artifact_review_id == "synthetic-review"
        assert list_moderation_records(
            *args, workspace_root=root, standards_library=library
        )[0].moderation_record_id == "synthetic-moderation"
        require_delta(before, snapshot_tree(root), {})
        write_workspace_standards_library(root, library)
    before = snapshot_tree(root)
    current = current_artifact_review(*args, artifact_id, workspace_root=root)
    assert current is not None and current.is_current
    assert current.artifact_review_id == "synthetic-review"
    assert current.snapshot_revision == moderated.commit.snapshot_revision
    assert list_artifact_reviews(*args, workspace_root=root) == (current,)
    assert show_artifact_review(
        *args, "synthetic-review", workspace_root=root
    ) == current
    records = list_moderation_records(*args, workspace_root=root)
    assert len(records) == 1 and records[0].is_current
    assert records[0].moderation_record_id == "synthetic-moderation"
    detail = show_moderation_record(
        *args, "synthetic-moderation", workspace_root=root
    )
    assert detail.summary == records[0]
    assert detail.rationale == "Synthetic reader regression."
    assert list_applicable_moderation_records(
        *args, evidence, workspace_root=root
    ) == records
    assessment = assess_moderation_requirement(*args, evidence, workspace_root=root)
    assert assessment.artifact_review_id == current.artifact_review_id
    assert not assessment.required
    assert assessment.applicable_moderation_records == records
    require_delta(before, snapshot_tree(root), {})
