from __future__ import annotations

import sys

import pytest
from test_issue180_recovery_execution import _admitted
from test_issue180_recovery_journal import _approved
from test_issue180_recovery_plan import _interrupted, _inventory, _seed
from test_issue180_recovery_prefix import _interrupted_repair
from test_issue180_repeated_initial_recovery import _kill_initial
from test_storage import storage_case as storage_case

import concord.menu as menu
import concord.menu_recovery as recovery
from concord.menu_context import MenuSessionContext
from concord.storage import load_current_record_graph
from concord.storage_paths import state_path, write_lock_path
from concord.storage_recovery_bundle import export_review_bundle
from concord.storage_recovery_plan import prepare_recovery_plan
from concord.workflows import WorkflowActor


def _state():
    return MenuSessionContext(actor=WorkflowActor(actor_id="synthetic-operator"))


def _inputs(monkeypatch, values):
    entries = iter(values)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(entries))


def _launch(root, monkeypatch, values, state=None):
    monkeypatch.setattr(recovery, "resolve_workspace_root", lambda: root)
    _inputs(monkeypatch, values)
    recovery.launch_recovery_menu(state or _state())


def _directory(tmp_path):
    directory = tmp_path / "private-review"
    directory.mkdir()
    return directory


def _filesystem():
    return "NTFS" if sys.platform == "win32" else "EXT4"


def test_main_menu_dispatch_is_explicit(monkeypatch, capsys):
    seen = []
    monkeypatch.setattr(menu, "launch_recovery_menu", lambda state: seen.append(state))
    _inputs(monkeypatch, ["9", "q"])
    assert menu.launch_menu() == 0
    assert len(seen) == 1
    assert "9. Storage Recovery" in capsys.readouterr().out


@pytest.mark.parametrize("published", [False, True])
def test_teacher_export_admit_and_resume_are_separate(
    storage_case, monkeypatch, tmp_path, capsys, published,
):
    root, work = _interrupted(storage_case, monkeypatch, published=published)
    plan = prepare_recovery_plan(root, work)
    directory = _directory(tmp_path)
    path = directory / f"Concord-Recovery-{plan.transaction_token}.review.json"
    before = _inventory(root)
    _launch(root, monkeypatch, [
        "1", "1", "2", _filesystem(), str(directory), "SAVE REVIEW", "", "b",
    ])
    assert path.is_file()
    assert _inventory(root) == before
    assert not (state_path(root, work) / "recovery").exists()
    _launch(root, monkeypatch, ["1", "1", "3", str(path), "APPROVE RECOVERY", "", "b"])
    assert (state_path(root, work) / "recovery").is_dir()
    assert write_lock_path(root, work).exists()
    for name, digest in before.items():
        assert _inventory(root).get(name) == digest
    _launch(root, monkeypatch, ["1", "1", "4", "FINISH RECOVERY", "", "b"])
    assert not (state_path(root, work) / "recovery").exists()
    assert not write_lock_path(root, work).exists()
    assert load_current_record_graph(root, work).snapshot_revision == (
        2 if published else 1
    )
    out = capsys.readouterr().out
    assert "Recovery has not been approved" in out
    assert "No original files removed" in out
    assert "No classroom action was retried" in out
    assert "SHA-256" not in out
    assert "Plan SHA-256" not in out


def test_initial_work_without_marker_is_selectable(
    storage_case, monkeypatch, tmp_path, capsys,
):
    root, activity, _ = storage_case
    work = activity.work_reference
    _kill_initial(root, tmp_path / "first", "prepared")
    assert not (state_path(root, work) / "work.json").exists()
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "1", "", "b"])
    assert _inventory(root) == before
    output = capsys.readouterr().out
    assert work.work_id in output
    assert "No saved revision was established" in output
    assert "Plan SHA-256" not in output


@pytest.mark.parametrize("stage", ["export", "admit", "resume"])
def test_cancellation_never_executes_reviewed_action(
    storage_case, monkeypatch, tmp_path, stage,
):
    if stage == "resume":
        root, work, _, _, _ = _admitted(storage_case, monkeypatch)
        values = ["1", "1", "4", "", "b"]
        directory = None
    else:
        root, work = _interrupted(storage_case, monkeypatch)
        plan = prepare_recovery_plan(root, work)
        directory = _directory(tmp_path)
        if stage == "admit":
            path = export_review_bundle(root, plan, _approved(plan), directory)
            values = ["1", "1", "3", str(path), "", "b"]
        else:
            values = ["1", "1", "2", _filesystem(), str(directory), "", "b"]
    before = _inventory(root)
    _launch(root, monkeypatch, values)
    assert _inventory(root) == before
    if stage == "export":
        assert directory is not None and not tuple(directory.iterdir())


@pytest.mark.parametrize("stage", ["partial-copy", "partial-finalization"])
def test_teacher_prefix_repair_does_not_resume(
    storage_case, monkeypatch, tmp_path, stage, capsys,
):
    root, work, plan, _ = _interrupted_repair(
        storage_case, monkeypatch, tmp_path, stage,
    )
    state = state_path(root, work)
    _launch(root, monkeypatch, ["1", "1", "4", "REPAIR FILE", "", "b"])
    assert (state / "recovery").is_dir()
    assert not (state / "recovery-history" / plan.transaction_token).exists()
    assert "recovery remains pending" in capsys.readouterr().out
    _launch(root, monkeypatch, ["1", "1", "4", "FINISH RECOVERY", "", "b"])
    assert (state / "recovery-history" / plan.transaction_token).is_dir()


def test_incomplete_admission_recovers_via_external_bundle(
    storage_case, monkeypatch, tmp_path,
):
    from test_issue180_recovery_restart import _kill_at

    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    path = export_review_bundle(root, plan, _approved(plan), _directory(tmp_path))
    _kill_at(root, work, tmp_path, "partial-admission")
    _launch(root, monkeypatch, ["1", "1", "3", str(path), "REPAIR FILE", "", "b"])
    assert (state_path(root, work) / "recovery").is_dir()
    _launch(root, monkeypatch, ["1", "1", "4", "FINISH RECOVERY", "", "b"])
    assert not write_lock_path(root, work).exists()


def test_operator_required_does_not_offer_mutating_choices(
    storage_case, monkeypatch, capsys,
):
    root, work, _ = _seed(storage_case)
    write_lock_path(root, work).write_bytes(b"legacy private synthetic payload")
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "2", "3", "4", "1", "", "b"])
    assert _inventory(root) == before
    output = capsys.readouterr().out
    assert "Recovery cannot safely proceed yet" in output
    assert "notice left by an app" in output
    assert "Close other Concord" in output
    assert "R to check again" in output
    assert "Saved records verified" in output
    assert "2. Save Recovery Review" not in output
    assert "3. Open Review File" not in output
    assert "4. Finish Approved Recovery" not in output
    assert "4. Repair Incomplete Recovery File" not in output
    # Pytest includes this test name in the displayed workspace directory.
    # Normalize only the exact known path; diagnostic codes elsewhere must fail.
    workspace = f"Workspace: {root}"
    assert workspace in output
    teacher_output = output.replace(workspace, "Workspace: <synthetic>")
    assert "operator_required" not in teacher_output
    assert "SHA-256" not in teacher_output
    assert "legacy private synthetic payload" not in teacher_output


@pytest.mark.parametrize("change", ["workspace", "actor", "evidence"])
def test_changed_review_aborts_before_admission(
    storage_case, monkeypatch, tmp_path, change, capsys,
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    path = export_review_bundle(root, plan, _approved(plan), _directory(tmp_path))
    state = _state()
    before = _inventory(root)
    selected = [root]
    expected = [before]

    def confirm(*_a, **_kw):
        if change == "workspace":
            selected[0] = tmp_path / "other-workspace"
        elif change == "actor":
            state.actor = WorkflowActor(actor_id="changed-operator")
        else:
            write_lock_path(root, work).write_bytes(b"changed fence")
            expected[0] = _inventory(root)
        return True

    monkeypatch.setattr(recovery, "confirm_write", confirm)
    monkeypatch.setattr(recovery, "resolve_workspace_root", lambda: selected[0])
    _inputs(monkeypatch, ["1", "1", "3", str(path), ""])
    recovery.launch_recovery_menu(state)
    assert _inventory(root) == expected[0]
    assert not (state_path(root, work) / "recovery").exists()
    assert "Recovery Action Not Completed" in capsys.readouterr().out


@pytest.mark.parametrize("command", ["b", "m", "q"])
def test_navigation_from_recovery_menu(storage_case, monkeypatch, command):
    root, work = _interrupted(storage_case, monkeypatch)
    before = _inventory(root)
    monkeypatch.setattr(recovery, "resolve_workspace_root", lambda: root)
    monkeypatch.setattr(menu, "new_menu_session", _state)
    _inputs(monkeypatch, ["9", "1", "1", command] + ([] if command == "q" else ["q"]))
    assert menu.launch_menu() == 0
    assert _inventory(root) == before


def test_eof_in_recovery_confirmation_does_not_write(
    storage_case, monkeypatch, tmp_path,
):
    root, work = _interrupted(storage_case, monkeypatch)
    before = _inventory(root)
    directory = _directory(tmp_path)
    monkeypatch.setattr(recovery, "resolve_workspace_root", lambda: root)
    monkeypatch.setattr(menu, "new_menu_session", _state)
    values = iter(["9", "1", "1", "2", _filesystem(), str(directory)])

    def read(_prompt=""):
        try:
            return next(values)
        except StopIteration:
            raise EOFError from None

    monkeypatch.setattr("builtins.input", read)
    assert menu.launch_menu() == 0
    assert _inventory(root) == before and not tuple(directory.iterdir())


def test_unsafe_collection_entry_cannot_be_selected(storage_case, monkeypatch, capsys):
    root, work, _ = _seed(storage_case)
    collection = state_path(root, work).parent.parent
    (collection / "unrecognized-file").write_bytes(b"unknown")
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", ""])
    assert _inventory(root) == before
    assert "Storage Recovery Unavailable" in capsys.readouterr().out


def test_advanced_details_are_opt_in_and_read_only(storage_case, monkeypatch, capsys):
    root, work, _ = _seed(storage_case)
    write_lock_path(root, work).write_bytes(b"legacy private synthetic payload")
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "t", "", "b"])
    output = capsys.readouterr().out
    assert "Advanced Recovery Diagnostics" in output
    assert "operator_required" in output
    assert "SHA-256" in output
    assert "legacy private synthetic payload" not in output
    assert _inventory(root) == before


@pytest.mark.parametrize("kind,expected", [
    ("no_interruption_observed", "No interrupted save"),
    ("review_plan", "Choose Save Recovery Review"),
    ("review_retained", "Review and finish recovery"),
    ("review_prefix", "repair that file first"),
    ("review_bundle", "Choose Open Review File"),
    ("standards_required", "Standards library"),
    ("retry_observation", "inspect again"),
    ("operator_required", "steps you can take"),
])
def test_teacher_summary_uses_actionable_language(storage_case, kind, expected):
    from dataclasses import replace

    from concord.storage_recovery_disposition import inspect_recovery_disposition

    root, work, _ = _seed(storage_case)
    observed = inspect_recovery_disposition(root, work)
    summary = "\n".join(recovery._summary(replace(observed, kind=kind)))
    assert "Saved work:" in summary
    assert "What should I do?" in summary
    assert expected in summary
    assert "SHA-256" not in summary
    assert "transaction_unproven" not in summary
    if kind == "retry_observation":
        assert "Saved records verified" not in summary


def test_unverified_history_never_claims_saved_work_is_intact(storage_case):
    from dataclasses import replace

    from concord.storage_recovery_disposition import inspect_recovery_disposition

    root, work, _ = _seed(storage_case)
    observed = inspect_recovery_disposition(root, work)
    for closure in ("invalid", "blocked", "ambiguous_initial", "unstable"):
        disposition = replace(
            observed, kind="operator_required", reason="committed_history_unverified",
            observation=replace(observed.observation, closure_status=closure),
        )
        assert "Integrity could not be confirmed" in recovery._saved_work(disposition)


def test_legacy_recheck_is_read_only(storage_case, monkeypatch, capsys):
    root, work, _ = _seed(storage_case)
    write_lock_path(root, work).write_bytes(b"unknown previous save")
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "1", "", "r", "b"])
    output = capsys.readouterr().out
    assert "Pause file sync" in output
    assert "Recovery cannot safely proceed yet" in output
    assert _inventory(root) == before


def test_teacher_finds_matching_review_in_folder(
    storage_case, monkeypatch, tmp_path, capsys,
):
    root, work = _interrupted(storage_case, monkeypatch)
    plan = prepare_recovery_plan(root, work)
    directory = _directory(tmp_path)
    path = export_review_bundle(root, plan, _approved(plan), directory)
    (directory / "Concord-Recovery-not-a-token.review.json").write_bytes(b"invalid")
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "3", str(directory), "1", "", "b"])
    output = capsys.readouterr().out
    assert "Choose a Matching Recovery Review" in output
    assert "newest first" in output
    assert path.name in output
    assert "not-a-token" not in output
    assert _inventory(root) == before
    _launch(root, monkeypatch, [
        "1", "1", "3", str(directory), "1", "APPROVE RECOVERY", "", "b",
    ])
    assert (state_path(root, work) / "recovery").exists()
    assert write_lock_path(root, work).exists()


def test_no_matching_review_folder_preserves_workspace(
    storage_case, monkeypatch, tmp_path, capsys,
):
    root, work = _interrupted(storage_case, monkeypatch)
    directory = _directory(tmp_path)
    before = _inventory(root)
    _launch(root, monkeypatch, ["1", "1", "3", str(directory), "", "b"])
    assert "No Matching Review Found" in capsys.readouterr().out
    assert _inventory(root) == before
