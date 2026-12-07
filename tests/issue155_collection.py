"""#155 C2: exact assembly and status-only attribution qualification.

Imported after the connected preparation module is loaded. The sole
fixture substitution remains the strict synthetic terminal input driver.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pypdfium2 as pdfium
import pytest
from issue140_slice2_fixtures import WitnessWorkspace
from issue155_harness import PromptStep, require_delta, run_menu, snapshot_tree
from pds_core.routing_models import ModuleWorkRef
from PIL import Image, ImageDraw
from test_issue155_slice_b1_creation_reuse import (
    ACTOR,
    CONFIRM,
    PAUSE,
    assessment_graph,
    check_return_delta,
    entry,
    open_activity_steps,
    route_steps,
    step,
)

from concord.storage import list_work_snapshots, load_current_record_graph
from concord.workflows import ActivitySummary, inspect_artifact_attribution_review
from concord.workflows.artifact import list_artifact_scan_occurrences
from concord.workflows.artifact_assembly import (
    ArtifactAssemblyAmbiguityError,
    AssemblyPageSelection,
    resolve_returned_artifact_assembly,
)
from concord.workflows.returned_assembly_versions import list_verified_assembly_versions
from concord.workflows.teacher_artifact_choices import list_teacher_artifact_choices
from concord.workflows.teacher_evidence_chronology import (
    occurrence_labels,
    ordered_occurrences,
)


def collect_steps(
    root: Path, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    return (
        *open_activity_steps(root, activity),
        step("collect", "3", "3. Collect"),
    )


def cluster_one_artifact(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> str:
    graph = assessment_graph(fixture, activity)
    group = next(item for item in graph.groups if item.label == "Cluster 1")
    return next(
        item.artifact_instance_id for item in graph.artifact_instances
        if item.group_id == group.group_id
    )


def assemble_steps(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> tuple[PromptStep, ...]:
    artifact_id = cluster_one_artifact(fixture, activity)
    choices = list_teacher_artifact_choices(
        activity.class_id, activity.activity_id, workspace_root=fixture.root,
    )
    selected = next(
        i for i, item in enumerate(choices, 1)
        if item.summary.artifact_instance_id == artifact_id
    )
    return (
        *collect_steps(fixture.root, activity),
        step("assemble", "2", "2. Assemble returned work"),
        step("select-artifact", str(selected),
             f"{selected}. {choices[selected - 1].label}"),
    )


def assert_incomplete_collection_is_read_only(
    fixture: WitnessWorkspace, activity: ActivitySummary
) -> None:
    root = fixture.root
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *assemble_steps(fixture, activity),
            step("refused", "", "Stage: Partially returned",
                 "Routed returned pages: 1/2",
                 "No assembly or evidence change was attempted.", prompt=PAUSE),
            step("attribution", "3", "3. Review attribution"),
            step("confirm-all", "a", "Authors: 0", "Subjects: 0",
                 "Waiting for complete routed paper"),
            step("no-candidates", "", "There are no straightforward proposed",
                 prompt=PAUSE),
            step("quit", "q", "Review Attribution"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})


def verify_assembly(
    fixture: WitnessWorkspace,
    activity: ActivitySummary,
    selections: tuple[AssemblyPageSelection, ...] = (),
) -> tuple[str, Path, Path]:
    root = fixture.root
    artifact_id = cluster_one_artifact(fixture, activity)
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    loaded = load_current_record_graph(root, work, standards_library=fixture.standards)
    graph = loaded.graph
    artifact = next(
        item for item in graph.artifact_instances
        if item.artifact_instance_id == artifact_id
    )
    resolved = resolve_returned_artifact_assembly(
        activity.class_id, activity.activity_id, artifact_id,
        selections=selections, workspace_root=root,
    )
    assert resolved.work == work
    assert resolved.artifact_instance_id == artifact_id
    assert resolved.snapshot_revision == loaded.snapshot_revision
    assert resolved.snapshot_sha256 == loaded.snapshot_sha256
    assert resolved.page_count == 2
    data = resolved.output_path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == resolved.output_sha256
    pdf = pdfium.PdfDocument(data)
    try:
        assert len(pdf) == 2
    finally:
        pdf.close()
    manifest = json.loads(resolved.manifest_path.read_text(encoding="utf-8"))
    assert manifest["assembly_id"] == resolved.assembly_id
    assert manifest["work"] == {
        "module_id": "concord", "class_id": activity.class_id,
        "work_id": activity.activity_id,
    }
    assert manifest["artifact_instance_id"] == artifact_id
    assert manifest["output_sha256"] == resolved.output_sha256
    assert manifest["page_count"] == 2
    assert manifest["created_provenance"]["actor_id"] == ACTOR
    assert manifest["privacy_classification"] == artifact.privacy_policy.classification
    assert [item["logical_page_number"] for item in manifest["ordered_pages"]] == [
        1, 2,
    ]
    assert [item["artifact_page_id"] for item in manifest["ordered_pages"]] == list(
        artifact.page_ids
    )
    selected = {item.artifact_page_id: item.scan_reference_id for item in selections}
    for item in manifest["ordered_pages"]:
        candidates = [
            scan for scan in graph.scan_references
            if scan.artifact_page_id == item["artifact_page_id"]
            and (
                scan.artifact_page_id not in selected
                or scan.scan_reference_id == selected[scan.artifact_page_id]
            )
        ]
        assert len(candidates) == 1
        scan = candidates[0]
        assert item["scan_reference_id"] == scan.scan_reference_id
        assert item["source_scan_id"] == scan.source_scan_id
        assert item["source_page_number"] == scan.source_page_number
        assert item["retained_source_relative_path"] == (
            scan.retained_source_relative_path
        )
        assert item["retained_source_sha256"] == scan.retained_source_sha256
    return resolved.assembly_id, resolved.output_path, resolved.manifest_path


def assemble_exact(
    fixture: WitnessWorkspace,
    activity: ActivitySummary,
    occurrence_steps: tuple[PromptStep, ...] = (),
    selections: tuple[AssemblyPageSelection, ...] = (),
) -> tuple[str, Path, Path]:
    root = fixture.root
    before = assessment_graph(fixture, activity)
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    loaded = load_current_record_graph(root, work, standards_library=fixture.standards)
    prefix = (*assemble_steps(fixture, activity), *occurrence_steps)
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", "Exact occurrence selections:", ACTOR, prompt=CONFIRM),
            step("quit", "q", "2. Assemble returned work"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})
    run_menu(
        entry,
        (
            *prefix,
            step("assemble-confirm", "ASSEMBLE", "Exact occurrence selections:",
                 ACTOR, prompt=CONFIRM),
            step("receipt", "", "Pages: 2", "New exact assembly created and verified.",
                 "The original scan evidence was not changed.", prompt=PAUSE),
            step("quit", "q", "2. Assemble returned work"),
        ),
    )
    result = verify_assembly(fixture, activity, selections)
    _, output, manifest_path = result
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["source_snapshot_revision"] == loaded.snapshot_revision
    assert manifest["source_snapshot_sha256"] == loaded.snapshot_sha256
    # Assembly may add only its exact two files and their new parent directories.
    allowed: dict[str, tuple[str | None, str | None]] = {}
    for path in (output, manifest_path):
        relative = path.relative_to(root).as_posix()
        assert relative not in snapshot
        allowed[relative] = (None, hashlib.sha256(path.read_bytes()).hexdigest())
        for parent in path.parents:
            if parent == root:
                break
            relative = parent.relative_to(root).as_posix()
            if relative not in snapshot:
                allowed[relative] = (None, "directory")
    require_delta(snapshot, snapshot_tree(root), allowed)
    assert assessment_graph(fixture, activity) == before
    assert load_current_record_graph(
        root, work, standards_library=fixture.standards,
    ).snapshot_revision == loaded.snapshot_revision

    # Exact replay is read-only: the existing manifest and PDF must not change.
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("assemble-confirm", "ASSEMBLE", ACTOR, prompt=CONFIRM),
            step("reused", "", "Existing exact assembly verified and reused.",
                 prompt=PAUSE),
            step("quit", "q", "2. Assemble returned work"),
        ),
    )
    assert verify_assembly(fixture, activity, selections) == result
    require_delta(snapshot, snapshot_tree(root), {})
    return result


def confirm_returned_attribution(
    fixture: WitnessWorkspace, activity: ActivitySummary,
    *, select_individually: bool,
) -> None:
    root = fixture.root
    before = assessment_graph(fixture, activity)
    artifact_id = cluster_one_artifact(fixture, activity)
    authors = [
        item for item in before.artifact_authors
        if item.artifact_instance_id == artifact_id
    ]
    subjects = [
        item for item in before.artifact_subjects
        if item.artifact_instance_id == artifact_id
    ]
    assert len(authors) == len(subjects) == 1
    assert authors[0].attribution_status == "proposed"
    assert subjects[0].confirmation_status == "proposed"
    review = inspect_artifact_attribution_review(
        activity.class_id, activity.activity_id, workspace_root=root,
    )
    assert review.candidate_author_ids == (authors[0].artifact_author_id,)
    assert review.candidate_subject_ids == (subjects[0].artifact_subject_id,)
    prefix = (
        *collect_steps(root, activity),
        step("attribution", "3", "3. Review attribution"),
        step("all", "a", "Authors: 1", "Subjects: 1",
             "Waiting for complete routed paper"),
    )
    snapshot = snapshot_tree(root)
    run_menu(
        entry,
        (
            *prefix,
            step("cancel", "", "Authors to confirm: 1", "Subjects to confirm: 1",
                 ACTOR, prompt=CONFIRM),
            step("quit", "q", "Authors: 1", "Subjects: 1"),
        ),
    )
    require_delta(snapshot, snapshot_tree(root), {})

    expected_authors = tuple(
        replace(item, attribution_status="confirmed")
        if item.artifact_instance_id == artifact_id else item
        for item in before.artifact_authors
    )
    expected_subjects = tuple(
        replace(item, confirmation_status="confirmed")
        if item.artifact_instance_id == artifact_id else item
        for item in before.artifact_subjects
    )
    work = ModuleWorkRef("concord", activity.class_id, activity.activity_id)
    revisions = list_work_snapshots(root, work)
    if select_individually:
        run_menu(
            entry,
            (
                *prefix[:-1],
                step("select", "s", "S. Select multiple proposals"),
                step("author", "1", "1. [ ]", "Completed by"),
                step("done", "d", "Selected: 1"),
                step("confirm", "CONFIRM", "Authors to confirm: 1",
                     "Subjects to confirm: 0", ACTOR, prompt=CONFIRM),
                step("receipt", "", "Authors confirmed: 1",
                     "Subjects confirmed: 0", prompt=PAUSE),
                step("quit", "q", "Authors: 0", "Subjects: 1"),
            ),
        )
        assert assessment_graph(fixture, activity) == replace(
            before, artifact_authors=expected_authors,
        )
        assert list_work_snapshots(root, work) == (*revisions, revisions[-1] + 1)
        prefix = (
            *prefix[:-1],
            step("all", "a", "Authors: 0", "Subjects: 1"),
        )
    run_menu(
        entry,
        (
            *prefix,
            step("confirm", "CONFIRM",
                 f"Authors to confirm: {0 if select_individually else 1}",
                 "Subjects to confirm: 1", ACTOR, prompt=CONFIRM),
            step("receipt", "",
                 f"Authors confirmed: {0 if select_individually else 1}",
                 "Subjects confirmed: 1", prompt=PAUSE),
            step("quit", "q", "Authors: 0", "Subjects: 0", "Already confirmed: 2"),
        ),
    )
    assert assessment_graph(fixture, activity) == replace(
        before, artifact_authors=expected_authors, artifact_subjects=expected_subjects,
    )
    increments = (1, 2) if select_individually else (1,)
    assert list_work_snapshots(root, work) == (
        *revisions, *(revisions[-1] + i for i in increments),
    )


def qualify_assembly_and_attribution(
    fixture: WitnessWorkspace,
    source: ActivitySummary,
    target: ActivitySummary,
    folder: Path,
) -> None:
    root = fixture.root
    source_tree = root / "classes" / source.class_id
    target_tree = root / "classes" / target.class_id
    target_before = snapshot_tree(target_tree)
    first = assemble_exact(fixture, source)
    old_output = first[1].read_bytes()
    old_manifest = first[2].read_bytes()
    original = folder / "source-page-1.png"
    replacement = folder / "source-page-1-replacement.png"
    with Image.open(original) as image:
        marked = image.convert("RGB")
        try:
            ImageDraw.Draw(marked).text(
                (40, marked.height - 105), "SYNTHETIC REPLACEMENT", fill="black",
            )
            marked.save(replacement)
        finally:
            marked.close()
    assert replacement.read_bytes() != original.read_bytes()
    before = assessment_graph(fixture, source)
    artifact_id = cluster_one_artifact(fixture, source)
    artifact = next(
        item for item in before.artifact_instances
        if item.artifact_instance_id == artifact_id
    )
    first_page = artifact.page_ids[0]
    run_menu(
        entry,
        (
            *route_steps(root, source, (replacement,)),
            step("route", "ROUTE", f"Source: {replacement}", prompt=CONFIRM),
            step("receipt", "", "Dispatched: 1", "Review required: 0",
                 prompt=PAUSE),
            step("quit", "q", "1. Route scans"),
        ),
    )
    after = check_return_delta(fixture, source, before, {first_page: replacement})
    prior_ids = {item.scan_reference_id for item in before.scan_references}
    new_scan = next(
        item for item in after.scan_references
        if item.scan_reference_id not in prior_ids
    )
    with pytest.raises(ArtifactAssemblyAmbiguityError):
        resolve_returned_artifact_assembly(
            source.class_id, source.activity_id, artifact_id, workspace_root=root,
        )
    occurrences = ordered_occurrences(tuple(
        item for item in list_artifact_scan_occurrences(
            source.class_id, source.activity_id, artifact_id, workspace_root=root,
        ) if item.artifact_page_id == first_page
    ))
    assert len(occurrences) == 2
    selected = next(
        i for i, item in enumerate(occurrences, 1)
        if item.scan_reference_id == new_scan.scan_reference_id
    )
    labels = occurrence_labels(occurrences)
    selections = (AssemblyPageSelection(
        artifact_page_id=first_page, scan_reference_id=new_scan.scan_reference_id,
    ),)
    second = assemble_exact(
        fixture, source,
        (step("choose-occurrence", str(selected), "Choose Returned Occurrence",
              f"{selected}. {labels[selected - 1]}"),),
        selections,
    )
    assert first[0] != second[0]
    assert first[1].read_bytes() == old_output
    assert first[2].read_bytes() == old_manifest
    assert second[1].read_bytes() != old_output
    versions = list_verified_assembly_versions(
        source.class_id, source.activity_id, artifact_id, workspace_root=root,
    )
    assert {item.assembly_id for item in versions} == {first[0], second[0]}
    for version in versions:
        verified = verify_assembly(fixture, source, version.selections)
        assert verified[0] == version.assembly_id
    confirm_returned_attribution(fixture, source, select_individually=True)
    require_delta(target_before, snapshot_tree(target_tree), {})

    source_before = snapshot_tree(source_tree)
    assemble_exact(fixture, target)
    confirm_returned_attribution(fixture, target, select_individually=False)
    require_delta(source_before, snapshot_tree(source_tree), {})
