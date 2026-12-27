"""Command-line audit planning and evidence export."""

from __future__ import annotations

import argparse
import json
import sys
from importlib.resources import files
from pathlib import Path

from . import __version__
from .catalog import list_tests, load_catalog
from .engine import run_audit


def cell(value: object) -> str:
    return (
        str(value)
        .replace("|", "\\|")
        .replace("\n", " ")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


COUNT_CHECK = {
    "EMPTY_POPULATION": "no records were supplied",
    "UNRECONCILED": "record count not compared with an independent total",
    "COUNT_MATCH_ONLY": "record count matches the independent total supplied",
    "COUNT_MISMATCH": "record count does NOT match the independent total supplied",
}


def render_report(report: dict, single_test: str | None = None) -> str:
    """Describe a run. With single_test, leave out tests that this run did not cover."""
    coverage = [item for item in report["coverage"] if single_test in (None, item["test_id"])]
    limitations = [item for item in report["limitations"]
                   if not single_test or "catalog procedures were not selected" not in item]
    reconciliation = report["population"]["count_reconciliation"]
    if single_test:
        reconciliation = COUNT_CHECK.get(reconciliation, reconciliation)
        limitations.append(f"This workpaper covers only {single_test}. See engagement-report.html for the other tests.")
    lines = [
        "# Regulatory audit analytical workpaper",
        "",
        f"Pack: {report['pack_version']}. Generated: {report['generated_at']}.",
        "",
        "These are analytical dispositions, not a legal or audit opinion.",
        "",
        f"Supplied contacts: {report['population']['supplied_contacts']}. "
        f"Reconciliation: {reconciliation}.",
        f"Unique contacts with potential exceptions: {report['unique_contacts_with_potential_exceptions']}.",
        "Full-population assurance: NOT_ESTABLISHED.",
        "",
        "## Rule versions and held results",
        *[f"- {key}: " + ", ".join(f"{v} ({n})" for v, n in versions.items())
          for key, versions in report.get("rules_used", {}).items()],
        "",
        "## Procedure coverage",
        "",
        "| Test | Execution | No exception | Potential exception | Insufficient data | Review required | Not applicable | Assessment coverage |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in coverage:
        counts = item["counts"]
        fraction = item["assessment_coverage"]
        percent = f"{fraction:.1%}" if fraction is not None else "—"
        numbers = " | ".join(
            str(counts[key])
            for key in (
                "NO_EXCEPTION",
                "POTENTIAL_EXCEPTION",
                "INSUFFICIENT_DATA",
                "REVIEW_REQUIRED",
                "NOT_APPLICABLE",
            )
        )
        lines.append(
            f"| {item['test_id']} {cell(item['title'])} | {item['execution']} | {numbers} | {percent} |"
        )
    lines += [
        "",
        "Coverage = (no exception + potential exception) / (supplied contacts − evidenced exclusions). "
        "Unresolved applicability and missing data remain in the denominator. Procedure-only tests have no percentage.",
        "",
        "## Record dispositions",
        "",
        "| Test | Subject type | Subject | Disposition | Reason | Evidence references |",
        "|---|---|---|---|---|---|",
    ]
    for item in report["results"]:
        lines.append(
            "| "
            + " | ".join(
                cell(value)
                for value in (
                    item["test_id"],
                    item.get("subject_type", "communication"),
                    item.get("subject_id", item.get("contact_id", "")),
                    item["status"],
                    item["reason"],
                    "; ".join(item["evidence_refs"]),
                )
            )
            + " |"
        )
    lines += [
        "",
        "## Reproduction",
        "",
        f"- Input SHA-256 (canonical JSON): `{report['input_sha256']}`",
        f"- Pack SHA-256 (canonical JSON): `{report['pack_sha256']}`",
        f"- Code SHA-256: `{report['code_sha256']}`",
        "",
        "Retain the original extracts, normalization code, artifacts and environment alongside this workpaper. "
        "Hashes identify content; they do not authenticate evidence.",
        "",
        "## Limitations",
        "",
    ]
    lines += [f"- {item}" for item in limitations]
    return "\n".join(lines) + "\n"


def strict_object(pairs: list) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"Duplicate JSON key: {key}")
        obj[key] = value
    return obj


def reject_constant(value: str) -> None:
    raise ValueError(f"Nonstandard JSON number: {value}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Plan and execute evidence-first regulatory audit procedures"
    )
    sub = parser.add_subparsers(dest="command", required=True)
    catalog = sub.add_parser(
        "catalog", help="List proposed audit tests and implementation status"
    )
    catalog.add_argument("--regulation", default="tcpa")
    catalog.add_argument("--automation", choices=["deterministic", "hybrid", "manual"])
    catalog.add_argument("--implemented", action="store_true")
    catalog.add_argument("--json", action="store_true")
    show = sub.add_parser(
        "show", help="Show detailed test steps and evidence requirements"
    )
    show.add_argument("test_id")
    run = sub.add_parser(
        "run", help="Run implemented checks against a normalized JSON bundle"
    )
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--output", type=Path, default=Path("audit-output"))
    reproduce = sub.add_parser(
        "reproduce",
        help="Re-run a saved bundle and compare dispositions with a saved workpaper",
    )
    reproduce.add_argument("--input", type=Path, required=True)
    reproduce.add_argument("--report", type=Path, required=True)
    app = sub.add_parser("app", help="Open the auditor workspace in your browser")
    app.add_argument("--port", type=int, default=8501)
    app.add_argument(
        "--no-browser", action="store_true", help="Do not open a browser window"
    )
    setup = sub.add_parser(
        "setup", help="Choose data connections and set up AI suggestions"
    )
    setup.add_argument(
        "--check", action="store_true", help="Show what is ready without downloading"
    )
    setup.add_argument(
        "--connect",
        choices=["none", "snowflake", "databricks", "both"],
        help="Data connection to add, instead of being asked",
    )
    setup.add_argument(
        "--ai",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="Set up AI suggestions or skip them, instead of being asked",
    )
    setup.add_argument(
        "--anyway", action="store_true", help="Set up AI even with little memory"
    )
    sample = sub.add_parser("sample", help="Save the fictional sample audit to a file")
    sample.add_argument("--output", type=Path, default=Path("tcpa-bank.json"))
    parser.add_argument(
        "--version", action="version", version=f"thirdcheck {__version__}"
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "catalog":
            tests = list_tests(args.regulation, args.automation, args.implemented)
            if args.json:
                print(json.dumps(tests, indent=2))
            else:
                for test in tests:
                    print(
                        f"{test['id']}  {test['automation']:13}  {test['implementation']:14}  {test['title']}"
                    )
        elif args.command == "app":
            from .launcher import launch

            return launch(args.port, browser=not args.no_browser)
        elif args.command == "setup":
            from . import setup_guide

            try:
                from .ai import install  # noqa: F401
            except ModuleNotFoundError as exc:
                raise ValueError(
                    "Part of ThirdCheck is missing. Repair it with: "
                    "python -m pip install --upgrade thirdcheck"
                ) from exc
            if args.check:
                return 0 if setup_guide.check() else 1
            return setup_guide.run(args.connect, args.ai, args.anyway)
        elif args.command == "sample":
            if args.output.exists():
                raise ValueError(f"{args.output} already exists; choose another --output")
            source = files("thirdcheck").joinpath("examples/tcpa-bank.json")
            args.output.write_bytes(source.read_bytes())
            print(f"Saved the fictional sample audit to {args.output}")
        elif args.command == "show":
            matches = [
                test
                for test in load_catalog()["tests"]
                if test["id"] == args.test_id.upper()
            ]
            if not matches:
                raise ValueError(f"Unknown test: {args.test_id}")
            print(json.dumps(matches[0], indent=2))
        elif args.command == "reproduce":
            bundle = json.loads(
                args.input.read_text(encoding="utf-8"),
                object_pairs_hook=strict_object,
                parse_constant=reject_constant,
            )
            saved = json.loads(
                args.report.read_text(encoding="utf-8"),
                object_pairs_hook=strict_object,
                parse_constant=reject_constant,
            )
            fresh = run_audit(bundle)
            compared = (
                "results",
                "summary",
                "coverage",
                "selected_test_ids",
                "input_sha256",
                "pack_sha256",
                "code_sha256",
            )
            if any(fresh.get(key) != saved.get(key) for key in compared):
                raise ValueError(
                    "Reproduced dispositions do not match the saved workpaper"
                )
            print("Reproduction matched the saved workpaper.")
        else:
            if args.input.resolve() in {
                (args.output / name).resolve() for name in ("audit.json", "audit.md")
            }:
                raise ValueError("Output would overwrite the evidence input")
            bundle = json.loads(
                args.input.read_text(encoding="utf-8"),
                object_pairs_hook=strict_object,
                parse_constant=reject_constant,
            )
            report = run_audit(bundle)
            args.output.mkdir(parents=True, exist_ok=True)
            (args.output / "audit.json").write_text(
                json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8"
            )
            (args.output / "audit.md").write_text(
                render_report(report), encoding="utf-8"
            )
            print(
                f"Processed {report['population']['supplied_contacts']} contacts; "
                f"{report['unique_contacts_with_potential_exceptions']} have potential exceptions."
            )
            print(f"Workpapers: {args.output.resolve()}")
        return 0
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    except (ValueError, OSError) as exc:
        print(f"thirdcheck: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
