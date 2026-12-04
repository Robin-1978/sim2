"""Build an installable wheel from a committed revision, free of local build leftovers."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", default="HEAD")
    parser.add_argument("--output", type=Path, default=Path("dist"))
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    revision = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", args.revision + "^{commit}"],
        cwd=repo, text=True,
    ).strip()
    output = args.output.resolve()
    with TemporaryDirectory(prefix="sim2-release-") as work:
        root = Path(work)
        archive = root / "source.zip"
        subprocess.run(["git", "archive", "--format=zip", "-o", str(archive), revision], cwd=repo, check=True)
        source = root / "source"
        with ZipFile(archive) as bundle:
            bundle.extractall(source)
        frontend = source / "frontend"
        if (frontend / "package-lock.json").is_file():
            subprocess.run(["npm", "ci"], cwd=frontend, check=True)
            subprocess.run(["npm", "run", "build"], cwd=frontend, check=True)
        wheels = root / "wheels"
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-deps", "-w", str(wheels), "."], cwd=source, check=True)
        (wheel,) = wheels.glob("*.whl")
        with ZipFile(wheel) as built:
            expected = {p.relative_to(source).as_posix() for p in (source / "worlds").rglob("*") if p.is_file()}
            actual = {name for name in built.namelist() if name.startswith("worlds/") and not name.endswith("/")}
            if actual != expected:
                raise ValueError(f"World package mismatch: missing {sorted(expected-actual)}, extra {sorted(actual-expected)}")
            generated_web = source / "src" / "sim2" / "web" / "v2"
            for asset in generated_web.rglob("*"):
                if asset.is_file() and built.read(asset.relative_to(source / "src").as_posix()) != asset.read_bytes():
                    raise ValueError(f"Changed web asset: {asset.relative_to(generated_web)}")
            for path in expected:
                if built.read(path) != (source / path).read_bytes():
                    raise ValueError(f"Changed package file: {path}")
        output.mkdir(parents=True, exist_ok=True)
        shutil.copy2(wheel, output / wheel.name)
        print(f"{revision} {output / wheel.name}")


if __name__ == "__main__":
    main()
