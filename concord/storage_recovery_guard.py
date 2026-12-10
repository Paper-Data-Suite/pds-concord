"""Local cooperating-process exclusion (#180 R1-D).

Used by canonical commits, catalog rebuilds and recovery admission.
A free guard never proves that an older/noncooperating writer is absent.
The guard file is a persistent inode, not a stale-lock indicator.
"""

from __future__ import annotations

import errno
import os
import stat
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from concord.storage_errors import (
    ConcordStorageConflictError,
    ConcordStorageWriteError,
)


class RecoveryGuardBusy(ConcordStorageConflictError):
    """Exclusive local guard acquisition was refused."""


class RecoveryGuardUnavailable(ConcordStorageWriteError):
    """The proposed local guard could not be established safely."""


def _is_reparse_or_link(value: os.stat_result) -> bool:
    return stat.S_ISLNK(value.st_mode) or bool(
        getattr(value, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def _check_parents(path: Path) -> None:
    for parent in reversed(path.parents):
        value = parent.lstat()
        if _is_reparse_or_link(value) or not stat.S_ISDIR(value.st_mode):
            raise RecoveryGuardUnavailable("Unsafe guard directory.")


def _check_file(value: os.stat_result) -> None:
    if (
        _is_reparse_or_link(value)
        or not stat.S_ISREG(value.st_mode)
        or value.st_nlink != 1
        or value.st_ino == 0
        or value.st_size != 0
    ):
        raise RecoveryGuardUnavailable(
            "Guard must be an identifiable, empty, singly linked regular file."
        )


def _check_open_identity(path: Path, descriptor: int) -> None:
    _check_parents(path)
    current = path.lstat()
    opened = os.fstat(descriptor)
    _check_file(current)
    _check_file(opened)
    if not os.path.samestat(current, opened):
        raise RecoveryGuardUnavailable("Guard file identity changed.")


def _try_lock(descriptor: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        # Windows permits locking a byte range beyond end-of-file.
        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    elif sys.platform == "linux":
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    else:
        raise RecoveryGuardUnavailable("Unsupported guard platform.")


@contextmanager
def exclusive_local_guard(path: Path, *, create: bool = True) -> Iterator[None]:
    """Hold one nonblocking exclusive guard handle until scope exit.

    The caller must supply an absolute, work-scoped path on a supported
    local filesystem, under an existing directory in exclusive workspace
    custody. No parent creation, truncation, replacement or unlink.
    With create=False, require an existing guard and never install one.
    Only cooperating processes respect this protocol. This implementation
    does not certify filesystem suitability or resist hostile concurrent
    replacement of the guard namespace; integration must establish those
    preconditions and handle existing legacy fences separately.
    """
    if sys.platform not in {"win32", "linux"} or not path.is_absolute():
        raise RecoveryGuardUnavailable("Unsupported guard location or platform.")
    descriptor: int | None = None
    try:
        try:
            _check_parents(path)
            try:
                existing = path.lstat()
            except FileNotFoundError:
                if not create:
                    raise RecoveryGuardUnavailable("Existing guard required.")
            else:
                _check_file(existing)
            flags = (
                (os.O_CREAT if create else 0)
                | os.O_RDWR
                | getattr(os, "O_BINARY", 0)
                | getattr(os, "O_NOFOLLOW", 0)
                | getattr(os, "O_NONBLOCK", 0)
            )
            descriptor = os.open(path, flags, 0o600)
            os.set_inheritable(descriptor, False)
            _check_open_identity(path, descriptor)
            try:
                _try_lock(descriptor)
            except OSError as error:
                if error.errno in {errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK}:
                    raise RecoveryGuardBusy(
                        "Local guard acquisition refused; another holder or "
                        "an inaccessible lock may be present."
                    ) from error
                raise
            _check_open_identity(path, descriptor)
        except OSError as error:
            raise RecoveryGuardUnavailable(
                "Local guard could not be opened or verified."
            ) from error
        # Do not translate exceptions from the caller's protected operation.
        yield
    finally:
        if descriptor is not None:
            # Last handle close releases the kernel lock, including after
            # exception unwinding. Process death closes the OS handles too.
            # Keep the guard file permanently; never create a new lock inode.
            os.close(descriptor)
