"""Synthetic qualification primitives; not a production input or storage adapter."""

from __future__ import annotations

import hashlib
import io
from collections.abc import Callable, Mapping, Sequence
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch


class QualificationFailure(AssertionError):
    """A required synthetic witness was not observed."""


@dataclass(frozen=True)
class PromptStep:
    """One exact prompt, meaningful screen anchors, and synthetic response."""

    name: str
    prompt: str
    answer: str
    requires: tuple[str, ...]
    forbids: tuple[str, ...] = ()


@dataclass(frozen=True)
class SessionReceipt:
    steps: tuple[str, ...]
    exit_code: int


def run_menu(
    entry: Callable[[], int], steps: Sequence[PromptStep]
) -> SessionReceipt:
    """Exercise real synchronous menu code; substitute only console input.

    The driver never guesses choices or supplies EOF/defaults on exhaustion.
    A prompt failure remains fatal even if application code catches it.
    Run the enclosing test in a process with an external timeout.
    """
    if not steps or len({step.name for step in steps}) != len(steps):
        raise QualificationFailure("Expected unique, nonempty step identities.")
    if any(not step.name or not step.prompt or not step.requires for step in steps):
        raise QualificationFailure("Every step needs a prompt and screen anchors.")
    output = io.StringIO()
    visited: list[str] = []
    position = 0
    failure: QualificationFailure | None = None

    def fail(message: str) -> None:
        nonlocal failure
        if failure is None:
            failure = QualificationFailure(message)
        raise failure

    def read(prompt: str = "") -> str:
        nonlocal position
        if failure is not None:
            raise failure
        if len(visited) >= len(steps):
            fail("Unexpected extra prompt after the final scripted choice.")
        step = steps[len(visited)]
        if prompt != step.prompt:
            fail(f"{step.name}: unexpected prompt; expected {step.prompt!r}.")
        # Only output produced since the last response counts as this screen.
        current = output.getvalue()[position:]
        for anchor in step.requires:
            if anchor not in current:
                fail(f"{step.name}: missing required screen anchor {anchor!r}.")
        for anchor in step.forbids:
            if anchor in current:
                fail(f"{step.name}: forbidden screen anchor {anchor!r}.")
        position = output.tell()
        visited.append(step.name)
        return step.answer

    with redirect_stdout(output), patch("builtins.input", read):
        code = entry()
    if failure is not None:
        raise failure
    if len(visited) != len(steps):
        raise QualificationFailure(
            f"Menu exited before required step {steps[len(visited)].name}."
        )
    if code != 0:
        raise QualificationFailure(f"Unexpected menu exit code: {code}.")
    return SessionReceipt(tuple(visited), code)


def snapshot_tree(root: Path) -> dict[str, str]:
    """Hash files and inventory directories, including newly empty directories.

    Call only on explicitly selected disposable synthetic state. No implicit
    exclusions of caches, stores or files. The caller documents the scope.
    """
    if not root.is_dir() or root.is_symlink():
        raise QualificationFailure("Snapshot root must be a real directory.")
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_symlink():
            raise QualificationFailure(f"Unexpected symbolic link: {relative}.")
        if path.is_dir():
            result[relative] = "directory"
        elif path.is_file():
            result[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            raise QualificationFailure(f"Unexpected filesystem entry: {relative}.")
    return result


def require_delta(
    before: Mapping[str, str],
    after: Mapping[str, str],
    expected: Mapping[str, tuple[str | None, str | None]],
) -> None:
    """Require an exact changed-path and before/after-value population."""
    observed = {
        key: (before.get(key), after.get(key))
        for key in before.keys() | after.keys()
        if before.get(key) != after.get(key)
    }
    if observed != expected:
        unexpected = sorted(observed.keys() - expected.keys())
        missing = sorted(expected.keys() - observed.keys())
        changed = sorted(
            key for key in observed.keys() & expected.keys()
            if observed[key] != expected[key]
        )
        raise QualificationFailure(
            f"Unexpected state delta: extra={unexpected}, missing={missing}, "
            f"wrong values={changed}."
        )


def require_identity(
    expected: tuple[str, ...], actual: tuple[str, ...]
) -> None:
    """Compare independently reloaded canonical identity, not display labels."""
    if not expected or len(expected) != len(actual) or actual != expected:
        raise QualificationFailure("Canonical identity mismatch.")
