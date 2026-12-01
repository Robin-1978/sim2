"""Coordinate foreground play servers that use the same local runtime root."""

from __future__ import annotations

import errno
import os
import re
import select
import shutil
import signal
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from socketserver import BaseServer
from typing import BinaryIO, Iterator


DEFAULT_PLAY_PORT = 8080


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


def _listener_pid(host: str, port: int) -> int | None:
    """Ask Linux for the owner of the conflicting IPv4 listening socket."""
    ss = shutil.which("ss")
    if not ss:
        return None
    address = socket.gethostbyname(host or "0.0.0.0")
    result = subprocess.run([ss, "-4", "-ltnp", f"sport = :{port}"],
                            capture_output=True, text=True, check=False)
    owners = []
    for line in result.stdout.splitlines():
        fields = line.split()
        if len(fields) < 5 or fields[0] != "LISTEN":
            continue
        bound = fields[3].rsplit(":", 1)[0]
        if address == "0.0.0.0" or bound in ("*", "0.0.0.0", address):
            pids = set(re.findall(r"\bpid=(\d+)\b", line))
            if len(pids) != 1:
                return None
            owners.append(int(pids.pop()))
    return owners[0] if len(owners) == 1 else None


def _is_sim2_server(pid: int) -> bool:
    proc = Path("/proc") / str(pid)
    if proc.stat().st_uid != os.getuid() or not (proc / "exe").resolve().name.startswith("python"):
        return False
    argv = [os.fsdecode(arg) for arg in (proc / "cmdline").read_bytes().split(b"\0") if arg]
    if argv[1:3] == ["-m", "sim2.api.cli"]:
        return len(argv) > 3 and argv[3] in ("play", "serve")
    if len(argv) < 3 or argv[2] not in ("play", "serve") or Path(argv[1]).name != "sim2":
        return False
    launcher = shutil.which("sim2")
    return bool(launcher and (proc / "cwd" / argv[1]).samefile(launcher))


def _stop_old_listener(host: str, port: int) -> bool:
    """Older CLI servers lack a play lock. Use Ctrl-C and wait for SQLite to close."""
    if not hasattr(os, "pidfd_open") or not hasattr(signal, "pidfd_send_signal"):
        return False
    pid = _listener_pid(host, port)
    if pid is None:
        return False
    try:
        with os.fdopen(os.pidfd_open(pid), "rb", buffering=0) as owner:
            if not _is_sim2_server(pid) or _listener_pid(host, port) != pid:
                return False
            # Servers started as shell background jobs can inherit an ignored SIGINT.
            status = (Path("/proc") / str(pid) / "status").read_text()
            ignored = int(re.search(r"^SigIgn:\s*([0-9a-fA-F]+)", status, re.MULTILINE)[1], 16)
            stop_signal = signal.SIGTERM if ignored & (1 << (signal.SIGINT - 1)) else signal.SIGINT
            signal.pidfd_send_signal(owner.fileno(), stop_signal)
            poller = select.poll()
            poller.register(owner, select.POLLIN)
            if not poller.poll(60_000):
                raise SystemExit(f"The previous sim2 server on {host}:{port} is still closing.")
            return True
    except ProcessLookupError:
        return True
    except (FileNotFoundError, PermissionError):
        return False
    except OSError as exc:
        if exc.errno == errno.ENOSYS:
            return False
        raise


def play_listener(host: str, port: int | None) -> socket.socket:
    preferred = DEFAULT_PLAY_PORT if port is None else port
    try:
        return socket.create_server((host, preferred))
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
    if _stop_old_listener(host, preferred):
        return socket.create_server((host, preferred))
    if port is not None:
        raise SystemExit(f"{host}:{port} is already in use. Choose a free --port.")
    return socket.create_server((host, 0))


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
