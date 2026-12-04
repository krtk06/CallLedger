"""Prepare the pinned CPU sample runtime from a checkout or an offline release."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
import platform
from shutil import copyfile, copyfileobj
from subprocess import CalledProcessError, run
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from .recording import (
    HINDI_FILES, HINDI_MODEL, HINDI_MODEL_DIR, HINDI_REVISION, MODEL_FILES, MODEL_REVISION,
    TINY_MODEL_DIR, verify_model_files,
)


ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / "requirements-audio.txt"
WHEEL_LOCK = ROOT / "release/wheels-win-x64-py312.sha256"
MODEL_SOURCES = (
    (TINY_MODEL_DIR, "Systran/faster-whisper-tiny", MODEL_REVISION, MODEL_FILES),
    (HINDI_MODEL_DIR, HINDI_MODEL, HINDI_REVISION, HINDI_FILES),
)


def runtime_path() -> Path:
    fingerprint = sha256(REQUIREMENTS.read_bytes() + WHEEL_LOCK.read_bytes()).hexdigest()[:16]
    return Path(".audit/sample-runtime") / f"{sys.implementation.cache_tag}-{fingerprint}"


def use_installed_runtime() -> None:
    installed = runtime_path()
    if (installed / ".ready").is_file():
        location = str(installed.resolve())
        if location not in sys.path:
            sys.path.insert(0, location)


def verify_wheelhouse(wheels: Path) -> None:
    expected = {}
    for line in WHEEL_LOCK.read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        expected[name] = digest
    if {p.name for p in wheels.glob("*.whl")} != set(expected):
        raise ValueError(f"Wheelhouse does not contain the pinned Windows CPython 3.12 wheels: {wheels}")
    verify_model_files(wheels, expected)


def prepare_runtime(assets: Path | None) -> None:
    installed = runtime_path()
    if (installed / ".ready").is_file():
        return
    installed.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="setup-", dir=installed.parent) as temp:
        staging = Path(temp)
        wheels = assets / "wheelhouse" if assets else staging / "wheelhouse"
        try:
            if not assets:
                run([sys.executable, "-m", "pip", "download", "--quiet", "--disable-pip-version-check", "--only-binary=:all:",
                     "--dest", str(wheels), "-r", str(REQUIREMENTS)], check=True)
            verify_wheelhouse(wheels)
            target = staging / "runtime"
            run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-index",
                 "--find-links", str(wheels), "--only-binary=:all:", "--target", str(target),
                 "-r", str(REQUIREMENTS)], check=True)
        except CalledProcessError as error:
            raise ValueError(f"Pinned audio dependency setup failed with exit status {error.returncode}") from error
        (target / ".ready").touch()
        try:
            target.rename(installed)
        except OSError:
            if not (installed / ".ready").is_file():
                raise


def prepare_model(directory: Path, repository: str, revision: str, files: dict, assets: Path | None) -> None:
    try:
        verify_model_files(directory, files)
        return
    except (OSError, ValueError):
        directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="download-", dir=directory) as temp:
        staging = Path(temp)
        for name in files:
            target = staging / name
            if assets:
                copyfile(assets / "models" / directory.name / name, target)
            else:
                url = f"https://huggingface.co/{repository}/resolve/{revision}/{name}"
                with urlopen(url, timeout=45) as source, target.open("wb") as output:
                    copyfileobj(source, output, length=1024*1024)
        verify_model_files(staging, files)
        for name in files:
            (staging / name).replace(directory / name)


def provision_sample(assets: Path | None) -> None:
    if (sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12) or sys.platform != "win32"
            or platform.machine().lower() not in {"amd64", "x86_64"}):
        raise ValueError("The packaged sample uses Windows x64 and CPython 3.12")
    if assets is None and Path("assets").is_dir():
        assets = Path("assets")
    if assets is not None:
        assets = assets.resolve()
        if not (assets / "wheelhouse").is_dir() or not (assets / "models").is_dir():
            raise ValueError(f"Expected wheelhouse and models directories under {assets}")
    with ThreadPoolExecutor(max_workers=3) as workers:
        jobs = [workers.submit(prepare_runtime, assets)]
        jobs.extend(workers.submit(prepare_model, *model, assets) for model in MODEL_SOURCES)
        for job in jobs:
            job.result()
    use_installed_runtime()
