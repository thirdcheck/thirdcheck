"""Set up AI suggestions on this computer, and report what is ready."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from . import runner
from .local_model import (
    DEFAULT_GGUF_BYTES,
    DEFAULT_GGUF_REPO,
    LocalEvidenceModel,
    analyze_evidence,
    find_llama_server,
    resolve_gguf_path,
    server_url,
)

COMFORTABLE_MEMORY = 15e9  # A 16 GB computer reports slightly less on some systems.
MINIMUM_MEMORY = 11e9

# Fictional messages. The first also loads the model, so only the second is timed.
TRIAL_MESSAGES = (
    ("Please stop texting me.", "REVOCATION_SIGNAL"),
    ("Thanks, I got the statement you sent last week.", None),
)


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
        found, line = False, "Model: not downloaded"
    print(line)
    try:
        ready, line = True, f"Model runner: ready ({find_llama_server()})"
    except FileNotFoundError as exc:
        ready, line = False, f"Model runner: missing. {exc}"
    print(line)
    if found and ready:
        print("Ready. Open the app and choose TCPA-03 or TCPA-07.")
    else:
        print("To finish, run: thirdcheck setup")
    return found and ready


def setup(anyway: bool = False) -> bool:
    """Check the computer, install what is missing, then try the real model."""
    if server_url():
        return status()
    _check_computer(anyway)
    print("\nStep 1 of 3: the program that runs the model")
    if os.environ.get("THIRDCHECK_LLAMA_SERVER"):
        program = find_llama_server()
        runner.check_runner(program)
        print(f"Using your own copy: {program}")
    else:
        print(f"Installed and checked: {runner.install_runner()}")
    print("\nStep 2 of 3: the model")
    _install_model()
    print("\nStep 3 of 3: a trial with two fictional messages")
    _trial()
    print("AI suggestions are ready for TCPA-03 and TCPA-07.")
    return True


def memory_problem() -> str:
    """Why the model would probably not work here, or an empty string."""
    memory = runner.memory_bytes()
    if server_url() or not memory or memory >= MINIMUM_MEMORY:
        return ""
    return (
        f"The model needs about 16 GB of memory, and this computer has {memory / 2**30:.0f} GB. "
        "The rest of ThirdCheck works without it. To try anyway, run: thirdcheck setup --anyway"
    )


def _check_computer(anyway: bool) -> None:
    computer = runner.this_computer()
    memory = runner.memory_bytes()
    size = f" with {memory / 2**30:.0f} GB of memory" if memory else ""
    print(f"This is a {runner.NAMES.get(computer, ' '.join(computer))}{size}.")
    if not anyway and (problem := memory_problem()):
        raise ValueError(f"{problem}\nThe model was not downloaded.")
    if memory and memory < COMFORTABLE_MEMORY:
        print("The model works best with 16 GB, so it may be slow here. Close other large apps.")
    if computer == ("darwin", "x64"):
        print("AI suggestions work on Intel Macs, but are slower than on Apple chips.")


def _install_model() -> None:
    """Download the pinned model and verify it."""
    from huggingface_hub.constants import HF_HUB_CACHE
    from huggingface_hub.errors import RepositoryNotFoundError

    try:
        resolve_gguf_path(local_files_only=True)
        print("Already downloaded and verified.")
        return
    except (OSError, ValueError):
        if os.environ.get("THIRDCHECK_MODEL_PATH"):
            raise
    size = DEFAULT_GGUF_BYTES / 1e9
    cache = Path(HF_HUB_CACHE).expanduser()
    folder = next(p for p in (cache, *cache.parents) if p.exists())
    free = shutil.disk_usage(folder).free
    if free < DEFAULT_GGUF_BYTES * 1.1:
        raise ValueError(
            f"The model needs {size:.1f} GB, but only {free / 1e9:.1f} GB is free "
            f"in {folder}."
        )
    print(f"Downloading {size:.1f} GB. This can take a while.")
    print("If it stops, run the same command to continue.")
    try:
        resolve_gguf_path()
    except RepositoryNotFoundError:
        raise ValueError(
            f"The model {DEFAULT_GGUF_REPO} is not available to you. If it is "
            "private, sign in with: hf auth login"
        ) from None
    print("Downloaded and verified.")


def _trial() -> None:
    """Prove the runner and model work together, and estimate the speed."""
    print("Loading the model. This can take a few minutes the first time.")
    try:
        with LocalEvidenceModel(request_timeout=300.0) as model:
            for text, expected in TRIAL_MESSAGES:
                started = time.monotonic()
                result = analyze_evidence("TCPA-07", text, {"channel": "sms"}, model=model)
                seconds = time.monotonic() - started
                if not result.valid or expected not in (None, result.label):
                    raise ValueError(
                        "The model ran but misread a simple message, so do not use it "
                        "on this computer. Please report this in the project's Issues."
                    )
    except (OSError, RuntimeError) as exc:
        raise ValueError(f"The model did not run: {exc}") from exc
    print(f"It works. One message took {seconds:.1f} seconds, so expect roughly "
          f"{max(1, round(3600 / max(seconds, 0.1), -1)):,.0f} different messages an hour.")
