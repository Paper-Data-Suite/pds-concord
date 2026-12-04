"""Run the initial #155 qualification with a bounded process lifetime."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "-ra",
                "tests/test_issue155_slice_a_inventory.py",
                "tests/test_issue155_slice_a_harness.py",
                "tests/test_issue155_slice_a_contracts.py",
                "--durations=10",
            ],
            cwd=ROOT,
            timeout=180,
            check=False,
        )
    except subprocess.TimeoutExpired:
        print("Slice A witness exceeded the 180-second process limit.", file=sys.stderr)
        return 1
    if result.returncode == 0:
        print("CONCORD #155 SLICE A FOUNDATION PASSED.")
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
