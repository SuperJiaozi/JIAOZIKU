"""Serialize read-modify-write and snapshot operations in one project."""

from __future__ import annotations

from contextlib import contextmanager
from functools import wraps
import os
from pathlib import Path
from threading import local

if os.name == "nt":
    import msvcrt
else:
    import fcntl


_held = local()


@contextmanager
def project_lock(root: Path):
    """Use an OS lock so other CLI processes and threads share the same lock."""
    path = root.resolve() / ".agent" / "runtime" / "memory.lock"
    held = _held.__dict__.setdefault("paths", set())
    if path in held:
        yield
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep the lock file in place so waiters always lock the same file.
    with path.open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        held.add(path)
        try:
            yield
        finally:
            held.remove(path)
            if os.name == "nt":
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def locked_project(operation):
    """Wrap storage operations whose first argument is the project root."""
    @wraps(operation)
    def run(root, *args, **kwargs):
        with project_lock(root):
            return operation(root, *args, **kwargs)

    return run
