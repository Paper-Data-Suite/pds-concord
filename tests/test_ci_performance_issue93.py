from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"


def _matrix_rows() -> list[tuple[str, str, str, str]]:
    text = WORKFLOW.read_text(encoding="utf-8")
    rows = re.findall(
        r"^          - os: (\S+)\n"
        r'            python: "([^"]+)"\n'
        r'            core: "([^"]+)"\n'
        r"            complete: (true|false)$",
        text,
        flags=re.MULTILINE,
    )
    assert len(rows) == text.count("          - os: ")
    return rows


def test_ci_retains_all_supported_os_python_cells() -> None:
    rows = _matrix_rows()
    expected = {
        (os_name, python, core)
        for os_name in ("ubuntu-latest", "windows-latest")
        for python in ("3.11", "3.12", "3.13", "3.14")
        for core in ("0.6.6", "0.6.7")
    }
    assert len(rows) == len(expected) == 16
    assert {(os_name, python, core) for os_name, python, core, _ in rows} == expected


def test_ci_complete_qualification_spans_os_and_python_range() -> None:
    rows = _matrix_rows()
    complete = {
        (os_name, python, core)
        for os_name, python, core, mode in rows
        if mode == "true"
    }
    assert complete == {
        (os_name, python, core)
        for os_name, python in (
            ("ubuntu-latest", "3.11"),
            ("windows-latest", "3.14"),
        )
        for core in ("0.6.6", "0.6.7")
    }
    assert sum(mode == "true" for _, _, _, mode in rows) == 4
    assert sum(mode == "false" for _, _, _, mode in rows) == 12


def test_ci_compatibility_cells_keep_runtime_pytest_and_hygiene() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "Run compatibility validation" in text
    assert "matrix.complete == false" in text
    assert "python scripts/verify_core_wheel.py --installed" in text
    assert "python -m pip check" in text
    assert 'python -c "import concord"' in text
    assert "python -m pytest" in text
    assert "--durations=25" in text
    assert "git diff --check" in text
    assert "git status --porcelain --untracked-files=all" in text


def test_ci_complete_cells_delegate_to_authoritative_validator() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "Run complete repository qualification" in text
    assert "matrix.complete == true" in text
    assert "python scripts/validate_repository.py" in text
    assert '--core-wheel "$env:PDS_CORE_WHEEL"' in text
    assert '--legacy-core-wheel "$env:PDS_LEGACY_CORE_WHEEL"' in text

    for duplicated_command in (
        "python -m ruff check .",
        "python -m mypy",
        "python -m build --outdir",
        "python -m twine check",
        "scripts/smoke_test_wheel.py",
        "scripts/smoke_test_activity_copying_wheel.py",
    ):
        assert duplicated_command not in text
