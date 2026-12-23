"""Start the Streamlit workspace from an installed copy or a source checkout."""

from __future__ import annotations

import importlib.util
import signal
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path

APP = Path(__file__).resolve().parent / "app" / "streamlit_app.py"
HOST = "127.0.0.1"
REQUIRED = ("streamlit", "pandas", "openpyxl")

# Passed on every launch so the app stays on this computer whatever folder it is
# started from. Keep in step with .streamlit/config.toml.
OPTIONS = {
    "theme.base": "light",
    "theme.primaryColor": "#087E8B",
    "theme.backgroundColor": "#F6F8FA",
    "theme.secondaryBackgroundColor": "#EDF2F5",
    "theme.textColor": "#172B3A",
    "theme.font": "sans serif",
    "server.address": HOST,
    "server.headless": "true",
    "server.maxUploadSize": "20",
    "browser.gatherUsageStats": "false",
    "client.toolbarMode": "viewer",
}


def command(port: int) -> list[str]:
    # -P keeps the current folder off the import path, so a folder that happens to
    # share a module's name cannot replace it.
    args = [sys.executable, "-P", "-m", "streamlit", "run", str(APP)]
    for name, value in {**OPTIONS, "server.port": str(port)}.items():
        args += [f"--{name}", value]
    return args


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((HOST, port)) == 0


def _open_browser(port: int, process: subprocess.Popen) -> None:
    for _ in range(120):
        if process.poll() is not None:
            return
        if port_in_use(port):
            webbrowser.open(f"http://{HOST}:{port}")
            return
        time.sleep(0.25)


def launch(port: int = 8501, browser: bool = True) -> int:
    if any(importlib.util.find_spec(name) is None for name in REQUIRED):
        raise ValueError(
            "The app needs extra components. Install them with: "
            'python -m pip install "thirdcheck[app]"'
        )
    if port_in_use(port):
        raise ValueError(
            f"Port {port} is already in use, perhaps by another ThirdCheck window. "
            f"Close it, or choose another: thirdcheck app --port {port + 1}"
        )
    from .app.engagement_store import data_directory

    print(f"Starting ThirdCheck at http://{HOST}:{port}")
    print(f"Your work is saved, unencrypted, in {data_directory().resolve()}")
    print("Early version: use fictional data only. Press Ctrl+C to stop.")
    process = subprocess.Popen(command(port))
    # Closing this command also closes the app, so it never keeps running unseen.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if browser:
        threading.Thread(
            target=_open_browser, args=(port, process), daemon=True
        ).start()
    try:
        return process.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait()
