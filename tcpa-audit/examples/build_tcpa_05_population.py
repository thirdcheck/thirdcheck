"""Build the fictional 2026 TCPA-05 consents, form versions, and signature logs."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent
UTC = ZoneInfo("UTC")

CONSENT_COUNT = 1200
FORM_COUNT = 1200
SIGNATURE_COUNT = 1200

CONSENT_FIELDS = [
    "id",
    "caller_id",
    "recipient_id",
    "channels",
    "purposes",
    "valid_from",
    "valid_to",
    "level",
    "review_status",
    "form_version_id",
    "signature_log_id",
    "evidence_ref",
]
FORM_FIELDS = [
    "id",
    "effective_from",
    "effective_to",
    "disclosure_review_status",
    "evidence_ref",
]
SIGNATURE_FIELDS = [
    "id",
    "consent_id",
    "signed_at",
    "evidence_ref",
]

CALLERS = ("NCB-RETAIL-01", "NCB-CARD-01", "NCB-MORT-01", "NCB-AUTO-01")
CHANNELS = ("voice", "sms", "voice;sms")
PURPOSES = ("marketing", "servicing", "collections")


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name: str, fields: list[str], rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def form_id(n: int) -> str:
    return f"FORM-NCB-{n:04d}"


def consent_id(n: int) -> str:
    return f"NCB-05-{n:04d}"


def signature_id(n: int) -> str:
    return f"SIG-NCB-{n:04d}"


def build_forms() -> list[dict]:
    forms = []
    for n in range(1, FORM_COUNT + 1):
        row = {
            "id": form_id(n),
            "effective_from": "2025-01-01",
            "effective_to": "2027-01-01",
            "disclosure_review_status": "approved",
            "evidence_ref": f"form-register://{form_id(n)}",
        }
        if n <= 20:
            row["disclosure_review_status"] = "pending"
        elif n <= 40:
            row["effective_from"] = "2025-01-01"
            row["effective_to"] = "2026-06-01"
        elif n <= 50:
            row["effective_from"] = "2026-11-01"
            row["effective_to"] = "2027-06-01"
        elif 51 <= n <= 99 and n % 17 == 0:
            row["effective_from"] = "2026-03-01"
            row["effective_to"] = "2026-12-01"
        forms.append(row)
    return forms


def consent_start(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    month = 1 + ((n - 1) // 28) % 10
    hour = 13 + (n % 6)
    minute = (n * 3) % 60
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict], list[dict]]:
    forms = build_forms()
    consents = []
    signatures = []
    sig_n = 0

    def add_signature(consent: dict, signed_at: datetime) -> str:
        nonlocal sig_n
        sig_n += 1
        sid = signature_id(sig_n)
        signatures.append(
            {
                "id": sid,
                "consent_id": consent["id"],
                "signed_at": stamp(signed_at),
                "evidence_ref": f"esign://{sid}",
            }
        )
        return sid

    for n in range(1, CONSENT_COUNT + 1):
        start = consent_start(n)
        written = n % 4 != 0
        current_form = form_id(100 + ((n - 1) % 900))
        row = {
            "id": consent_id(n),
            "caller_id": CALLERS[(n - 1) % len(CALLERS)],
            "recipient_id": f"NCB-R-{50000 + n:05d}",
            "channels": CHANNELS[(n - 1) % len(CHANNELS)],
            "purposes": PURPOSES[(n - 1) % len(PURPOSES)],
            "valid_from": stamp(start),
            "valid_to": "",
            "level": "written" if written else "express",
            "review_status": "approved",
            "form_version_id": current_form,
            "signature_log_id": "",
            "evidence_ref": f"consent://{consent_id(n)}",
        }

        if n <= 60:
            start = datetime(2026, 10, 1 + ((n - 1) % 28), 15, n % 60, tzinfo=UTC)
            row["valid_from"] = stamp(start)

        if n <= 12:
            row["level"] = "written"
            row["form_version_id"] = form_id(200)
            row["signature_log_id"] = add_signature(row, start + timedelta(minutes=8 + n))
        elif n <= 22:
            row["level"] = "written"
            row["form_version_id"] = form_id(201)
            row["signature_log_id"] = ""
        elif n <= 30:
            row["form_version_id"] = form_id(21 + (n - 23))
            if row["level"] == "written":
                row["signature_log_id"] = add_signature(row, start - timedelta(hours=2))
        elif n <= 36:
            row["form_version_id"] = "FORM-NCB-UNKNOWN"
            if row["level"] == "written":
                row["signature_log_id"] = add_signature(row, start - timedelta(hours=1))
        elif n <= 44:
            row["form_version_id"] = form_id(1 + (n - 37))
            if row["level"] == "written":
                row["signature_log_id"] = add_signature(row, start - timedelta(minutes=30))
        elif n <= 49:
            row["form_version_id"] = ""
            if row["level"] == "written":
                row["signature_log_id"] = add_signature(row, start - timedelta(minutes=15))
        elif n <= 53:
            row["valid_from"] = "not-a-timestamp"
            if row["level"] == "written":
                row["signature_log_id"] = add_signature(row, start - timedelta(minutes=10))
        elif n <= 60:
            row["level"] = "written"
            row["form_version_id"] = form_id(202)
            row["signature_log_id"] = add_signature(row, start)
        elif written:
            row["signature_log_id"] = add_signature(row, start - timedelta(minutes=5 + (n % 40)))

        consents.append(row)

    # Fill the signature log to the requested size with earlier captures on
    # passing consents only, so designed exceptions stay intact.
    extra_targets = [
        row
        for row in consents
        if int(row["id"].rsplit("-", 1)[-1]) > 60
        and (row["level"] == "express" or row["signature_log_id"])
    ]
    extra_i = 0
    while len(signatures) < SIGNATURE_COUNT:
        consent = extra_targets[extra_i % len(extra_targets)]
        extra_i += 1
        try:
            start = datetime.fromisoformat(consent["valid_from"].replace("Z", "+00:00"))
        except ValueError:
            start = datetime(2026, 6, 15, 15, 0, tzinfo=UTC)
        add_signature(consent, start - timedelta(days=1, minutes=extra_i % 50))

    return consents, forms, signatures


def main() -> None:
    consents, forms, signatures = build()
    for label, rows in (
        ("consents", consents),
        ("form_versions", forms),
        ("signature_logs", signatures),
    ):
        if not 1000 <= len(rows) <= 1500:
            raise SystemExit(f"Expected 1000-1500 {label} rows, generated {len(rows)}")
        if len({row['id'] for row in rows}) != len(rows):
            raise SystemExit(f"Duplicate {label} ids")
    write("tcpa-05-consents.csv", CONSENT_FIELDS, consents)
    write("tcpa-05-form-versions.csv", FORM_FIELDS, forms)
    write("tcpa-05-signature-logs.csv", SIGNATURE_FIELDS, signatures)
    print(
        f"consents={len(consents)} form_versions={len(forms)} signature_logs={len(signatures)}"
    )


if __name__ == "__main__":
    main()
