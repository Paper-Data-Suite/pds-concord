from __future__ import annotations

import os
from pathlib import Path

import pds_core
import pytest

from scripts.verify_core_wheel import (
    CORE_RELEASES,
    EXPECTED_CORE_WHEEL_FILENAME,
    CoreVerificationError,
    verify_core_wheel,
    verify_installed_core,
    verify_installed_wheel,
)


def test_installed_core_identity() -> None:
    verify_installed_core()


def test_installed_core_version_agreement_is_accepted() -> None:
    assert isinstance(pds_core.__version__, str)
    verify_installed_core()


def test_imported_core_version_mismatch_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(pds_core, "__version__", "0.6.0")
    with pytest.raises(CoreVerificationError, match="disagrees with installed"):
        verify_installed_core()


@pytest.mark.parametrize("invalid_version", [None, 600])
def test_imported_core_non_string_version_is_rejected(
    monkeypatch: pytest.MonkeyPatch, invalid_version: object
) -> None:
    monkeypatch.setattr(pds_core, "__version__", invalid_version)
    with pytest.raises(CoreVerificationError, match="must be a string"):
        verify_installed_core()


def test_imported_core_missing_version_is_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(pds_core, "__version__")
    with pytest.raises(CoreVerificationError, match="is missing"):
        verify_installed_core()


def test_official_core_wheel_authentication_when_supplied() -> None:
    raw_path = os.environ.get("PDS_CORE_WHEEL")
    if raw_path is None:
        pytest.skip("PDS_CORE_WHEEL is supplied by release validation and CI")
    verified = verify_core_wheel(Path(raw_path))
    assert verified == verify_installed_wheel(Path(raw_path))


def test_verifier_rejects_wrong_filename(tmp_path: Path) -> None:
    wrong = tmp_path / "rebuilt.whl"
    wrong.write_bytes(b"not a wheel")
    with pytest.raises(CoreVerificationError, match=EXPECTED_CORE_WHEEL_FILENAME):
        verify_core_wheel(wrong)


@pytest.mark.parametrize("filename", tuple(CORE_RELEASES))
def test_admitted_release_rejects_wrong_digest(tmp_path: Path, filename: str) -> None:
    wheel = tmp_path / filename
    wheel.write_bytes(b"not the official release")
    with pytest.raises(CoreVerificationError, match="SHA-256 mismatch"):
        verify_core_wheel(wheel)


def test_wrong_installed_release_is_not_accepted() -> None:
    other = "0.6.7" if pds_core.__version__ == "0.6.6" else "0.6.6"
    with pytest.raises(CoreVerificationError, match="must be exactly"):
        verify_installed_core(other)


def test_modern_release_has_exact_independent_pin() -> None:
    assert CORE_RELEASES["pds_core-0.6.7-py3-none-any.whl"] == (
        "0.6.7",
        "f2e6cc3ce38683a9eb574782a6f61369be0f237ed4d19dd3e6a3fd55596dd0dd",
    )
