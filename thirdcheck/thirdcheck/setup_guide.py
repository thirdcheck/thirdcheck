"""Ask what this person needs, then install only that."""

from __future__ import annotations

import sys

from .app.connector_addons import CONNECTORS, connector_installed, install_connectors

CHOICES = {
    "1": ("CSV or Excel files (nothing extra)", ()),
    "2": ("Snowflake", ("snowflake",)),
    "3": ("Databricks", ("databricks",)),
    "4": ("Snowflake and Databricks", ("snowflake", "databricks")),
}
CONNECT_OPTIONS = {
    "none": (),
    "snowflake": ("snowflake",),
    "databricks": ("databricks",),
    "both": ("snowflake", "databricks"),
}


def ask(question: str, answers: dict, default: str):
    """Repeat a question until the answer is one of the choices."""
    while True:
        try:
            answer = input(question).strip().lower() or default
        except EOFError:
            answer = default
        if answer in answers:
            return answers[answer]
        print(f"Please type one of: {', '.join(answers)}")


def ask_connections() -> tuple[str, ...]:
    print("Where is your data?")
    for number, (label, _) in CHOICES.items():
        print(f"  {number}. {label}")
    print("Not sure? Choose 1. You can run this again to add a connection.")
    return ask("Choose 1-4 [1]: ", {key: names for key, (_, names) in CHOICES.items()}, "1")


def ask_ai() -> bool:
    print("\nAI suggestions help you read messages in two of the tests (TCPA-03 and TCPA-07).")
    print("The model runs on this computer, so your messages stay here. It is a 4.3 GB download.")
    yes_no = {"y": True, "yes": True, "n": False, "no": False}
    return ask("Set up AI suggestions? [Y/n]: ", yes_no, "y")


def check() -> bool:
    """Show what is ready. Never downloads anything."""
    from .ai import install

    for title, module, _ in CONNECTORS.values():
        print(f"{title}: {'installed' if connector_installed(module) else 'not installed (optional)'}")
    return install.status()


def run(connect: str | None = None, ai: bool | None = None, anyway: bool = False) -> int:
    """Set up this computer. Options given on the command line are not asked again."""
    from .ai import install

    interactive = sys.stdin is not None and sys.stdin.isatty()
    if connect is not None:
        connections = CONNECT_OPTIONS[connect]
    else:
        connections = ask_connections() if interactive else ()
    if ai is None and not anyway:
        too_small = install.memory_problem()
        if too_small:
            print(f"\nSkipping AI suggestions. {too_small}")
            ai = False
        else:
            ai = ask_ai() if interactive else True
    if connections:
        print()
        install_connectors(connections)
    if ai is not False:
        print()
        try:
            install.setup(anyway)
        except Exception as exc:  # Libraries that download files raise many kinds of error.
            print(f"\nAI suggestions are not set up. {exc}", file=sys.stderr)
            print("The rest of ThirdCheck works. To start it, run: thirdcheck app\n"
                  "To try AI again, run: thirdcheck setup")
            return 1
    print("\nAll set. To start, run: thirdcheck app")
    for name in connections:
        print(f"Then sign in under Data Connectors > {CONNECTORS[name][0]} in the left sidebar.")
    return 0
