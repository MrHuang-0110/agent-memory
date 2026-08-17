"""Windows shim for the POSIX ``fcntl`` module (EverOS dependency).

EverOS (``everos.core.persistence.locking``) imports ``fcntl`` and uses
``fcntl.flock(fd, LOCK_EX | LOCK_NB)`` / ``fcntl.flock(fd, LOCK_UN)`` to
hold an exclusive process lock on the memory-root anchor file
(``<root>/.lock``).  ``fcntl`` is POSIX-only, so on Windows we provide
the same surface on top of ``msvcrt.locking`` (byte-range lock on the
C runtime file descriptor returned by ``os.open``).

Semantics preserved for the caller in ``locking.py``:

* ``flock(fd, LOCK_EX | LOCK_NB)`` acquires a non-blocking exclusive lock;
  on contention it raises ``BlockingIOError`` (the caller polls and waits).
* ``flock(fd, LOCK_UN)`` releases the lock.
* Locks are released by the OS when the process dies (byte-range locks on
  an fd are dropped when the handle closes), matching the kernel-release
  guarantee ``locking.py`` relies on.

Note: the shim is loaded by placing this directory first on ``PYTHONPATH``
(see ``scripts/everos.bat`` / ``server/everos_env.bat``), before
site-packages, so ``import fcntl`` resolves here.
"""

from __future__ import annotations

import errno
import msvcrt
import os

__all__ = ["flock", "LOCK_SH", "LOCK_EX", "LOCK_NB", "LOCK_UN"]

# Operation flags — values only need to be self-consistent inside this module
# (POSIX constants are bit flags; we mirror the same bit layout).
LOCK_SH = 0x01  # shared lock (unused by EverOS; mapped to exclusive by msvcrt)
LOCK_EX = 0x02  # exclusive lock
LOCK_NB = 0x04  # non-blocking attempt
LOCK_UN = 0x08  # unlock

# msvcrt.locking locks a byte range [current position, +nbytes).  Locking
# beyond EOF is legal on Windows, so a very large region approximates
# "the whole file" the way flock does.
_LOCK_REGION = 2**31 - 1


def flock(fd: int, operation: int) -> None:
    """Advisory lock/unlock on the open file descriptor ``fd``.

    Mirrors ``fcntl.flock``: ``LOCK_UN`` releases, otherwise the lock is
    exclusive (or shared, best-effort) and ``LOCK_NB`` makes acquisition
    non-blocking.  Contention raises ``BlockingIOError`` when
    ``LOCK_NB`` is set, else blocks until acquired.
    """
    mode = msvcrt.LK_UNLCK if (operation & LOCK_UN) else (
        msvcrt.LK_NBLCK if (operation & LOCK_NB) else msvcrt.LK_LOCK
    )
    # msvcrt.locking operates from the current file position; preserve it.
    saved_pos = os.lseek(fd, 0, os.SEEK_CUR)
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, mode, _LOCK_REGION)
        except OSError as exc:
            if operation & LOCK_NB:
                # Caller (everos locking.py) catches BlockingIOError to poll.
                raise BlockingIOError(
                    errno.EAGAIN,
                    "file is locked by another process",
                ) from exc
            raise
    finally:
        os.lseek(fd, saved_pos, os.SEEK_SET)


# Minimal passthrough helpers kept for forward compatibility with any future
# POSIX-only import; not used by EverOS today.
def fcntl(fd: int, cmd: int, arg: int = 0) -> int:  # pragma: no cover
    raise OSError(errno.ENOTSUP, "fcntl() is not supported on Windows")


def ioctl(fd: int, request: int, arg: int = 0) -> int:  # pragma: no cover
    raise OSError(errno.ENOTSUP, "ioctl() is not supported on Windows")
