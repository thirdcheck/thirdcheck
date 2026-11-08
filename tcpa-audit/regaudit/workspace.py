"""File adapters and review exports used by the auditor interface.

Uploaded data is kept in the browser's server-side session. No shared cache or
automatic disk persistence is used. Review notes never replace engine results.
"""

from __future__ import annotations

import csv
import json
from datetime import date, datetime, timezone
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

from .catalog import list_tests
from .cli import reject_constant, render_report, strict_object
from .engine import instant, prepare

TEST_IDS = [test["id"] for test in list_tests(implemented_only=True)]
TABLE_FIELDS = {
    "communications": [
        "id",
        "caller_id",
        "recipient_id",
        "channel",
        "purpose",
        "occurred_at",
        "evidence_ref",
        "required_consent",
        "recipient_timezone",
        "timezone_evidence_ref",
    ]
    + [
        field
        for test in TEST_IDS
        for field in (f"{test}_decision", f"{test}_evidence_ref")
    ],
    "consents": [
        "id",
        "caller_id",
        "recipient_id",
        "channels",
        "purposes",
        "valid_from",
        "valid_to",
        "level",
        "review_status",
        "evidence_ref",
    ],
    "suppressions": [
        "id",
        "caller_id",
        "recipient_id",
        "channels",
        "purposes",
        "valid_from",
        "valid_to",
        "evidence_ref",
    ],
    "dnc_checks": [
        "id",
        "contact_id",
        "snapshot_at",
        "checked_at",
        "is_listed",
        "exception_status",
        "exception_evidence_ref",
        "evidence_ref",
    ],
}


def read_json(data: bytes) -> dict:
    return json.loads(
        data.decode("utf-8-sig"),
        object_pairs_hook=strict_object,
        parse_constant=reject_constant,
    )


def validate_bundle(bundle: dict) -> None:
    prepare(bundle)
    reconciliation = bundle.get("reconciliation", {})
    if not isinstance(reconciliation, dict):
        raise ValueError("reconciliation must be an object")
    expected = reconciliation.get("expected_contacts")
    if expected is not None and (type(expected) is not int or expected < 0):
        raise ValueError("Expected contact count must be a nonnegative integer")


def read_table(data: bytes, filename: str) -> tuple[list[str], list[dict]]:
    """Read CSV or the first worksheet; preserve text identifiers and reject ambiguity."""
    if filename.lower().endswith(".csv"):
        rows = list(csv.reader(StringIO(data.decode("utf-8-sig"))))
    elif filename.lower().endswith(".xlsx"):
        from openpyxl import load_workbook

        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False)
        try:
            sheet = workbook.worksheets[0]
            rows = []
            for cells in sheet.iter_rows():
                if any(cell.data_type == "f" for cell in cells):
                    raise ValueError(
                        "Upload values rather than formulas; retain timezone offsets as text."
                    )
                rows.append(
                    ["" if cell.value is None else str(cell.value) for cell in cells]
                )
        finally:
            workbook.close()
    else:
        raise ValueError("Choose a .csv or .xlsx file")
    if not rows:
        raise ValueError("The file has no header row")
    headers = [str(value).strip() for value in rows[0]]
    if not all(headers) or len(set(headers)) != len(headers):
        raise ValueError("Column headings must be nonempty and unique")
    records = []
    for number, values in enumerate(rows[1:], 2):
        if not any(str(value).strip() for value in values):
            continue
        if len(values) != len(headers):
            raise ValueError(
                f"Row {number}: expected {len(headers)} cells, found {len(values)}"
            )
        records.append(dict(zip(headers, [str(value).strip() for value in values])))
    return headers, records


def flatten_bundle(bundle: dict) -> dict[str, list[dict]]:
    tables = {}
    for name, fields in TABLE_FIELDS.items():
        tables[name] = []
        for record in bundle.get(name, []):
            row = {}
            for field in fields:
                if field.startswith("TCPA-"):
                    test_id, prop = field.split("_", 1)
                    scope = record.get("applicability", {})
                    decision = scope.get(test_id, {}) if isinstance(scope, dict) else {}
                    value = decision.get(prop, "") if isinstance(decision, dict) else ""
                else:
                    value = record.get(field, "")
                if isinstance(value, list):
                    value = ";".join(str(part) for part in value)
                if type(value) is bool:
                    value = "true" if value else "false"
                row[field] = "" if value is None else value
            tables[name].append(row)
    return tables


def map_rows(records: list[dict], mapping: dict[str, str]) -> list[dict]:
    selected = [source for source in mapping.values() if source]
    if len(set(selected)) != len(selected):
        raise ValueError("Map each source column to at most one field")
    return [
        {target: row.get(source, "") for target, source in mapping.items() if source}
        for row in records
    ]


def bundle_from_tables(tables: dict, completeness: dict, reconciliation: dict) -> dict:
    bundle = {
        "schema_version": "1.0",
        "completeness": completeness,
        "reconciliation": reconciliation,
    }
    for name in TABLE_FIELDS:
        converted = []
        for raw in tables.get(name, []):
            row = dict(raw)
            if name == "communications":
                row["applicability"] = {}
                for test_id in TEST_IDS:
                    row["applicability"][test_id] = {
                        "decision": row.pop(f"{test_id}_decision", "") or "unknown",
                        "evidence_ref": row.pop(f"{test_id}_evidence_ref", ""),
                    }
            if name in {"consents", "suppressions"}:
                for field in ("channels", "purposes"):
                    row[field] = [
                        part.strip()
                        for part in row.get(field, "").split(";")
                        if part.strip()
                    ]
                row["valid_to"] = row.get("valid_to") or None
            if name == "dnc_checks":
                flag = row.get("is_listed", "").lower()
                if flag not in {"true", "false", ""}:
                    raise ValueError(
                        "is_listed must be true or false (blank remains missing evidence)"
                    )
                row["is_listed"] = {"true": True, "false": False, "": None}[flag]
            converted.append(row)
        bundle[name] = converted
    validate_bundle(bundle)
    return bundle


def csv_bytes(rows: list[dict], fields: list[str]) -> bytes:
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        safe = {}
        for key in fields:
            value = row.get(key, "")
            if isinstance(value, (list, dict)):
                value = json.dumps(value, ensure_ascii=False)
            # Keep exported reviewer notes from being interpreted as spreadsheet formulas.
            if isinstance(value, str) and value.lstrip().startswith(
                ("=", "+", "-", "@")
            ):
                value = "'" + value
            safe[key] = value
        writer.writerow(safe)
    return stream.getvalue().encode("utf-8-sig")


def templates_zip(bundle: dict | None = None) -> bytes:
    data = BytesIO()
    tables = flatten_bundle(bundle) if bundle else {}
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        for name, fields in TABLE_FIELDS.items():
            archive.writestr(f"{name}.csv", csv_bytes(tables.get(name, []), fields))
        archive.writestr(
            "READ-ME.txt",
            "One row per record. Keep identifiers and offset timestamps as text.\n"
            "Use semicolons for channels and purposes. DNC is_listed: true or false.\n"
            "Applicability decisions: yes, no, unknown; yes/no require evidence references.\n"
            "Blank applicability stays unknown. Supporting-table completeness is entered in the app.\n"
            "Example rows, if included, are entirely fictional.\n",
        )
    return data.getvalue()


def period_issues(bundle: dict, start: date, end: date) -> list[str]:
    if start > end:
        return ["Audit start must be on or before audit end."]
    issues = []
    outside = []
    for row in bundle["communications"]:
        try:
            at = instant(row.get("occurred_at"))
        except ValueError:
            continue  # Engine surfaces invalid timestamps as missing evidence.
        if not start <= at.date() <= end:
            outside.append(row["id"])
    if outside:
        issues.append(
            f"{len(outside)} contact(s) fall outside the audit period (UTC). Adjust the period or your source extract; no records have been silently removed."
        )
    return issues


def readiness(bundle: dict) -> list[dict]:
    validate_bundle(bundle)
    rows = []
    n = len(bundle["communications"])
    rows.append(
        {
            "Check": "Communication population",
            "State": "Ready" if n else "Blocked",
            "Detail": f"{n} supplied contacts",
        }
    )
    recon = bundle.get("reconciliation", {})
    matches = recon.get("expected_contacts") == n and bool(recon.get("evidence_ref"))
    rows.append(
        {
            "Check": "Independent count reconciliation",
            "State": "Count match only" if matches else "Needs attention",
            "Detail": "Source completeness still requires auditor validation.",
        }
    )
    for table in ("consents", "suppressions", "dnc_checks"):
        statement = bundle.get("completeness", {}).get(table, {})
        ready = statement.get("complete") is True and bool(
            statement.get("evidence_ref")
        )
        rows.append(
            {
                "Check": table.replace("_", " ").title(),
                "State": "Declared complete" if ready else "Missing declaration",
                "Detail": f"{len(bundle.get(table, []))} records; dependent checks need an evidenced completeness declaration.",
            }
        )
    return rows


def review_record(
    test_id: str, contact_id: str, disposition: str, reviewer: str, note: str
) -> dict:
    if disposition not in {
        "Open",
        "Confirmed exception",
        "Explained / no finding",
        "More evidence needed",
    }:
        raise ValueError("Unknown review disposition")
    if not reviewer.strip() or not note.strip():
        raise ValueError("Enter a reviewer name and rationale before saving.")
    return {
        "test_id": test_id,
        "contact_id": contact_id,
        "disposition": disposition,
        "reviewer": reviewer.strip(),
        "note": note.strip(),
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }


def export_workpapers(
    report: dict,
    bundle: dict,
    engagement: dict,
    reviews: list[dict],
    history: list[dict],
) -> bytes:
    data = BytesIO()
    with ZipFile(data, "w", ZIP_DEFLATED) as archive:
        archive.writestr("audit.json", json.dumps(report, indent=2))
        archive.writestr("audit.md", render_report(report))
        archive.writestr("input.json", json.dumps(bundle, indent=2))
        archive.writestr(
            "engagement.json", json.dumps(engagement, indent=2, default=str)
        )
        archive.writestr("review-notes.json", json.dumps(reviews, indent=2))
        archive.writestr("review-history.json", json.dumps(history, indent=2))
        archive.writestr(
            "results.csv",
            csv_bytes(
                report["results"],
                ["test_id", "contact_id", "status", "reason", "evidence_refs"],
            ),
        )
        archive.writestr(
            "review-notes.csv",
            csv_bytes(
                reviews,
                [
                    "test_id",
                    "contact_id",
                    "disposition",
                    "reviewer",
                    "note",
                    "saved_at",
                ],
            ),
        )
    return data.getvalue()
