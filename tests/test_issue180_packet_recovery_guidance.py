"""Teacher-facing storage failure routing, with synthetic native witnesses."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import replace
from types import SimpleNamespace

import pytest
import test_packet_generation_menu_issue110 as menu_fixture
import test_packet_rendering_issue62 as render_fixture
from test_issue180_recovery_plan import _interrupted, _inventory, _seed
from test_storage import storage_case as storage_case

import concord.menu_packet_generation as menu
import concord.menu_prompts as prompts
import concord.menu_recovery as recovery
import concord.storage as storage
import concord.workflows.packet_instantiation_commit as instantiation
import concord.workflows.packet_rendering as rendering
from concord.storage_errors import (
    ConcordStorageIntegrityError,
    ConcordStoragePartialSuccessError,
    ConcordStorageRecoveryRequiredError,
)
from concord.storage_paths import (
    canonical_guard_path,
    state_path,
    transaction_prepared_path,
    work_root,
    write_lock_path,
)
from concord.storage_recovery_disposition import inspect_recovery_disposition
from concord.storage_recovery_guard import RecoveryGuardBusy, exclusive_local_guard


@pytest.mark.parametrize("condition", ["active", "legacy", "intent", "journal"])
def test_native_storage_refusal_guides_teacher(storage_case, monkeypatch, condition):
    root, work, session = _seed(storage_case)
    if condition == "legacy":
        write_lock_path(root, work).write_bytes(b"legacy fence")
    elif condition == "intent":
        transaction_prepared_path(root, work).write_bytes(b"retained evidence")
    elif condition == "journal":
        (state_path(root, work) / "recovery").mkdir()
    before = _inventory(root)
    shown = []
    monkeypatch.setattr(prompts, "show_result", lambda *args: shown.append(args))

    def no_retry():
        pytest.fail("ordinary reload prompt must not handle recovery refusal")

    monkeypatch.setattr(prompts, "prompt_conflict_reload", no_retry)
    guard = (
        exclusive_local_guard(canonical_guard_path(root, work))
        if condition == "active" else nullcontext()
    )
    with guard:
        expected = (
            RecoveryGuardBusy if condition == "active"
            else ConcordStorageRecoveryRequiredError
        )
        with pytest.raises(expected) as caught:
            storage.commit_record_batch(
                root, work, (replace(session, notes="blocked"),),
                expected_snapshot_revision=1,
            )
        prompts.handle_write_error(
            caught.value, reload=no_retry, error_title="Unexpected error",
        )
    assert _inventory(root) == before
    title, lines = shown[0]
    assert title == (
        "Activity Save May Be In Progress" if condition == "active"
        else "Activity Recovery Required"
    )
    assert "9. Storage Recovery" in " ".join(lines)
    assert "legacy fence" not in " ".join(lines)


@pytest.mark.parametrize("entry,selector", [
    ("generate", "_choose_active_packet"),
    ("generation", "_choose_generation"),
    ("instance", "_choose_instance"),
    ("resume", "list_packet_instances"),
])
def test_packet_entry_points_recognize_wrapped_storage_refusals(
    monkeypatch, entry, selector,
):
    shown = []

    def fail(*args, **kwargs):
        raise RuntimeError("unrelated wrapper") from (
            ConcordStorageRecoveryRequiredError("private raw path")
        )

    monkeypatch.setattr(menu, selector, fail)
    monkeypatch.setattr(menu, "show_result", lambda *args: shown.append(args))
    activity, session = menu_fixture._activity(), menu_fixture._state()
    if entry == "generate":
        menu._generate(activity, session)
    elif entry == "generation":
        menu._render_generation(activity, session)
    elif entry == "instance":
        menu._render_instance(activity, session)
    else:
        menu._resume_generation(activity)
    assert len(shown) == 1
    title, lines = shown[0]
    output = " ".join(lines)
    assert title == "Activity Recovery Required"
    assert "9. Storage Recovery" in output
    assert "private raw path" not in output
    assert "unrelated wrapper" not in output


@pytest.mark.parametrize(
    "condition", ["active", "pending", "before", "after", "render"],
)
@pytest.mark.parametrize("mode", ["single", "complete"])
def test_real_packet_render_distinguishes_pdf_and_activity_save(
    tmp_path, monkeypatch, condition, mode,
):
    root = render_fixture._workspace(tmp_path)
    _, committed = render_fixture._installed_packet(root)
    activity, session = menu_fixture._activity(), menu_fixture._state()
    work = committed.native_commit.work
    state = state_path(root, work)
    before = _inventory(state)
    revision = storage.load_current_record_graph(root, work).snapshot_revision
    shown = []
    monkeypatch.setattr(menu, "show_result", lambda *args: shown.append(args))
    monkeypatch.setattr(
        menu, "confirm_actor_write", lambda *a, **kw: render_fixture._actor(),
    )
    if mode == "single":
        selected = SimpleNamespace(
            packet_instance_id=committed.packet_instance_ids[0],
            generation_status="rendering", target_key="synthetic target",
        )
        monkeypatch.setattr(menu, "_choose_instance", lambda *a, **kw: selected)
        monkeypatch.setattr(
            menu, "render_packet_instance",
            lambda request: rendering.render_packet_instance(
                request, workspace_root=root,
            ),
        )
    else:
        selected = replace(
            menu_fixture._summary(rendering=1, generated=0),
            generation_id=committed.generation_id, snapshot_revision=revision,
        )
        monkeypatch.setattr(menu, "_choose_generation", lambda *a, **kw: selected)
        monkeypatch.setattr(
            menu, "render_packet_generation",
            lambda request: rendering.render_packet_generation(
                request, workspace_root=root,
            ),
        )

    def fail(*args, **kwargs):
        raise OSError("synthetic I/O interruption")

    if condition == "pending":
        write_lock_path(root, work).write_bytes(b"retained legacy evidence")
        before = _inventory(state)
    guard = (
        exclusive_local_guard(canonical_guard_path(root, work))
        if condition == "active" else nullcontext()
    )
    with monkeypatch.context() as fault, guard:
        if condition == "before":
            fault.setattr(storage, "_publish", fail)
        elif condition == "after":
            fault.setattr(storage, "load_current_record_graph", fail)
        elif condition == "render":
            fault.setattr(rendering, "_safe_install", fail)
        if mode == "single":
            menu._render_instance(activity, session)
        else:
            menu._render_generation(activity, session)
    assert len(shown) == 1
    title, lines = shown[0]
    output = " ".join(lines)
    pdfs = tuple((work_root(root, work) / "rendered" / "packets").glob("*.pdf"))
    if condition == "render":
        assert not pdfs
        assert "Storage Recovery" not in output
        assert _inventory(state) == before
        if mode == "complete":
            assert "Retry the complete generation" in output
        return
    assert len(pdfs) == 1 and pdfs[0].read_bytes().startswith(b"%PDF")
    assert "9. Storage Recovery" in output
    assert "PDF" in output
    assert "Retry the complete generation" not in output
    assert "Resume incomplete route preparation" not in output
    assert "retry to reconcile" not in output
    if condition == "active":
        assert title == "Activity Save May Be In Progress"
        assert _inventory(state) == before
    elif condition == "pending":
        assert title == "Activity Recovery Required"
        assert _inventory(state) == before
    else:
        assert title == "Activity Save Needs Review"
        assert "could not confirm" in output
        assert write_lock_path(root, work).exists()
        loaded = storage.load_current_record_graph(root, work)
        assert loaded.snapshot_revision == revision + (condition == "after")


@pytest.mark.parametrize("published", [False, True])
def test_partial_storage_outcome_has_priority_over_cause(published):
    error = ConcordStoragePartialSuccessError(
        "private path", durable_paths=("private path",),
        pointer_published=published, snapshot_revision=2 if published else None,
        snapshot_sha256="a" * 64 if published else None,
    )
    error.__cause__ = RecoveryGuardBusy("earlier cause")
    title, lines = prompts.storage_recovery_guidance(error)
    assert title == "Activity Save Needs Review"
    assert "could not confirm" in " ".join(lines)
    assert "private path" not in " ".join(lines)
    assert ("recorded publication" in " ".join(lines)) == published


def test_guidance_does_not_infer_storage_error_from_text_or_context():
    ordinary = RuntimeError("Unresolved transaction evidence")
    ordinary.__context__ = ConcordStorageIntegrityError("unrelated context")
    assert prompts.storage_recovery_guidance(ordinary) is None
    ordinary.__cause__ = ordinary
    assert prompts.storage_recovery_guidance(ordinary) is None


@pytest.mark.parametrize("condition", ["active", "pending", "route"])
def test_real_resume_route_preparation_distinguishes_storage(
    tmp_path, monkeypatch, condition,
):
    root = render_fixture._workspace(tmp_path)

    def fail(*args, **kwargs):
        raise OSError("synthetic route interruption")

    # Stop real generation after its initial durable Activity commit.
    with monkeypatch.context() as fault:
        fault.setattr(instantiation, "reconcile_concord_route_registration", fail)
        with pytest.raises(
            instantiation.PacketInstantiationPartialSuccessError
        ) as caught:
            render_fixture._installed_packet(root)
    result = caught.value.result
    work = result.native_commit.work
    if condition == "pending":
        write_lock_path(root, work).write_bytes(b"retained legacy evidence")
    state = state_path(root, work)
    before = _inventory(state)
    shown = []
    monkeypatch.setattr(menu, "show_result", lambda *args: shown.append(args))
    monkeypatch.setattr(
        menu, "list_packet_instances",
        lambda *a, **kw: (SimpleNamespace(
            generation_id=result.generation_id, generation_status="routes_pending",
        ),),
    )
    monkeypatch.setattr(menu, "select_one", lambda *a, **kw: result.generation_id)
    monkeypatch.setattr(
        menu, "resume_packet_instantiation",
        lambda *a: instantiation.resume_packet_instantiation(*a, workspace_root=root),
    )
    guard = (
        exclusive_local_guard(canonical_guard_path(root, work))
        if condition == "active" else nullcontext()
    )
    with monkeypatch.context() as fault, guard:
        if condition == "route":
            fault.setattr(instantiation, "reconcile_concord_route_registration", fail)
        menu._resume_generation(menu_fixture._activity())
    assert len(shown) == 1
    title, lines = shown[0]
    output = " ".join(lines)
    assert _inventory(state) == before
    if condition == "route":
        assert "Storage Recovery" not in output
        assert title == "Packet Generation Partial Success"
    else:
        assert "9. Storage Recovery" in output
        assert "Routes checked:" in output
        assert title == (
            "Activity Save May Be In Progress" if condition == "active"
            else "Activity Recovery Required"
        )


def test_read_only_recovery_summary_does_not_assert_writer_death(
    storage_case, monkeypatch,
):
    root, work = _interrupted(storage_case, monkeypatch)
    before = _inventory(root)
    with exclusive_local_guard(canonical_guard_path(root, work)):
        reviewed = inspect_recovery_disposition(root, work)
        assert reviewed.kind == "review_plan"
        summary = " ".join(recovery._summary(reviewed))
        assert "still be saving" in summary
        assert "An interrupted save was found" not in summary
        assert "check again" in summary
    assert _inventory(root) == before
