"""Optional data connections, each installed only by the people who use it."""
import importlib
import shutil
import subprocess
import sys
from importlib.util import find_spec

# Name, module to look for, and requirement. Keep requirements in step with pyproject.toml.
CONNECTORS = {
    "snowflake": ("Snowflake", "snowflake.connector", "snowflake-connector-python>=3.15,<5"),
    "databricks": ("Databricks", "databricks.sql", "databricks-sql-connector>=3.3,<5"),
}


def connector_installed(module):
    try:
        return find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def install_help(title, name):
    return (
        f"**The {title} connection is not installed.** You only need it to read data from {title}. "
        "CSV and Excel uploads work without it.\n\nTo add it, stop ThirdCheck, run "
        f"`thirdcheck setup --connect {name} --no-ai`, then start it again."
    )


def install_command(names):
    requirements = [CONNECTORS[name][2] for name in names]
    # Recent versions of cryptography have no ready-made file for Intel Macs, and
    # building one needs developer tools. This chooses the newest ready-made version.
    options = ["--only-binary", "cryptography", *requirements]
    if find_spec("pip"):
        return [sys.executable, "-m", "pip", "install", "--quiet",
                "--disable-pip-version-check", *options]
    if uv := shutil.which("uv"):
        return [uv, "pip", "install", "--quiet", "--python", sys.executable, *options]
    raise ValueError(
        "This Python environment has no pip, so ThirdCheck cannot add connections. "
        "Install these packages in it yourself: " + ", ".join(requirements)
    )


def install_connectors(names):
    """Add the chosen connections to the environment ThirdCheck runs in."""
    missing = [name for name in names if not connector_installed(CONNECTORS[name][1])]
    for name in names:
        if name not in missing:
            print(f"{CONNECTORS[name][0]}: already installed.")
    if not missing:
        return
    titles = " and ".join(CONNECTORS[name][0] for name in missing)
    print(f"Installing the {titles} connection. This can take a minute.", flush=True)
    failed = subprocess.run(install_command(missing), check=False).returncode
    importlib.invalidate_caches()
    if failed or not all(connector_installed(CONNECTORS[name][1]) for name in missing):
        raise ValueError(
            f"Could not install the {titles} connection. The messages above say why. "
            "Your network may block it. CSV and Excel uploads still work."
        )
    print(f"{titles}: installed.")
