"""Coordinate foreground play servers that use the same local runtime root."""

from __future__ import annotations

import errno
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from socketserver import BaseServer
from typing import BinaryIO, Iterator


def _try_lock(handle: BinaryIO) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
            return False
        raise
    return True


@contextmanager
def play_slot(runtime_root: Path, *, timeout: float = 60) -> Iterator[Path]:
    """Wait for the old play process to close SQLite before opening a save."""
    runtime_root.mkdir(parents=True, exist_ok=True)
    request = runtime_root / ".play-stop"
    # Keep the lock inode across launches. Closing its descriptor releases
    # ownership even if the operating system terminates the previous process.
    with (runtime_root / ".play-lock").open("a+b") as owner:
        deadline = time.monotonic() + timeout
        while not _try_lock(owner):
            request.touch()
            if time.monotonic() >= deadline:
                raise SystemExit(f"The previous sim2 play is still closing in {runtime_root}.")
            time.sleep(0.1)
        request.unlink(missing_ok=True)
        yield request


def serve_until_replaced(server: BaseServer, request: Path) -> None:
    """Shutdown from a different thread so serve_forever can drain normally."""
    finished = threading.Event()

    def watch() -> None:
        while not finished.wait(0.2):
            if request.exists():
                server.shutdown()
                return

    watcher = threading.Thread(target=watch, name="sim2-play-handoff", daemon=True)
    watcher.start()
    try:
        server.serve_forever()
    finally:
        finished.set()
