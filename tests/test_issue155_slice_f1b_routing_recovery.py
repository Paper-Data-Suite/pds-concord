"""#155 F1b: real QR ambiguity, distinct retention, exact dispatch replay."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import pytest
from issue140_slice2_fixtures import ACTIVITY_ID, SOURCE_CLASS, build_workspace
from issue155_harness import require_delta, run_menu, snapshot_tree
from pds_core.module_dispatch import (
    ModuleRouteHandlingError,
    RouteDispatchRequest,
    dispatch_route,
)
from pds_core.module_profiles import build_module_registry
from pds_core.routing_models import ModuleWorkRef, RouteLocator
from pds_core.scan_failure_metadata import (
    load_routing_failure_metadata,
    routing_failure_metadata_path,
)
from PIL import Image
from test_issue132_zxing3_scan import _qr
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    PAUSE,
    assessment_graph,
    check_return_delta,
    entry,
    route_steps,
    step,
)

from concord.models import PrivacyPolicy
from concord.routing.review import list_routing_failures
from concord.routing.scan_intake import _default_decode, route_scan_sources
from concord.storage import list_work_snapshots
from concord.workflows import WorkflowActor, show_activity
from concord.workflows.artifact_page import (
    ArtifactPagePlan,
    ConcordRouteDispatchResult,
    PrepareArtifactPagesRequest,
    prepare_artifact_pages,
)


def write_two_codes(path: Path, first: str, second: str) -> None:
    with _qr(first) as left, _qr(second) as right:
        with Image.new(
            "RGB",
            (left.width + right.width + 120, max(left.height, right.height) + 80),
            "white",
        ) as page:
            page.paste(left, (20, 40))
            page.paste(right, (left.width + 100, 40))
            page.save(path)


def test_ambiguous_qr_and_exact_occurrence_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = tmp_path / "isolated-profile"
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(profile))
    monkeypatch.setenv("NO_COLOR", "1")
    fixture = build_workspace(tmp_path, orientation="evidence_only")
    root = fixture.root
    monkeypatch.setenv("PDS_WORKSPACE_ROOT", str(root))
    work = ModuleWorkRef("concord", SOURCE_CLASS, ACTIVITY_ID)
    other = root / "classes" / fixture.target.class_id
    other_before = snapshot_tree(other)
    prepared = prepare_artifact_pages(
        PrepareArtifactPagesRequest(
            class_id=SOURCE_CLASS, activity_id=ACTIVITY_ID,
            artifact_instance_id="f1b-artifact",
            template_version_id="f1b-template",
            artifact_category="student_work",
            expected_snapshot_revision=1,
            actor=WorkflowActor(actor_id=ACTOR),
            pages=(ArtifactPagePlan(page_number=1), ArtifactPagePlan(page_number=2)),
            privacy_policy=PrivacyPolicy(classification="teacher_restricted"),
        ),
        workspace_root=root,
    )
    first, second = prepared.pages
    assert first.pds2_payload and second.pds2_payload and first.route_id
    assert first.pds2_payload != second.pds2_payload
    activity = show_activity(SOURCE_CLASS, ACTIVITY_ID, workspace_root=root).summary
    graph = assessment_graph(fixture, activity)
    revisions = list_work_snapshots(root, work)
    assert not graph.scan_references
    ambiguous = tmp_path / "ambiguous.png"
    repeated = tmp_path / "repeated.png"
    duplicate = tmp_path / "duplicate.png"
    write_two_codes(ambiguous, first.pds2_payload, second.pds2_payload)
    write_two_codes(repeated, first.pds2_payload, first.pds2_payload)
    duplicate.write_bytes(repeated.read_bytes())
    inputs = {p: p.read_bytes() for p in (ambiguous, repeated, duplicate)}
    (decoded,) = _default_decode(ambiguous)
    assert set(decoded) == {first.pds2_payload, second.pds2_payload}
    assert _default_decode(repeated) == ((first.pds2_payload,),)

    # Ordinary Collect menu: cancellation must not even retain the input.
    before = snapshot_tree(root)
    prefix = route_steps(root, activity, (ambiguous,))
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", f"Source: {ambiguous}", prompt=CONFIRM),
            step("quit", "q", "1. Route scans"),
        ),
    )
    require_delta(before, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *prefix,
            step("route", "ROUTE", f"Source: {ambiguous}", prompt=CONFIRM),
            step("receipt", "", "Sources: 1", "Dispatched: 0", "Review required: 1",
                 prompt=PAUSE),
            step("quit", "q", "1. Route scans"),
        ),
    )
    (failure,) = list_routing_failures(workspace_root=root)
    metadata = load_routing_failure_metadata(root, failure.failure_id)
    assert metadata.failure_category == "route_ambiguous"
    assert metadata.stage == "payload_parsing"
    assert metadata.route_locator is None and metadata.target is None
    assert metadata.source_filename == ambiguous.name
    assert metadata.source_page_number == 1
    assert metadata.retained_source_path is not None
    retained = root / metadata.retained_source_path
    assert retained.read_bytes() == inputs[ambiguous]
    assert metadata.source_sha256 == hashlib.sha256(inputs[ambiguous]).hexdigest()
    # Only the two intended files and their previously absent parent dirs.
    expected = {}
    for path in (retained, routing_failure_metadata_path(root, failure.failure_id)):
        relative = path.relative_to(root).as_posix()
        assert relative not in before
        expected[relative] = (None, hashlib.sha256(path.read_bytes()).hexdigest())
        for parent in path.relative_to(root).parents:
            key = parent.as_posix()
            if key != "." and key not in before:
                expected[key] = (None, "directory")
    require_delta(before, snapshot_tree(root), expected)
    assert assessment_graph(fixture, activity) == graph
    assert list_work_snapshots(root, work) == revisions

    # Public intake service: real decoder and Core registry, no stand-ins.
    first_result = route_scan_sources((repeated,), workspace_root=root)
    assert first_result.dispatched_count == 1 and first_result.failure_count == 0
    (source,) = first_result.sources
    assert source.retained_source is not None
    (page,) = source.pages
    assert page.locator == RouteLocator("PDS2", work, first.route_id)
    assert isinstance(page.module_result, ConcordRouteDispatchResult)
    assert not page.module_result.replayed
    partial = check_return_delta(
        fixture, activity, graph, {first.artifact_page_id: repeated},
    )
    assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
    registry = build_module_registry()
    request = RouteDispatchRequest(page.locator, source.retained_source, 1)
    before = snapshot_tree(root)
    replay = dispatch_route(root, registry, request).module_result
    assert isinstance(replay, ConcordRouteDispatchResult) and replay.replayed
    assert replay == replace(page.module_result, replayed=True)
    require_delta(before, snapshot_tree(root), {})

    # Digest mismatch must not be silently accepted even for the same route.
    invalid = replace(source.retained_source, source_sha256="0" * 64)
    with pytest.raises(ModuleRouteHandlingError):
        dispatch_route(root, registry, RouteDispatchRequest(page.locator, invalid, 1))
    require_delta(before, snapshot_tree(root), {})

    # Identical bytes received as a distinct intake are not the same occurrence.
    result = route_scan_sources((duplicate,), workspace_root=root)
    assert result.dispatched_count == 1 and result.failure_count == 0
    (new_source,) = result.sources
    assert new_source.retained_source is not None
    assert new_source.retained_source.source_sha256 == (
        source.retained_source.source_sha256
    )
    assert new_source.retained_source.source_scan_id != (
        source.retained_source.source_scan_id
    )
    final = check_return_delta(
        fixture, activity, partial, {first.artifact_page_id: duplicate},
    )
    assert len(final.scan_references) == 2
    assert {item.artifact_page_id for item in final.scan_references} == {
        first.artifact_page_id,
    }
    assert list_work_snapshots(root, work) == (
        *revisions, revisions[-1] + 1, revisions[-1] + 2,
    )
    assert not final.artifact_reviews and not final.score_records
    assert tuple(list_routing_failures(workspace_root=root)) == (failure,)
    assert all(p.read_bytes() == data for p, data in inputs.items())
    require_delta(other_before, snapshot_tree(other), {})
