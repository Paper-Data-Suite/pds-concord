"""Authenticate and observe the historical published Concord v0.3.4 wheel."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHA = "35fbebf4338420c83047f0cb4a09d06b22bb493abf4d67e6082e59ae4fc35b23"
CORE_SHA = "d6d21e426092b0329bcfd69b6fbee44c345edc46794a914d847d5ea73a2b7301"
PROBE = """
import importlib.metadata as md
import json
import sys
import zipfile
from pathlib import Path
from importlib.util import find_spec
import concord
import pds_core

results = {}
for name, module, package, expected, wheel in (
    ("pds-concord", concord, "concord", "0.3.4", Path(sys.argv[1])),
    ("pds-core", pds_core, "pds_core", "0.6.6", Path(sys.argv[2])),
):
    dist = md.distribution(name)
    origin = Path(module.__file__).resolve()
    assert origin.is_relative_to(Path(sys.prefix).resolve())
    assert dist.version == module.__version__ == expected
    count = 0
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.startswith(package + "/"):
                continue
            installed = Path(dist.locate_file(member.filename)).resolve()
            assert installed.is_relative_to(Path(sys.prefix).resolve())
            assert installed.read_bytes() == archive.read(member)
            count += 1
    assert count > 0
    results[name] = {"version": expected, "origin": str(origin), "files": count}
assert find_spec("pds_core.teacher_experience") is None
print(json.dumps(results))
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-wheel", required=True, type=Path)
    parser.add_argument("--published-wheel", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    core = args.core_wheel.resolve(strict=True)
    published = args.published_wheel.resolve(strict=True)
    output = args.output.resolve()
    assert not output.is_relative_to(ROOT.resolve()) and not output.exists()
    assert core.name == "pds_core-0.6.6-py3-none-any.whl"
    assert published.name == "pds_concord-0.3.4-py3-none-any.whl"
    assert hashlib.sha256(core.read_bytes()).hexdigest() == CORE_SHA
    assert hashlib.sha256(published.read_bytes()).hexdigest() == SHA
    output.mkdir(parents=True)
    receipt = {
        "scope": "published v0.3.4 historical reference only",
        "published_commit": "68ddd804d2733fa900ee396ac7a2ba6bd98aa819",
        "concord_sha256": SHA, "core_sha256": CORE_SHA,
        "python": sys.version, "status": "FAIL",
    }
    env = dict(os.environ)
    for name in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "VIRTUAL_ENV"):
        env.pop(name, None)
    for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        env[name] = str(output / "profile")
    env.update({
        "PDS_WORKSPACE_ROOT": str(output / "unused-workspace"),
        "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1",
    })
    try:
        environment = output / "venv"
        venv.EnvBuilder(with_pip=True).create(environment)
        python = environment / (
            "Scripts/python.exe" if os.name == "nt" else "bin/python"
        )
        for command in (
            [str(python), "-m", "pip", "install", str(core), str(published)],
            [str(python), "-m", "pip", "check"],
        ):
            subprocess.run(command, cwd=output, env=env, check=True, timeout=600)
        result = subprocess.check_output(
            [str(python), "-I", "-c", PROBE, str(published), str(core)],
            cwd=output, env=env, text=True, timeout=120,
        )
        receipt["installed"] = json.loads(result)
        menu = subprocess.run(
            [str(python), "-I", "-m", "concord"],
            input="q\n", encoding="utf-8", capture_output=True,
            cwd=output, env=env, check=True, timeout=120,
        )
        assert "1. Activity Management" in menu.stdout
        assert "2. Open an Activity" in menu.stdout
        assert "Q. Quit" in menu.stdout
        assert ":notes. Notes & Tasks" not in menu.stdout
        assert not (output / "unused-workspace").exists()
        receipt["menu"] = "root menu and clean Quit; no workspace initialization"
        receipt["status"] = "PASS"
    finally:
        (output / "reference-receipt.json").write_text(
            json.dumps(receipt, indent=2) + "\n", encoding="utf-8",
        )
    print("#155 HISTORICAL PUBLISHED REFERENCE PASSED")


if __name__ == "__main__":
    main()
