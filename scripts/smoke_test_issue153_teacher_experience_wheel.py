"""Isolated installed-wheel teacher header and Notes smoke for #153."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
import textwrap
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def smoke(concord_wheel: Path, core_wheel: Path) -> None:
    """Use only candidate/released wheels and a synthetic external workspace."""
    concord_wheel = concord_wheel.resolve(strict=True)
    core_wheel = core_wheel.resolve(strict=True)
    verifier = ROOT / "scripts" / "verify_core_wheel.py"
    subprocess.run([sys.executable, str(verifier), str(core_wheel)], check=True)
    with tempfile.TemporaryDirectory(prefix="concord153-installed-") as raw:
        work = Path(raw).resolve()
        environment = work / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = (
            environment / "Scripts" / "python.exe"
            if os.name == "nt"
            else environment / "bin" / "python"
        )
        env = dict(os.environ)
        for name in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
            env.pop(name, None)
        env.update(
            {
                "PYTHONNOUSERSITE": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                "PDS_WORKSPACE_ROOT": str(work / "workspace"),
                "APPDATA": str(work / "config"),
                "XDG_CONFIG_HOME": str(work / "config"),
                "HOME": str(work / "home"),
                "USERPROFILE": str(work / "home"),
            }
        )
        commands = (
            [
                str(python),
                "-m",
                "pip",
                "install",
                str(core_wheel),
                str(concord_wheel),
            ],
            [str(python), "-m", "pip", "check"],
            [str(python), "-I", str(verifier), str(core_wheel), "--installed"],
            [str(python), "-I", "-c", _stage(), str(ROOT)],
        )
        for command in commands:
            subprocess.run(command, cwd=work, env=env, check=True)


def _stage() -> str:
    """Installed-only smoke; inject caller input, never Core services."""
    return textwrap.dedent(
        """
        import io
        import os
        import sys
        from contextlib import redirect_stdout
        from datetime import datetime, timezone
        from importlib import metadata
        from importlib.util import find_spec
        from pathlib import Path
        from unittest.mock import patch

        import concord
        import pds_core
        from pds_core.class_metadata import (
            create_class_metadata, write_class_metadata_for_class,
        )
        from pds_core.workspace import ensure_workspace_root
        from concord import menu, menu_activity, menu_notes, menu_ui
        from concord.menu_context import MenuSessionContext
        from concord.workflows import (
            CreateActivityContextRequest, WorkflowActor,
            create_activity_context, show_activity,
        )

        repo = Path(sys.argv[1]).resolve()
        for module, name in ((concord, "pds-concord"), (pds_core, "pds-core")):
            origin = Path(module.__file__).resolve()
            assert origin.is_relative_to(Path(sys.prefix).resolve())
            assert not origin.is_relative_to(repo)
            assert module.__version__ == metadata.version(name)
        installed = metadata.version("pds-core")
        assert installed in ("0.6.6", "0.6.7")

        capture = io.StringIO()
        with redirect_stdout(capture):
            menu_ui.print_menu_header("Plan", context_line="Activity: Synthetic")
        assert capture.getvalue() == "Concord\\nPlan\\nActivity: Synthetic\\n\\n"

        # Explicit synthetic interactive caller. The actual Core parser,
        # menu controller, workspace and records are not patched.
        with patch.object(menu_notes, "_interactive", return_value=True):
            if installed == "0.6.6":
                assert find_spec("pds_core.teacher_experience") is None
                assert menu_notes.notes_boundary() is None
                print("QUALIFIED: #153 installed pre-contract fallback")
                raise SystemExit(0)

            from pds_core.notes_storage import list_notes
            root = ensure_workspace_root(Path(os.environ["PDS_WORKSPACE_ROOT"]))
            write_class_metadata_for_class(
                root,
                create_class_metadata(
                    "class-1", "2026-2027",
                    created_at=datetime(2026, 9, 21, tzinfo=timezone.utc),
                ),
            )
            actor = WorkflowActor(actor_id="teacher-smoke")
            create_activity_context(
                CreateActivityContextRequest(
                    class_id="class-1", activity_id="activity-1",
                    title="Synthetic lesson", activity_type="project",
                    scoring_orientation="evidence_only",
                    session_id="session-1", actor=actor,
                ),
                workspace_root=root,
            )
            activity = show_activity("class-1", "activity-1").summary
            state = MenuSessionContext(actor=actor)
            with patch(
                "builtins.input",
                side_effect=(
                    ":notes", "1", "1", "y", "wheel idea", ":save", "b", "", "b",
                ),
            ):
                menu_activity.launch_activity_context_menu(activity, state)
            records = list_notes(root)
            assert len(records) == 1 and records[0].text == "wheel idea"
            assert records[0].context.class_id == "class-1"
            assert records[0].context.work_id == "activity-1"
            assert show_activity("class-1", "activity-1").summary == activity
            assert state.actor is None
            with patch(
                "builtins.input",
                side_effect=(":notes", "1", "1", "discard", ":cancel", "b"),
            ):
                assert menu._main_menu_once(state)
            assert list_notes(root) == records
            print("QUALIFIED: #153 installed Core 0.6.7 Notes round trip")
        """
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("concord_wheel", type=Path)
    parser.add_argument("core_wheel", type=Path)
    args = parser.parse_args()
    smoke(args.concord_wheel, args.core_wheel)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
