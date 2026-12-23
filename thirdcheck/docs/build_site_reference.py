"""Write the website's test and data pages from the packaged catalog.

Run from the thirdcheck folder: python docs/build_site_reference.py
Add --check to only confirm that the pages are up to date.
"""

import re
import sys
from pathlib import Path

from thirdcheck import load_catalog
from thirdcheck.app.procedure_runner import PROCEDURE_SPECS, sample_csv_downloads

SITE = Path(__file__).resolve().parents[2] / "website"


def text(value):
    return re.sub(r"([{}<>|])", r"\\\1", str(value))


def tests_page(tests):
    automated = [test for test in tests if test["implementation"] == "implemented"]
    lines = [
        "---", 'title: "TCPA tests"',
        f'description: "All {len(tests)} proposed tests, and which have automated checks."', "---", "",
        f"ThirdCheck proposes {len(tests)} tests. **{len(automated)} have automated checks** on data you supply, "
        f"and {len(tests) - len(automated)} are done entirely by the auditor. Many automated tests also need your judgment.", "",
        "| Test | Title | Automated check |", "| --- | --- | --- |",
    ]
    lines += [f"| {t['id']} | {text(t['title'])} | {'Yes' if t in automated else 'Auditor only'} |" for t in tests]
    lines += ["", "## Test details", "", "<AccordionGroup>"]
    for t in tests:
        lines += [f'  <Accordion title="{t["id"]} · {text(t["title"])}">',
                  f"    **Objective:** {text(t['objective'])}", "",
                  f"    **Applies to:** {text(t['applicability'])}", "",
                  f"    **Basis:** {text(t['provision'])}", "", "    **Steps**", ""]
        lines += [f"    {n}. {text(step)}" for n, step in enumerate(t["steps"], 1)]
        lines += ["", f"    **Limits:** {text(t['limitation'])}", "  </Accordion>"]
    return "\n".join([*lines, "</AccordionGroup>", ""])


def data_page(tests):
    lines = [
        "---", 'title: "Prepare your data"', 'description: "File rules, and the columns each test needs."', "---", "",
        "<Warning>\nUse fictional data only in this version. The easiest way to start is with the practice files, which you can download inside each test.\n</Warning>", "",
        "## File rules", "",
        "- Use **CSV or Excel (.xlsx)**, up to 20 MB per file.",
        "- In Excel, only the **first worksheet** is read. Use values, not formulas.",
        "- Put column names in the first row. If yours differ, you can match them to the expected fields after uploading.",
        "- Include a UTC offset with every date and time, such as `2026-10-09T07:59:00-04:00`.",
        "- Give every record its own ID, and store IDs as text.", "",
        "## Columns for each test", "",
        "Practice files show the expected layout. Required columns are listed first.", "", "<AccordionGroup>",
    ]
    for t in tests:
        spec = PROCEDURE_SPECS.get(t["id"])
        files = sample_csv_downloads(t["id"]) if t["implementation"] == "implemented" else []
        if not spec or not files:
            continue
        lines += [f'  <Accordion title="{t["id"]} · {text(t["title"])}">']
        groups = [("Main file", spec["primary_fields"])]
        if spec.get("supporting_fields"):
            groups.append((spec.get("supporting_label") or "Supporting file", spec["supporting_fields"]))
        groups += [(extra.get("label") or extra["table"], extra["fields"]) for extra in spec.get("extra_files", [])]
        for label, fields in groups:
            required = ", ".join(f"`{name}`" for name, _, needed in fields if needed)
            optional = ", ".join(f"`{name}`" for name, _, needed in fields if not needed)
            lines += [f"    **{text(label)}**", "", f"    - Required: {required or 'none'}"]
            lines += [f"    - Optional: {optional}"] if optional else []
            lines += [""]
        lines += ["    Practice files: " + ", ".join(f"`{name}`" for _, name, _ in files), "  </Accordion>"]
    return "\n".join([*lines, "</AccordionGroup>", ""])


def main():
    tests = load_catalog()["tests"]
    pages = {"tcpa-tests.mdx": tests_page(tests), "prepare-data.mdx": data_page(tests)}
    if "--check" in sys.argv:
        stale = [name for name, body in pages.items() if (SITE / name).read_text(encoding="utf-8") != body]
        if stale:
            raise SystemExit("Run docs/build_site_reference.py to update: " + ", ".join(stale))
        return
    for name, body in pages.items():
        (SITE / name).write_text(body, encoding="utf-8")


if __name__ == "__main__":
    main()
