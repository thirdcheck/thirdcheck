"""Install the program that runs the model, chosen for this computer.

Every file is pinned by checksum. Apple-chip Macs, Windows and Linux use the official
llama.cpp builds. There is no official build for Intel Macs, so they use the same
llama.cpp build from conda-forge with the three libraries it needs.
"""

from __future__ import annotations

import hashlib
import io
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

from thirdcheck.app.engagement_store import user_data_directory

BUILD = "b13636"
_OFFICIAL = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/llama-{BUILD}-bin-"
_CONDA = "https://conda.anaconda.org/conda-forge/osx-64/"

# Each entry is the web address of a file and its SHA-256 checksum.
DOWNLOADS = {
    ("darwin", "arm64"): [
        (_OFFICIAL + "macos-arm64.tar.gz", "a594ef242938f86ce41a4bab8c958d1a3256e3db94d207e63050c40370c064b4"),
    ],
    ("darwin", "x64"): [
        (_CONDA + "llama.cpp-13636-cpu_accelerate_ha1e6823_0.conda",
         "5eaed6ae3dee6788752b21bdce56fd8ce2d92ad4f08d13d17f772550d25d3a05"),
        (_CONDA + "libcxx-23.1.7-h88b51c2_0.conda", "6c6399d61bc61263ef82a345d2672e3a03745d94d2d5dea3e3a1df2e3baae772"),
        (_CONDA + "llvm-openmp-23.1.7-h6158462_0.conda",
         "127c799086f485fb6d742cd15d6c0645b490d5ceb49da0a007a6822578f38fc1"),
        (_CONDA + "openssl-3.6.5-h332eb6d_0.conda", "d992d27aec2f1beac81f792c85b449546c030f06937b5b3ea7cf58431861dde4"),
    ],
    ("linux", "x64"): [
        (_OFFICIAL + "ubuntu-x64.tar.gz", "7937daae920a2a00ad0d313b2e4c1d8f9679453b7a89c507f7c93990293ac9a0"),
    ],
    ("linux", "arm64"): [
        (_OFFICIAL + "ubuntu-arm64.tar.gz", "7c914ecdb6b2a30f4dc9659911f83327db3711319d96892af699e6b804c47f1c"),
    ],
    ("win32", "x64"): [
        (_OFFICIAL + "win-cpu-x64.zip", "f122215cc06a086f33354a53eac7333744278b7aa9c1c77191c4447d29483af4"),
    ],
    ("win32", "arm64"): [
        (_OFFICIAL + "win-cpu-arm64.zip", "a9e37fcdfeb81cc3ec3ef8737c7503f2e3716f079943f0acefbaad35c88ce798"),
    ],
}

NAMES = {
    ("darwin", "arm64"): "Mac with an Apple chip",
    ("darwin", "x64"): "Mac with an Intel chip",
    ("linux", "x64"): "Linux computer",
    ("linux", "arm64"): "Linux computer (ARM)",
    ("win32", "x64"): "Windows computer",
    ("win32", "arm64"): "Windows computer (ARM)",
}

MANUAL_HELP = (
    "To use your own copy of llama.cpp instead, set THIRDCHECK_LLAMA_SERVER to the "
    "location of its llama-server program."
)


def this_computer() -> tuple[str, str]:
    """Operating system and chip, even when Python itself runs under translation."""
    chip = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    if sys.platform == "darwin" and chip == "x64":
        # An Intel copy of Python on an Apple-chip Mac reports an Intel chip.
        probe = subprocess.run(
            ["/usr/sbin/sysctl", "-n", "hw.optional.arm64"],
            capture_output=True, text=True, check=False,
        )
        if probe.stdout.strip() == "1":
            chip = "arm64"
    return sys.platform, chip


def memory_bytes() -> int | None:
    """Installed memory, or None when the system does not say."""
    try:
        if sys.platform == "win32":
            import ctypes

            kilobytes = ctypes.c_ulonglong()
            found = ctypes.windll.kernel32.GetPhysicallyInstalledSystemMemory(
                ctypes.byref(kilobytes)
            )
            return kilobytes.value * 1024 if found else None
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return None


def runner_folder() -> Path:
    return user_data_directory() / "runner" / f"{BUILD}-{'-'.join(this_computer())}"


def installed_runner() -> Path | None:
    """The llama-server that setup installed, if there is one."""
    name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    folder = runner_folder()
    for candidate in (folder / name, folder / "bin" / name, folder / f"llama-{BUILD}" / name):
        if candidate.is_file():
            return candidate
    return None


def _download(url: str, checksum: str) -> bytes:
    import requests

    name = url.rsplit("/", 1)[-1]
    try:
        response = requests.get(url, timeout=60)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ValueError(
            f"Could not download {name}: {exc}\nYour network may block it. {MANUAL_HELP}"
        ) from exc
    if hashlib.sha256(response.content).hexdigest() != checksum:
        raise ValueError(
            f"{name} is not the file ThirdCheck expected, so it was not installed. "
            "Your network may have replaced it."
        )
    return response.content


def _extract_tar(archive: tarfile.TarFile, folder: Path) -> None:
    # Early Python 3.11 releases lack the filter. The checksum is already verified.
    safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
    archive.extractall(folder, **safe)


def _extract(name: str, data: bytes, folder: Path) -> None:
    if name.endswith(".tar.gz"):
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            _extract_tar(archive, folder)
        return
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if not name.endswith(".conda"):
            package.extractall(folder)
            return
        import zstandard

        inner = next(n for n in package.namelist() if n.startswith("pkg-"))
        with (package.open(inner) as packed,
              zstandard.ZstdDecompressor().stream_reader(packed) as stream,
              tarfile.open(fileobj=stream, mode="r|") as archive):
            _extract_tar(archive, folder)


def check_runner(program: Path) -> None:
    """Start the program once, so a problem shows up now and not during a test."""
    try:
        result = subprocess.run(
            [str(program), "--version"], capture_output=True, text=True,
            errors="replace", timeout=120, check=False,
        )
        problem = "" if result.returncode == 0 else (result.stderr.strip()[-500:] or f"code {result.returncode}")
    except (OSError, subprocess.TimeoutExpired) as exc:
        problem = str(exc)
    if problem:
        hint = {
            "win32": "Install the Microsoft Visual C++ Redistributable from Microsoft, then try again. ",
            "darwin": "It needs macOS 13.3 or later on an Apple chip, or macOS 11 or later on Intel. ",
            "linux": "It needs a recent system, such as Ubuntu 22.04, with OpenSSL 3 and libgomp. ",
        }.get(sys.platform, "")
        raise ValueError(f"The model runner does not start: {problem}\n{hint}{MANUAL_HELP}")


def install_runner() -> Path:
    """Download, verify and start-check the runner. Leaves nothing behind on failure."""
    existing = installed_runner()
    if existing:
        check_runner(existing)
        return existing
    files = DOWNLOADS.get(this_computer())
    if files is None:
        raise ValueError(f"There is no ready-made model runner for this computer. {MANUAL_HELP}")
    target = runner_folder()
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        staging = Path(scratch, "runner")
        staging.mkdir()
        for url, checksum in files:
            _extract(url.rsplit("/", 1)[-1], _download(url, checksum), staging)
        shutil.rmtree(target, ignore_errors=True)
        staging.rename(target)
    program = installed_runner()
    try:
        if program is None:
            raise ValueError(f"The model runner download was incomplete. {MANUAL_HELP}")
        check_runner(program)
    except ValueError:
        shutil.rmtree(target, ignore_errors=True)
        raise
    return program
