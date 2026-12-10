"""Coordinate foreground play servers and close an old save before reopening it."""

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
from typing import BinaryIO, Callable, Iterator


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
def rts_save_slot(path: Path) -> Iterator[None]:
    """Keep two live clocks from writing different timelines into the same save."""
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".rts-lock").open("a+b") as handle:
        if not _try_lock(handle):
            raise SystemExit("This strategy save is already open in another game")
        yield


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


def _is_sim2_server(pid: int, commands: tuple[str, ...]) -> bool:
    proc = Path("/proc") / str(pid)
    if proc.stat().st_uid != os.getuid() or not (proc / "exe").resolve().name.startswith("python"):
        return False
    argv = [os.fsdecode(arg) for arg in (proc / "cmdline").read_bytes().split(b"\0") if arg]
    if argv[1:3] == ["-m", "sim2.api.cli"]:
        return len(argv) > 3 and argv[3] in commands
    if len(argv) < 3 or argv[2] not in commands or Path(argv[1]).name != "sim2":
        return False
    launcher = shutil.which("sim2")
    return bool(launcher and (proc / "cwd" / argv[1]).samefile(launcher))


def _can_find_play_servers() -> bool:
    return (hasattr(os, "pidfd_open") and hasattr(signal, "pidfd_send_signal")
            and Path("/proc").is_dir() and shutil.which("ss") is not None)


@contextmanager
def play_launch_slot(*, parallel: bool = False, timeout: float = 60) -> Iterator[None]:
    """Serialize host-wide handoffs until the replacement is ready to serve."""
    if parallel or not _can_find_play_servers():
        yield
        return
    launch_dir = Path.home() / ".sim2"
    launch_dir.mkdir(parents=True, exist_ok=True)
    with (launch_dir / ".play-launch-lock").open("a+b") as lock:
        deadline = time.monotonic() + timeout
        while not _try_lock(lock):
            if time.monotonic() >= deadline:
                raise SystemExit("Another sim2 play is still starting.")
            time.sleep(0.1)
        yield


def _stop_server(pid: int, commands: tuple[str, ...], description: str,
                 still_listening: Callable[[], bool]) -> bool:
    """Signal a verified process through its pidfd, then wait for graceful shutdown."""
    try:
        with os.fdopen(os.pidfd_open(pid), "rb", buffering=0) as owner:
            if not _is_sim2_server(pid, commands) or not still_listening():
                return False
            # Shell background jobs can inherit an ignored SIGINT.
            status = (Path("/proc") / str(pid) / "status").read_text()
            ignored = int(re.search(r"^SigIgn:\s*([0-9a-fA-F]+)", status, re.MULTILINE)[1], 16)
            stop_signal = signal.SIGTERM if ignored & (1 << (signal.SIGINT - 1)) else signal.SIGINT
            signal.pidfd_send_signal(owner.fileno(), stop_signal)
            poller = select.poll()
            poller.register(owner, select.POLLIN)
            if not poller.poll(60_000):
                raise SystemExit(f"{description} is still closing.")
            return True
    except (ProcessLookupError, FileNotFoundError):
        return True
    except PermissionError:
        return False
    except OSError as exc:
        if exc.errno == errno.ENOSYS:
            return False
        raise


def _stop_old_listener(host: str, port: int) -> bool:
    """Replace a sim2 listener on the requested port."""
    if not _can_find_play_servers():
        return False
    pid = _listener_pid(host, port)
    if pid is None or pid == os.getpid():
        return False
    return _stop_server(pid, ("play", "serve"), f"The previous sim2 server on {host}:{port}",
                        lambda: _listener_pid(host, port) == pid)


def stop_other_play_servers() -> None:
    """Close same-user play listeners across runtime roots and ports on Linux."""
    if not _can_find_play_servers():
        return
    sockets = subprocess.run(["ss", "-H", "-ltnp"], capture_output=True, text=True, check=False)
    if sockets.returncode:
        raise SystemExit("Could not inspect existing sim2 play listeners.")
    owners = {int(pid) for pid in re.findall(r"\bpid=(\d+)\b", sockets.stdout)}
    for pid in sorted(owners - {os.getpid()}):
        # The pidfd pins the identity during the actual stop. The first check skips
        # unrelated listeners before opening a descriptor.
        try:
            if not _is_sim2_server(pid, ("play",)):
                continue
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if not _stop_server(pid, ("play",), f"The previous sim2 play (PID {pid})", lambda: True):
            raise SystemExit(f"Could not close the previous sim2 play (PID {pid}).")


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
