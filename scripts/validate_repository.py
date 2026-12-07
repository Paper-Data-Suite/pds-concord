"""Run the principal local checks mirrored by continuous integration."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
STATIC_CACHE_ROOT_ENV = "PDS_CONCORD_VALIDATION_CACHE_ROOT"


@dataclass(frozen=True, slots=True)
class PhaseTiming:
    """Elapsed time for one repository-validation phase."""

    phase: str
    elapsed_seconds: float


def _run(
    command: list[str],
    *,
    phase: str,
    timings: list[PhaseTiming],
    cwd: Path = ROOT,
    env: dict[str, str] | None = None,
) -> None:
    """Run one validation command and record elapsed time even on failure."""
    print("+", subprocess.list2cmdline(command), flush=True)
    started = perf_counter()
    try:
        subprocess.run(
            command,
            cwd=cwd,
            check=True,
            env=(
                env
                if env is not None
                else {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            ),
        )
    finally:
        elapsed = perf_counter() - started
        timings.append(PhaseTiming(phase=phase, elapsed_seconds=elapsed))
        print(f"TIMING {phase}: {elapsed:.3f}s", flush=True)


def _copy_build_source(
    source_root: Path,
    destination: Path,
    *,
    timings: list[PhaseTiming],
) -> None:
    """Copy the clean build source while recording its standalone cost."""
    started = perf_counter()
    try:
        shutil.copytree(
            source_root,
            destination,
            ignore=shutil.ignore_patterns(
                ".git",
                ".venv",
                "build",
                "dist",
                "*.egg-info",
                "__pycache__",
                ".pytest_cache",
                ".mypy_cache",
                ".ruff_cache",
            ),
        )
    finally:
        elapsed = perf_counter() - started
        timings.append(
            PhaseTiming(
                phase="source tree copy",
                elapsed_seconds=elapsed,
            )
        )
        print(f"TIMING source tree copy: {elapsed:.3f}s", flush=True)


def _print_timing_summary(
    timings: list[PhaseTiming],
    total_seconds: float,
) -> None:
    """Print stable diagnostic timing output for completed validation phases."""
    print("", flush=True)
    print("Validation timing summary:", flush=True)
    for timing in timings:
        print(f"  {timing.phase}: {timing.elapsed_seconds:.3f}s", flush=True)
    print(f"  TOTAL: {total_seconds:.3f}s", flush=True)


def _static_cache_directories(
    temp: Path,
    *,
    reuse_static_caches: bool,
) -> tuple[Path, Path]:
    """Resolve disposable or opt-in persistent Ruff and Mypy cache directories."""
    if not reuse_static_caches:
        return temp / "ruff-cache", temp / "mypy-cache"

    configured = os.environ.get(STATIC_CACHE_ROOT_ENV)
    cache_root = (
        Path(configured).expanduser()
        if configured
        else Path(tempfile.gettempdir()) / "pds-concord-validation-cache"
    ).resolve()
    repository_root = ROOT.resolve()
    if cache_root == repository_root or cache_root.is_relative_to(repository_root):
        raise RuntimeError(
            f"{STATIC_CACHE_ROOT_ENV} must resolve outside the repository."
        )

    ruff_cache = cache_root / "ruff"
    mypy_cache = cache_root / "mypy"
    ruff_cache.mkdir(parents=True, exist_ok=True)
    mypy_cache.mkdir(parents=True, exist_ok=True)
    print(f"Reusing static-analysis caches from {cache_root}", flush=True)
    return ruff_cache, mypy_cache


def validate(
    core_wheel: Path,
    *,
    allow_dirty: bool,
    reuse_static_caches: bool = False,
    legacy_core_wheel: Path | None = None,
) -> None:
    """Run tests, static checks, builds, package checks, and smoke validation."""
    core_wheel = core_wheel.resolve()
    legacy_filename = "pds_core-0.6.6-py3-none-any.whl"
    if legacy_core_wheel is None:
        if core_wheel.name != legacy_filename:
            raise ValueError("Modern validation requires --legacy-core-wheel.")
        legacy_core_wheel = core_wheel
    legacy_core_wheel = legacy_core_wheel.resolve()
    if legacy_core_wheel.name != legacy_filename:
        raise ValueError("Historical smoke gates require the exact Core 0.6.6 wheel.")
    python = sys.executable
    timings: list[PhaseTiming] = []
    validation_started = perf_counter()
    try:
        _run(
            [python, "scripts/verify_core_wheel.py", str(core_wheel), "--installed"],
            phase="Core wheel verification",
            timings=timings,
        )
        _run(
            [python, "scripts/verify_core_wheel.py", str(legacy_core_wheel)],
            phase="Historical Core 0.6.6 wheel verification",
            timings=timings,
        )
        _run(
            [python, "scripts/verify_core_grouping_fixtures.py"],
            phase="Core grouping fixtures",
            timings=timings,
        )
        _run(
            [python, "-m", "pip", "check"],
            phase="pip check",
            timings=timings,
        )
        with tempfile.TemporaryDirectory(prefix="pds-concord-validation-") as raw_temp:
            temp = Path(raw_temp)
            ruff_cache, mypy_cache = _static_cache_directories(
                temp,
                reuse_static_caches=reuse_static_caches,
            )
            env = {
                **os.environ,
                "TMP": str(temp),
                "TEMP": str(temp),
                "PDS_CORE_WHEEL": str(core_wheel.resolve()),
                "PYTHONDONTWRITEBYTECODE": "1",
                "RUFF_CACHE_DIR": str(ruff_cache),
                "MYPY_CACHE_DIR": str(mypy_cache),
            }

            dist = temp / "dist"
            source = temp / "source"
            _copy_build_source(ROOT, source, timings=timings)

            _run(
                [python, "-m", "build", "--outdir", str(dist)],
                phase="package build",
                timings=timings,
                cwd=source,
            )
            artifacts = sorted(dist.iterdir())
            wheels = list(dist.glob("*.whl"))
            if len(wheels) != 1:
                raise RuntimeError("Expected exactly one built Concord wheel.")
            env["PDS_CONCORD_TEST_WHEEL"] = str(wheels[0].resolve())

            commands = (
                (
                    "pytest",
                    [
                        python,
                        "-m",
                        "pytest",
                        "--basetemp",
                        str(temp / "pytest"),
                        "-o",
                        f"cache_dir={temp / 'pytest-cache'}",
                        "--durations=25",
                    ],
                ),
                ("Ruff", [python, "-m", "ruff", "check", "."]),
                ("Mypy", [python, "-m", "mypy"]),
                (
                    "documentation validation",
                    [python, "scripts/check_documentation.py"],
                ),
                (
                    "release compatibility",
                    [python, "scripts/verify_release_compatibility.py"],
                ),
            )
            for phase, command in commands:
                _run(
                    command,
                    phase=phase,
                    timings=timings,
                    cwd=ROOT,
                    env=env,
                )

            _run(
                [python, "-m", "twine", "check", *map(str, artifacts)],
                phase="Twine",
                timings=timings,
            )

            wheel = str(wheels[0])
            # Existing installed smoke contracts intentionally pin Core 0.6.6.
            core = str(legacy_core_wheel)
            _run(
                [
                    python,
                    "scripts/smoke_test_issue153_teacher_experience_wheel.py",
                    wheel,
                    str(core_wheel),
                ],
                phase="installed-wheel smoke: #153 teacher experience",
                timings=timings,
            )
            # Keep the complete source validator and existing smoke gates.
            # #155 runs the same connected witness outside the source tree.
            issue155_output = Path(
                os.environ.get("PDS_ISSUE155_OUTPUT", str(temp / "issue155-installed"))
            )
            _run(
                [
                    python,
                    "scripts/run_issue155_installed.py",
                    "--core-wheel",
                    str(core_wheel),
                    "--concord-wheel",
                    wheel,
                    "--output",
                    str(issue155_output),
                ],
                phase="installed-wheel qualification: #155 connected witnesses",
                timings=timings,
            )
            _run(
                [python, "scripts/check_package.py", wheel],
                phase="package content",
                timings=timings,
            )
            _run(
                [python, "scripts/verify_release_artifacts.py", str(dist)],
                phase="release artifacts",
                timings=timings,
            )
            _run(
                [python, "scripts/smoke_test_wheel.py", wheel, core],
                phase="installed-wheel smoke: base",
                timings=timings,
            )
            _run(
                [python, "scripts/smoke_test_feature_wheels.py", wheel, core],
                phase="installed-wheel smoke: shared feature scenarios",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_issue113_relationships_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #113 starter relationships",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_rendered_output_opening_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #101 rendered output opening",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_returned_artifact_evidence_opening_wheel.py",
                    wheel,
                    core,
                ],
                phase=(
                    "installed-wheel smoke: issue #105 returned Artifact "
                    "evidence opening"
                ),
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_artifact_attribution_batch_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #106 Artifact attribution batching",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_routine_artifact_review_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #107 routine Artifact Review",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_routine_artifact_scoring_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #108 routine Artifact scoring",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_generated_path_safety_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #124 generated path safety",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_activity_score_analysis_wheel.py",
                    wheel,
                    core,
                ],
                phase=("installed-wheel smoke: issue #123 Activity Score Analysis"),
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_student_feedback_distribution_wheel.py",
                    wheel,
                    core,
                ],
                phase=(
                    "installed-wheel smoke: issue #114 student feedback distribution"
                ),
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_routing_review_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: issue #109 teacher Routing Review",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_packet_generation_rendering_wheel.py",
                    wheel,
                    core,
                ],
                phase=("installed-wheel smoke: issue #110 Packet generation rendering"),
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_attention_provider_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: module operations",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_issue150_reuse_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: #150 independent lesson reuse",
                timings=timings,
            )
            _run(
                [
                    python,
                    "scripts/smoke_test_issue148_teacher_attribution_wheel.py",
                    wheel,
                    core,
                ],
                phase="installed-wheel smoke: #148 teacher attribution",
                timings=timings,
            )

        # The published v0.3.2/Core 0.6.5 acceptance stays frozen as
        # historical evidence. Qualify the new candidate in a separate lane.
        with tempfile.TemporaryDirectory(
            prefix="pds-concord-issue136-core066-"
        ) as issue136_work:
            _run(
                [
                    python,
                    "scripts/run_issue136_installed_acceptance.py",
                    "--repository",
                    str(ROOT),
                    "--work",
                    issue136_work,
                    "--core-wheel",
                    str(legacy_core_wheel),
                ],
                phase="installed-wheel smoke: issue #136 Core 0.6.6 reader contract",
                timings=timings,
            )

        _run(
            ["git", "diff", "--check"],
            phase="git diff check",
            timings=timings,
        )
        if not allow_dirty:
            result = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=ROOT,
                check=True,
                capture_output=True,
                text=True,
            )
            if result.stdout:
                raise RuntimeError(
                    "Repository validation left or found working-tree residue."
                )
    finally:
        _print_timing_summary(
            timings,
            perf_counter() - validation_started,
        )


def main() -> int:
    """Parse arguments and validate the repository."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-wheel", required=True, type=Path)
    parser.add_argument(
        "--legacy-core-wheel",
        type=Path,
        help="Exact Core 0.6.6 wheel for historical smokes when using Core 0.6.7.",
    )
    parser.add_argument("--allow-dirty", action="store_true")
    parser.add_argument(
        "--reuse-static-caches",
        action="store_true",
        help=(
            "Reuse Ruff and Mypy caches outside the repository. "
            "This affects speed only and does not change qualification coverage."
        ),
    )
    args = parser.parse_args()
    validate(
        args.core_wheel,
        allow_dirty=args.allow_dirty,
        reuse_static_caches=args.reuse_static_caches,
        legacy_core_wheel=args.legacy_core_wheel,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
