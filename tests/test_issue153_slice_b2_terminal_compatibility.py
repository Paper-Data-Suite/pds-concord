"""#153 B2: qualify real installed Core releases at Concord's header boundary."""

from __future__ import annotations

import importlib.metadata
import importlib.util
import os
import subprocess
import sys

import pytest

import concord.menu_ui as ui

PLAIN = "Concord\nPlan\nActivity: Synthetic\n\n"


def test_installed_release_contract_matches_header_path(
    capsys: pytest.CaptureFixture[str],
) -> None:
    installed = importlib.metadata.version("pds-core")
    contract = importlib.util.find_spec("pds_core.teacher_experience")
    renderer, unavailable = ui._core_header_module()
    assert unavailable is None
    if installed == "0.6.6":
        assert contract is None
        assert renderer is None
    else:
        assert contract is not None
        assert renderer is not None
        assert renderer.__name__ == "pds_core.teacher_ui"
    ui.print_menu_header("Plan", context_line="Activity: Synthetic")
    assert capsys.readouterr().out == PLAIN


@pytest.mark.parametrize(
    ("term", "no_color"),
    (("xterm-256color", None), ("dumb", None), ("xterm-256color", "1")),
)
def test_real_subprocess_redirected_header_is_plain(
    term: str, no_color: str | None
) -> None:
    env = dict(os.environ)
    env["TERM"] = term
    env.pop("NO_COLOR", None)
    if no_color is not None:
        env["NO_COLOR"] = no_color
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from concord.menu_ui import print_menu_header; "
            "print_menu_header('Plan', context_line='Activity: Synthetic')",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    assert result.stdout == PLAIN
    assert result.stderr == ""


@pytest.mark.parametrize("name", ("NO_COLOR", "TERM"))
def test_real_renderer_suppresses_color_on_tty_like_stream(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    import io

    class TtyCapture(io.StringIO):
        def isatty(self) -> bool:
            return True

    stream = TtyCapture()
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setenv(name, "1" if name == "NO_COLOR" else "dumb")
    monkeypatch.setattr(sys, "stdout", stream)
    ui.print_menu_header("Plan", context_line="Activity: Synthetic")
    assert stream.getvalue() == PLAIN


def test_real_renderer_handles_unavailable_tty_handle(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io

    class BrokenTty(io.StringIO):
        def isatty(self) -> bool:
            raise OSError("unavailable")

    stream = BrokenTty()
    monkeypatch.setenv("TERM", "xterm-256color")
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys, "stdout", stream)
    ui.print_menu_header("Plan", context_line="Activity: Synthetic")
    assert stream.getvalue() == PLAIN
