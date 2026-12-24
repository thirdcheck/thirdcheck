"""Optional data connections, each installed only by the people who use it."""
from importlib.util import find_spec


def connector_installed(module):
    try:
        return find_spec(module) is not None
    except ModuleNotFoundError:
        return False


def install_help(title, extra):
    return (
        f"**The {title} add-on is not installed.** You only need it to read data from {title}. "
        "CSV and Excel uploads work without it.\n\nTo add it, stop ThirdCheck, run "
        f"`python -m pip install --pre \"thirdcheck[app,{extra}]\"`, then start it again."
    )
