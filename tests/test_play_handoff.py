from contextlib import ExitStack, closing
from pathlib import Path
import json
import os
import shutil
import site
import socket
import subprocess
import sys
import time
import pytest
from urllib.error import URLError
from urllib.request import urlopen

from sim2.platform.instances.service import create_instance
from sim2.api import play_session
from sim2.platform.runtime import Platform
from worlds import world_path


def free_port() -> int:
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def start_play(root: Path, port: int, processes: ExitStack, *, command: str = "play",
               ignore_interrupt: bool = False, keep_other_worlds: bool = True,
               env: dict[str, str] | None = None) -> subprocess.Popen:
    options = ["--no-browser"] if command == "play" else []
    if command == "play" and keep_other_worlds:
        options.append("--keep-other-worlds")
    args = [sys.executable, "-m", "sim2.api.cli", command, *options, "--runtime-root", str(root), "--port", str(port)]
    if ignore_interrupt:
        args = ["sh", "-c", 'trap "" INT; exec "$@"', "sh", *args]
    process = subprocess.Popen(
        args,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env,
    )

    def cleanup():
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=15)
        process.stdout.close()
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


@pytest.mark.skipif(not hasattr(os, "pidfd_open") or not shutil.which("ss"), reason="Linux legacy server discovery")
@pytest.mark.parametrize(("command", "ignore_interrupt"), [("serve", False), ("serve", True), ("play", False)])
def test_play_stops_existing_sim2_listener_in_another_root(tmp_path, command, ignore_interrupt):
    port = free_port()
    with ExitStack() as processes:
        first = start_play(tmp_path / "old", port, processes, command=command, ignore_interrupt=ignore_interrupt)
        ready(first, port)
        replacement = start_play(tmp_path / "new", port, processes)
        assert first.wait(timeout=30) == 0
        ready(replacement, port)


def test_default_port_in_use_gets_a_different_listener(monkeypatch):
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        monkeypatch.setattr(play_session, "DEFAULT_PLAY_PORT", port)
        with play_session.play_listener("127.0.0.1", None) as replacement:
            assert replacement.getsockname()[1] != port
            with socket.create_connection(replacement.getsockname()), socket.create_connection(other.getsockname()):
                pass


def test_play_prints_actual_os_assigned_port(tmp_path):
    with ExitStack() as processes:
        process = start_play(tmp_path, 0, processes)
        url = json.loads(process.stdout.readline())["url"]
        assert not url.endswith(":0")
        with urlopen(url, timeout=3) as response:
            assert response.status == 200


@pytest.mark.skipif(not hasattr(os, "pidfd_open") or not shutil.which("ss"), reason="Linux process handoff")
def test_play_replaces_old_play_across_ports_without_stopping_other_services(tmp_path):
    old_root = tmp_path / "old"
    database = create_instance(world_path("starter_village"), "saved", old_root)
    with closing(Platform(database)) as platform:
        platform.step()
    with ExitStack() as processes, socket.create_server(("127.0.0.1", 0)) as unrelated:
        old_port, serve_port, new_port = free_port(), free_port(), free_port()
        old = start_play(old_root, old_port, processes, ignore_interrupt=True)
        api = start_play(tmp_path / "api", serve_port, processes, command="serve")
        ready(old, old_port)
        ready(api, serve_port)
        bin_dir = tmp_path / "bin"
        bin_dir.mkdir()
        env = {**os.environ, "HOME": str(tmp_path), "PYTHONUSERBASE": site.getuserbase(),
               "PATH": str(bin_dir) + os.pathsep + os.environ["PATH"]}
        wrapper = bin_dir / "ss"
        # Keep the integration test from acting on any real play sessions owned
        # by the developer. PID and command verification still use real processes.
        output = (f"LISTEN 0 128 127.0.0.1:{old_port} 0.0.0.0:* users:((test,pid={old.pid},fd=4))\n"
                  f"LISTEN 0 128 127.0.0.1:{serve_port} 0.0.0.0:* users:((test,pid={api.pid},fd=4))\n")
        wrapper.write_text(f"#!{sys.executable}\nprint({output!r}, end='')\n")
        wrapper.chmod(0o755)
        replacement = start_play(tmp_path / "new", new_port, processes, keep_other_worlds=False, env=env)
        ready(replacement, new_port)
        assert old.wait(timeout=30) == 0
        ready(api, serve_port)
        with socket.create_connection(unrelated.getsockname(), timeout=1):
            pass
        with closing(Platform(database)) as reopened:
            assert reopened.status()["world_minute"] == 1
