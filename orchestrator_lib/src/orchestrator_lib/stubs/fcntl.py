# Windows stub for fcntl (VPS uses real fcntl).
# Provides no-op locking so imports and control flow work; real locking on Unix.
import os

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8


def flock(fd: int, operation: int) -> None:
    """No-op on Windows; real fcntl.flock on Unix."""
    pass
