"""Load bundled, versioned regulation packs without network access."""

from __future__ import annotations

import json
from importlib.resources import files


def load_catalog(regulation: str = "tcpa") -> dict:
    if regulation.lower() != "tcpa":
        raise ValueError(f"Unsupported regulation: {regulation}; available: tcpa")
    return json.loads(files("thirdcheck").joinpath("packs/tcpa.json").read_text())


def list_tests(
    regulation: str = "tcpa",
    automation: str | None = None,
    implemented_only: bool = False,
) -> list[dict]:
    tests = load_catalog(regulation)["tests"]
    if automation is not None:
        if automation not in {"deterministic", "hybrid", "manual"}:
            raise ValueError("automation must be deterministic, hybrid, or manual")
        tests = [test for test in tests if test["automation"] == automation]
    if implemented_only:
        tests = [test for test in tests if test["implementation"] == "implemented"]
    return tests
