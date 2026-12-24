"""Download the local model and report whether this computer is ready to use it."""

from __future__ import annotations

import shutil
import sys

from .local_model import (
    DEFAULT_GGUF_BYTES,
    DEFAULT_GGUF_REPO,
    find_llama_server,
    resolve_gguf_path,
    server_url,
)

SERVER_HELP = {
    "darwin": "brew install llama.cpp",
    "win32": "winget install llama.cpp",
}


def server_help() -> str:
    command = SERVER_HELP.get(sys.platform)
    if command:
        return f"Install it with: {command}"
    return "See https://github.com/ggml-org/llama.cpp for how to install it."


def _server_line() -> tuple[bool, str]:
    try:
        return True, f"Model runner: ready ({find_llama_server()})"
    except FileNotFoundError as exc:
        return False, f"Model runner: missing. {exc}\n  {server_help()}"


def status() -> bool:
    """Print what is ready. Never downloads anything."""
    if server_url():
        print(f"Using the model server at {server_url()}. Message text is sent there.")
        return True
    try:
        # Skips the checksum, which reads the whole file. The app verifies it before use.
        model = resolve_gguf_path(local_files_only=True, expected_sha256=None)
        found, line = True, f"Model: downloaded ({model})"
    except (ImportError, OSError, ValueError):
        found, line = False, "Model: not downloaded. Run: thirdcheck model install"
    print(line)
    runner, line = _server_line()
    print(line)
    if found and runner:
        print("Ready. Open the app and choose TCPA-03 or TCPA-07.")
    return found and runner


def install() -> bool:
    """Download the pinned model, verify it, then check for the model runner."""
    from huggingface_hub.constants import HF_HUB_CACHE
    from huggingface_hub.errors import RepositoryNotFoundError

    try:
        resolve_gguf_path(local_files_only=True)
        print("The model is already downloaded and verified.")
    except (OSError, ValueError):
        size = DEFAULT_GGUF_BYTES / 1e9
        folder = next(p for p in _parents(HF_HUB_CACHE) if p.exists())
        free = shutil.disk_usage(folder).free
        if free < DEFAULT_GGUF_BYTES * 1.1:
            raise ValueError(
                f"The model needs {size:.1f} GB, but only {free / 1e9:.1f} GB is free "
                f"in {folder}."
            ) from None
        print(f"Downloading the model ({size:.1f} GB). This can take a while.")
        print("If it stops, run the same command to continue.")
        try:
            resolve_gguf_path()
        except RepositoryNotFoundError:
            raise ValueError(
                f"The model {DEFAULT_GGUF_REPO} is not available to you. If it is "
                "private, sign in with: hf auth login"
            ) from None
        print("Downloaded and verified.")
    return status()


def _parents(path):
    from pathlib import Path

    current = Path(path).expanduser()
    return [current, *current.parents]
