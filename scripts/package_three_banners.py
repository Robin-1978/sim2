"""Build a portable Linux x86_64 Three Banners player and its local world server."""

import argparse
import importlib.metadata
import os
from pathlib import Path
import platform
import shutil
import shlex
import subprocess
import sys
import sysconfig
import tarfile
import tempfile


ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "prototypes/three_banners"
BUNDLE = "three-banners-linux-x86_64"
WORLDS = ("three_banners", "three_banners_reed_delta", "three_banners_red_pass", "three_banners_tea_pass")


def run_godot(godot: Path, source: Path, *args: str | Path, env: dict[str, str]) -> None:
    # Godot can exit successfully after a failed resource import.
    result = subprocess.run([godot, "--headless", "--path", source, *args],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    errors = [line for line in result.stdout.splitlines() if "ERROR:" in line]
    if result.returncode or errors:
        raise SystemExit("\n".join(errors[:15]) or result.stdout[-2500:])


def check_player(bundle: Path, work: Path) -> None:
    home = work / "fresh home"
    home.mkdir()
    clean = {"HOME": str(home), "PATH": os.defpath, "LANG": "C.UTF-8",
             "THREE_BANNERS_SERVER": str(bundle / "server/sim2"),
             "FONTCONFIG_FILE": str(bundle / "fonts/fonts.conf")}
    # The external driver opens all four worlds and reads a completed valley
    # edition through the exported player and its bundled service.
    result = subprocess.run([bundle / "runtime/godot", "--headless", "--main-pack", bundle / "game.pck",
                             "--audio-driver", "Dummy", "--script", PROJECT / "tools/check_campaign_menu.gd",
                             "--", "--menu", "--valley-settlement"], cwd=home, env=clean,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if (result.returncode or "ERROR:" in result.stdout or "Verified four map cards" not in result.stdout
            or "Verified public third-season receipts" not in result.stdout):
        raise SystemExit(result.stdout[-3500:])
    print("Verified four exported maps, commander resume and the valley edition rollover.")


def system_libraries(bundle: Path) -> None:
    internal = bundle / "server/_internal"
    # ldd also reports libraries injected by the builder's environment. They
    # belong to the workstation, not the distributed Python application.
    preloads = os.environ.get("LD_PRELOAD", "").split()
    global_preloads = Path("/etc/ld.so.preload")
    if global_preloads.is_file():
        preloads += shlex.split(global_preloads.read_text(), comments=True)
    for group in preloads:
        for filename in group.split(":"):
            source = Path(filename)
            for name in {source.name, source.resolve().name}:
                injected = internal / name
                if name and injected.is_file():
                    injected.unlink()
    if not shutil.which("dpkg-query"):
        return
    arch = sysconfig.get_config_var("MULTIARCH")
    paths = [folder / lib.name for lib in internal.glob("lib*.so*")
             for folder in (Path("/lib") / arch, Path("/usr/lib") / arch)
             if (folder / lib.name).is_file()]
    if paths:
        result = subprocess.run(["dpkg-query", "--search", *paths], capture_output=True, text=True)
        packages = {line.partition(":")[0] for line in result.stdout.splitlines()}
        for package in packages:
            notice = Path("/usr/share/doc") / package / "copyright"
            if notice.is_file():
                shutil.copyfile(notice, bundle / "licenses" / (package + ".txt"))


def build(output: Path, godot: Path, font: Path, font_license: Path) -> None:
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise SystemExit("Build the Linux x86_64 player on Linux x86_64.")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        godot_env = {**os.environ, "XDG_CONFIG_HOME": str(work / "config"),
                     "XDG_DATA_HOME": str(work / "data"), "XDG_CACHE_HOME": str(work / "cache")}
        source, bundle = work / "project", work / BUNDLE
        source.mkdir()
        for filename in ("project.godot", "export_presets.cfg"):
            shutil.copy2(PROJECT / filename, source)
        for subdir in ("scenes", "art/maps", "assets/models", "assets/textures", "assets/audio", "assets/map"):
            shutil.copytree(PROJECT / subdir, source / subdir)
        (source / "tools").mkdir()
        for file in (PROJECT / "tools").glob("import_unit_palette.gd*"):
            shutil.copy2(file, source / "tools")
        shutil.copy2(PROJECT / "assets/catalog.json", source / "assets")
        for dirname in ("runtime", "fonts", "licenses"):
            (bundle / dirname).mkdir(parents=True)
        run_godot(godot, source, "--import", env=godot_env)
        run_godot(godot, source, "--export-pack", "Linux", bundle / "game.pck", env=godot_env)
        shutil.copy2(godot, bundle / "runtime/godot")
        # Ask this very binary for its compiled-in notices, including third-party components.
        notice_script = work / "notices.gd"
        notice_script.write_text('extends SceneTree\nfunc _initialize():\n'
                                 '\tprint(Engine.get_license_text())\n'
                                 '\tprint(JSON.stringify(Engine.get_copyright_info(), "  "))\n'
                                 '\tprint(JSON.stringify(Engine.get_license_info(), "  "))\n\tquit()\n')
        with (bundle / "licenses/Godot.txt").open("w") as notices:
            subprocess.run([godot, "--headless", "--path", source, "--script", notice_script],
                           stdout=notices, check=True, env=godot_env)
        freeze = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--name", "sim2",
                  "--distpath", str(work / "dist"), "--workpath", str(work / "freeze"),
                  "--specpath", str(work), "--paths", str(ROOT / "src"), "--paths", str(ROOT)]
        for pattern in ("*.yaml", "library/*.yaml"):
            for resource in (ROOT / "src/sim2/world").glob(pattern):
                freeze.extend(["--add-data", f"{resource}:{resource.parent.relative_to(ROOT / 'src')}"])
        for region in WORLDS:
            freeze.extend(["--collect-all", f"worlds.{region}"])
        subprocess.run([*freeze, str(PROJECT / "distribution/server.py")], cwd=work,
                       env={**os.environ, "PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT)))}, check=True)
        shutil.move(work / "dist/sim2", bundle / "server")
        system_libraries(bundle)
        shutil.copy2(PROJECT / "distribution/three-banners", bundle)
        shutil.copy2(PROJECT / "distribution/README.txt", bundle)
        shutil.copy2(ROOT / "LICENSE", bundle / "licenses/sim2.txt")
        shutil.copy2(Path(os.__file__).parent / "LICENSE.txt", bundle / "licenses/Python.txt")
        for dist in importlib.metadata.distributions():
            for entry in dist.files or ():
                if not any(part.endswith(".dist-info") for part in entry.parts):
                    continue
                if entry.name.lower().startswith(("license", "copying", "notice")):
                    target = bundle / "licenses" / dist.metadata["Name"] / Path(*entry.parts[1:])
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(dist.locate_file(entry), target)
        shutil.copy2(font, bundle / "fonts")
        shutil.copy2(font_license, bundle / "licenses/Noto.txt")
        (bundle / "fonts/fonts.conf").write_text(
            '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">\n'
            '<fontconfig><include ignore_missing="yes">/etc/fonts/fonts.conf</include>'
            '<dir prefix="relative">.</dir><cachedir prefix="xdg">fontconfig</cachedir></fontconfig>\n')
        check_player(bundle, work)
        output.mkdir(parents=True, exist_ok=True)
        archive = output / (BUNDLE + ".tar.gz")
        with tempfile.TemporaryDirectory(dir=output) as staging:
            complete = Path(staging) / archive.name
            with tarfile.open(complete, mode="w:gz", compresslevel=5) as tar:
                tar.add(bundle, arcname=BUNDLE)
            complete.replace(archive)
        print(archive)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/three_banners/release")
    parser.add_argument("--font", type=Path, default=Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"))
    parser.add_argument("--font-license", type=Path, default=Path("/usr/share/doc/fonts-noto-cjk/copyright"))
    args = parser.parse_args()
    build(args.output.resolve(), args.godot.resolve(), args.font, args.font_license)
