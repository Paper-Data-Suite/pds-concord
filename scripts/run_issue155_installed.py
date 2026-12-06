"""Run #155 witnesses using only authenticated Core and noneditable Concord wheels."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import venv
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from time import perf_counter
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
CASES = (
    "test_issue155_slice_a_harness.py",
    "test_issue155_slice_b1_creation_reuse.py",
    "test_issue155_slice_d1a_standards_readers.py",
    "test_issue155_slice_d2a_score_modes.py",
    "test_issue155_slice_d2b_score_guards.py",
    "test_issue155_slice_f1a_process_restart.py",
    "test_issue155_slice_f1b_routing_recovery.py",
    "test_issue155_slice_f2_notes_score_boundary.py",
)
HELPERS = (
    "issue140_slice2_fixtures.py",
    "issue155_harness.py",
    "issue155_collection.py",
    "issue155_review.py",
    "issue155_scoring.py",
    "issue155_publication.py",
    "issue155_publication_lifecycle.py",
    "test_issue132_zxing3_scan.py",
)
EXPECTED_CASES = 29
TIMEOUT = 3600

# The child imports and verifies package origins before adding the copied
# test directory via pytest's normal collection mechanism. No package
# source directory is copied into the witness working directory.
CHILD = """
import importlib.metadata as md
import json
import sys
import zipfile
from pathlib import Path

import concord
import pds_core
import pytest

root = Path.cwd().resolve()
prefix = Path(sys.prefix).resolve()
assert sys.prefix != sys.base_prefix
origins = {}
for name, module, package, wheel in (
    ("pds-concord", concord, "concord", Path(sys.argv[1])),
    ("pds-core", pds_core, "pds_core", Path(sys.argv[2])),
):
    dist = md.distribution(name)
    origin = Path(module.__file__).resolve(strict=True)
    assert origin.is_relative_to(prefix)
    assert origin.parent == Path(dist.locate_file(package)).resolve()
    assert module.__version__ == dist.version
    assert dist.version == wheel.name.split("-")[1]
    direct = json.loads(dist.read_text("direct_url.json") or "{}")
    assert not direct.get("dir_info", {}).get("editable", False)
    count = 0
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.startswith(package + "/"):
                continue
            installed = Path(dist.locate_file(member.filename)).resolve(strict=True)
            assert installed.is_relative_to(prefix)
            assert installed.read_bytes() == archive.read(member)
            count += 1
    assert count > 0
    origins[name] = {
        "version": dist.version, "origin": str(origin), "verified_files": count,
    }
(root / "origins.json").write_text(json.dumps(origins, indent=2), encoding="utf-8")
status = pytest.main(sys.argv[3:])
for key, module in tuple(sys.modules.items()):
    if key.split(".")[0] in ("concord", "pds_core"):
        origin = getattr(module, "__file__", None)
        if origin is not None:
            assert Path(origin).resolve().is_relative_to(prefix), key
raise SystemExit(status)
"""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.check_output(
        ["git", *args], cwd=ROOT, text=True,
    ).strip()


def run(
    command: list[str], phase: str, *, cwd: Path, env: dict[str, str],
    logs: Path, receipt: dict[str, Any],
) -> None:
    print(f"#155 installed: {phase}", flush=True)
    start = perf_counter()
    path = logs / f"{phase}.log"
    status = "FAIL"
    try:
        with path.open("w", encoding="utf-8") as log:
            subprocess.run(
                command, cwd=cwd, env=env, stdout=log,
                stderr=subprocess.STDOUT, check=True, timeout=TIMEOUT,
            )
        status = "PASS"
    finally:
        receipt["phases"][phase] = {
            "status": status, "seconds": round(perf_counter() - start, 3),
            "log": path.name,
        }
        print(f"#155 installed: {phase}: {status}", flush=True)
        if status != "PASS":
            print(path.read_text(encoding="utf-8", errors="replace")[-12000:])


def summarize_junit(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    cases = []
    for element in ET.parse(path).iter("testcase"):
        status = "PASS"
        for tag, disposition in (
            ("failure", "FAIL"), ("error", "FAIL"), ("skipped", "NOT_RUN"),
        ):
            if element.find(tag) is not None:
                status = disposition
                break
        cases.append({
            "id": f"{element.get('classname')}::{element.get('name')}",
            "status": status, "seconds": element.get("time", ""),
        })
    return cases


def qualify(
    core_wheel: Path, output: Path, concord_wheel: Path | None,
) -> None:
    output = output.resolve()
    if output.is_relative_to(ROOT.resolve()) or output.exists():
        raise ValueError("Use a new evidence directory outside the repository.")
    if git("status", "--porcelain", "--untracked-files=all"):
        raise ValueError("The candidate working tree must be clean.")
    core_wheel = core_wheel.resolve(strict=True)
    if concord_wheel is not None:
        concord_wheel = concord_wheel.resolve(strict=True)
    output.mkdir(parents=True)
    logs = output / "receipts"
    logs.mkdir()
    work = output / "witness"
    work.mkdir()
    environment = output / "venv"
    profile = output / "profile"
    env = dict(os.environ)
    for name in (
        "PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "VIRTUAL_ENV",
        "PDS_CONCORD_TEST_WHEEL", "PYTEST_ADDOPTS", "PYTEST_PLUGINS",
    ):
        env.pop(name, None)
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        env[name] = str(profile)
    env.update({
        "PDS_WORKSPACE_ROOT": str(output / "unused-workspace"),
        "PDS_CORE_WHEEL": str(core_wheel),
        "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8", "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1", "NO_COLOR": "1",
    })
    receipt: dict[str, Any] = {
        "schema": "concord.issue155.installed/1",
        "commit": git("rev-parse", "HEAD"), "tree": git("rev-parse", "HEAD^{tree}"),
        "pr_head": os.environ.get("PDS_ISSUE155_PR_HEAD") or None,
        "python": sys.version, "platform": platform.platform(),
        "machine": platform.machine(), "status": "FAIL", "phases": {},
        "wheels": {}, "test_sources": {}, "cases": [],
    }
    junit = logs / "junit.xml"
    try:
        verifier = ROOT / "scripts" / "verify_core_wheel.py"
        run(
            [sys.executable, str(verifier), str(core_wheel)], "authenticate-core",
            cwd=work, env=env, logs=logs, receipt=receipt,
        )
        if concord_wheel is None:
            source = output / "candidate-source"
            archive = output / "candidate.zip"
            subprocess.run(
                ["git", "archive", "--format=zip", f"--output={archive}", "HEAD"],
                cwd=ROOT, check=True, timeout=120,
            )
            with zipfile.ZipFile(archive) as zipped:
                zipped.extractall(source)
            dist = output / "dist"
            run(
                [sys.executable, "-m", "build", "--wheel", "--outdir", str(dist)],
                "build-concord", cwd=source, env=env, logs=logs, receipt=receipt,
            )
            (concord_wheel,) = dist.glob("pds_concord-*.whl")
        receipt["wheels"] = {
            path.name: sha256(path) for path in (core_wheel, concord_wheel)
        }
        tests = work / "tests"
        tests.mkdir()
        for name in (*CASES, *HELPERS):
            source_file = ROOT / "tests" / name
            shutil.copy2(source_file, tests / name)
            receipt["test_sources"][name] = sha256(tests / name)
        venv.EnvBuilder(with_pip=True).create(environment)
        python = (
            environment / "Scripts" / "python.exe" if os.name == "nt"
            else environment / "bin" / "python"
        )
        run(
            [str(python), "-m", "pip", "install", str(core_wheel),
             str(concord_wheel), "pytest", "packaging"],
            "install-wheels", cwd=work, env=env, logs=logs, receipt=receipt,
        )
        run(
            [str(python), "-m", "pip", "check"], "pip-check",
            cwd=work, env=env, logs=logs, receipt=receipt,
        )
        run(
            [str(python), "-I", str(verifier), str(core_wheel), "--installed"],
            "verify-installed-core", cwd=work, env=env, logs=logs, receipt=receipt,
        )
        run(
            [str(python), "-I", "-c", CHILD, str(concord_wheel), str(core_wheel),
             "-q", "-ra", "--durations=25", "-o", f"cache_dir={output / 'cache'}",
             "--basetemp", str(output / "pytest"), f"--junitxml={junit}",
             *(str(tests / name) for name in CASES)],
            "installed-witnesses", cwd=work, env=env, logs=logs, receipt=receipt,
        )
        cases = summarize_junit(junit)
        assert len(cases) == EXPECTED_CASES
        assert len({case["id"] for case in cases}) == EXPECTED_CASES
        assert all(case["status"] == "PASS" for case in cases)
        assert not git("status", "--porcelain", "--untracked-files=all")
        receipt["status"] = "PASS"
    finally:
        receipt["cases"] = summarize_junit(junit)
        origins = work / "origins.json"
        if origins.exists():
            receipt["installed"] = json.loads(origins.read_text(encoding="utf-8"))
        (logs / "receipt.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8",
        )
        print(f"#155 installed receipt: {logs / 'receipt.json'}", flush=True)
    print(f"#155 INSTALLED QUALIFICATION PASSED: {EXPECTED_CASES} cases", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-wheel", required=True, type=Path)
    parser.add_argument("--concord-wheel", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    qualify(args.core_wheel, args.output, args.concord_wheel)


if __name__ == "__main__":
    main()
