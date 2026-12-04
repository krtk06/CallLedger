"""Assemble the local Windows release with source, wheels, and pinned models."""

import argparse
from hashlib import file_digest
from pathlib import Path
from subprocess import run
import sys
from tempfile import TemporaryDirectory
import zipfile

from src.sample_setup import MODEL_SOURCES, REQUIREMENTS, ROOT, prepare_model, verify_wheelhouse


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(".audit/submission/yubi-reviewer-windows-x64.zip"))
    parser.add_argument("--wheelhouse", type=Path, default=Path(".audit/submission/assets/wheelhouse"))
    args = parser.parse_args()
    tracked = run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True)
    source = [path for path in tracked.stdout.decode("utf-8").split("\0") if path]
    if not source or Path.cwd() != ROOT:
        raise SystemExit("Build the release from the repository root")
    wheels = args.wheelhouse
    if not any(wheels.glob("*.whl")):
        run([sys.executable, "-m", "pip", "download", "--only-binary=:all:", "--dest", str(wheels),
             "-r", str(REQUIREMENTS)], check=True)
    verify_wheelhouse(wheels)
    for model in MODEL_SOURCES:
        prepare_model(*model, None)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="release-", dir=args.output.parent) as temp:
        stage = Path(temp) / args.output.name
        with zipfile.ZipFile(stage, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=3) as archive:
            for name in source:
                archive.write(ROOT / name, name)
            for wheel in sorted(wheels.glob("*.whl")):
                archive.write(wheel, "assets/wheelhouse/"+wheel.name, compress_type=zipfile.ZIP_STORED)
            for directory, _, _, files in MODEL_SOURCES:
                for name in sorted(files):
                    archive.write(directory / name, f"assets/models/{directory.name}/{name}",
                                  compress_type=zipfile.ZIP_STORED)
        stage.replace(args.output)
    with args.output.open("rb") as source_file:
        digest = file_digest(source_file, "sha256").hexdigest()
    args.output.with_suffix(".zip.sha256").write_text(f"{digest}  {args.output.name}\n", encoding="ascii")
    print(f"Packaged {args.output} ({args.output.stat().st_size:,} bytes)")
    print(f"SHA-256 {digest}")


if __name__ == "__main__":
    main()
