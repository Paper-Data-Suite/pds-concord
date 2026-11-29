"""Authenticate the exact admitted Core 0.6.6 and 0.6.7 releases."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import sys
import zipfile
from email.parser import BytesParser
from pathlib import Path

CORE_DISTRIBUTION_NAME = "pds-core"
CORE_IMPORT_NAME = "pds_core"
EXPECTED_CORE_VERSION = "0.6.6"
EXPECTED_CORE_WHEEL_FILENAME = "pds_core-0.6.6-py3-none-any.whl"
EXPECTED_CORE_WHEEL_SHA256 = (
    "d6d21e426092b0329bcfd69b6fbee44c345edc46794a914d847d5ea73a2b7301"
)


# Keep the historical floor constants above for the frozen 0.6.6 gates.
CORE_RELEASES = {
    EXPECTED_CORE_WHEEL_FILENAME: (EXPECTED_CORE_VERSION, EXPECTED_CORE_WHEEL_SHA256),
    "pds_core-0.6.7-py3-none-any.whl": (
        "0.6.7",
        "f2e6cc3ce38683a9eb574782a6f61369be0f237ed4d19dd3e6a3fd55596dd0dd",
    ),
}


class CoreVerificationError(ValueError):
    """Raised when a Core artifact or installation is not authoritative."""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_core_wheel(path: str | Path) -> str:
    """Authenticate one admitted release; return its verified version."""
    wheel = Path(path)
    release = CORE_RELEASES.get(wheel.name)
    if release is None:
        raise CoreVerificationError(
            f"Expected one of {', '.join(CORE_RELEASES)}, got {wheel.name!r}."
        )
    expected_version, expected_digest = release
    if not wheel.is_file():
        raise CoreVerificationError(f"Core wheel does not exist: {wheel}")
    actual_digest = _sha256(wheel)
    if actual_digest != expected_digest:
        raise CoreVerificationError(
            f"Core wheel SHA-256 mismatch: expected {expected_digest}, "
            f"got {actual_digest}."
        )
    try:
        with zipfile.ZipFile(wheel) as archive:
            corrupt_member = archive.testzip()
            if corrupt_member is not None:
                raise CoreVerificationError(
                    f"Core wheel has a corrupt ZIP member: {corrupt_member}"
                )
            metadata_names = [
                name
                for name in archive.namelist()
                if len(Path(name).parts) == 2
                and Path(name).parts[0].endswith(".dist-info")
                and Path(name).name == "METADATA"
            ]
            if len(metadata_names) != 1:
                raise CoreVerificationError(
                    "Core wheel must contain exactly one top-level METADATA file."
                )
            metadata = BytesParser().parsebytes(archive.read(metadata_names[0]))
    except zipfile.BadZipFile as error:
        raise CoreVerificationError(
            "Core wheel is not a readable ZIP archive."
        ) from error
    if metadata["Name"] != CORE_DISTRIBUTION_NAME:
        raise CoreVerificationError("Core wheel distribution name is not pds-core.")
    if metadata["Version"] != expected_version:
        raise CoreVerificationError(
            f"Core wheel version is not exactly {expected_version}."
        )
    return expected_version


def verify_installed_core(expected_version: str | None = None) -> None:
    """Verify installed identity; a supplied version must match exactly."""
    version = importlib.metadata.version(CORE_DISTRIBUTION_NAME)
    admitted = {release[0] for release in CORE_RELEASES.values()}
    if version not in admitted:
        raise CoreVerificationError(f"Installed pds-core is not admitted: {version}.")
    if expected_version is not None and version != expected_version:
        raise CoreVerificationError(
            f"Installed pds-core must be exactly {expected_version}; found {version}."
        )
    import pds_core

    missing_version = object()
    imported_version = getattr(pds_core, "__version__", missing_version)
    if imported_version is missing_version:
        raise CoreVerificationError("Imported pds_core.__version__ is missing.")
    if not isinstance(imported_version, str):
        raise CoreVerificationError("Imported pds_core.__version__ must be a string.")
    if imported_version != version:
        raise CoreVerificationError(
            "Imported pds_core.__version__ disagrees with installed distribution "
            f"metadata: {imported_version!r} != {version!r}."
        )
    if pds_core.__file__ is None:
        raise CoreVerificationError("pds_core does not resolve to a package file.")
    imported = Path(pds_core.__file__).resolve()
    environment = Path(sys.prefix).resolve()
    if not imported.is_relative_to(environment):
        raise CoreVerificationError(
            f"pds_core is shadowed outside the active environment: {imported}"
        )
    distribution = importlib.metadata.distribution(CORE_DISTRIBUTION_NAME)
    metadata_package = Path(str(distribution.locate_file(CORE_IMPORT_NAME))).resolve()
    if imported.parent != metadata_package:
        raise CoreVerificationError(
            "Installed pds-core metadata and imported pds_core package disagree."
        )


def verify_installed_wheel(path: str | Path) -> str:
    """Authenticate the artifact and compare its package files to the install."""
    wheel = Path(path)
    expected_version = verify_core_wheel(wheel)
    verify_installed_core(expected_version)
    distribution = importlib.metadata.distribution(CORE_DISTRIBUTION_NAME)
    count = 0
    with zipfile.ZipFile(wheel) as archive:
        for member in archive.infolist():
            if member.is_dir() or not member.filename.startswith(
                ("pds_core/", "paper_data_suite/")
            ):
                continue
            installed = Path(str(distribution.locate_file(member.filename)))
            if (
                not installed.is_file()
                or installed.read_bytes() != archive.read(member)
            ):
                raise CoreVerificationError(
                    f"Installed Core package file differs from wheel: {member.filename}"
                )
            count += 1
    if count == 0:
        raise CoreVerificationError("No Core package files were verified.")
    print(f"Verified Core {expected_version}: {count} installed package files.")
    return expected_version


def main() -> int:
    """Run artifact verification or installed-distribution verification."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", nargs="?", type=Path)
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    if args.wheel is None and not args.installed:
        parser.error("provide a wheel path, --installed, or both")
    if args.wheel is not None and args.installed:
        verify_installed_wheel(args.wheel)
    elif args.wheel is not None:
        verify_core_wheel(args.wheel)
    elif args.installed:
        verify_installed_core()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
