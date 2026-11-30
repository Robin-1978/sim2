from contextlib import ExitStack, closing
from pathlib import Path
import socket
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from sim2.bootstrap.service import create_instance
from sim2.platform.runtime import Platform
from worlds import world_path


def free_port() -> int:
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_play(root: Path, port: int, processes: ExitStack) -> subprocess.Popen:
    process = subprocess.Popen(
        [sys.executable, "-c", "from sim2.api.cli import main; main()",
         "play", "--no-browser", "--runtime-root", str(root), "--port", str(port)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )

    def cleanup():
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=15)
        process.stderr.close()

    processes.callback(cleanup)
    return process


def ready(process: subprocess.Popen, port: int):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        assert process.poll() is None, process.stderr.read()
        try:
            with urlopen(f"http://127.0.0.1:{port}/", timeout=1) as response:
                if response.status == 200:
                    return
        except (URLError, TimeoutError):
            time.sleep(0.1)
    raise AssertionError("play server did not become ready")


def test_play_replaces_previous_session_in_same_root(tmp_path):
    root = tmp_path / "town"
    db = create_instance(world_path("starter_village"), "preserved", root)
    with closing(Platform(db)) as platform:
        platform.enter_player("returning", "courier", name="归客")
        platform.step()
        saved_player = platform.store.repositories.entities.get_agent("returning")
    port = free_port()
    with ExitStack() as processes:
        first = start_play(root, port, processes)
        ready(first, port)
        other_port = free_port()
        other = start_play(tmp_path / "other", other_port, processes)
        ready(other, other_port)
        second = start_play(root, port, processes)
        assert first.wait(timeout=30) == 0
        ready(second, port)
        ready(other, other_port)
        with closing(Platform(db)) as reopened:
            assert reopened.status()["world_minute"] == 1
            assert reopened.store.repositories.entities.get_agent("returning") == saved_player


def test_play_surfaces_port_conflict_with_unmanaged_listener(tmp_path):
    with closing(socket.socket()) as listener, ExitStack() as processes:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        play = start_play(tmp_path, port, processes)
        assert play.wait(timeout=30) != 0
        assert "already in use" in play.stderr.read()
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            pass
