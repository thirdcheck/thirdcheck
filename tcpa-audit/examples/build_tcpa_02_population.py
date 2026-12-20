"""Build the fictional October 2026 TCPA-02 population and independent control totals."""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent
CHICAGO = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")

COMM_FIELDS = [
    "id",
    "source_system",
    "caller_id",
    "recipient_id",
    "channel",
    "purpose",
    "attempt_result",
    "occurred_at",
    "evidence_ref",
]
CTRL_FIELDS = [
    "id",
    "source_system",
    "caller_id",
    "day",
    "channel",
    "expected_count",
    "evidence_ref",
]


def stamp(local: datetime) -> str:
    return local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name: str, fields: list[str], rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def contact(
    *,
    contact_id: str,
    source: str,
    caller: str,
    recipient: str,
    channel: str,
    purpose: str,
    result: str,
    local: datetime,
    evidence: str,
) -> dict:
    return {
        "id": contact_id,
        "source_system": source,
        "caller_id": caller,
        "recipient_id": recipient,
        "channel": channel,
        "purpose": purpose,
        "attempt_result": result,
        "occurred_at": stamp(local),
        "evidence_ref": evidence,
    }


def control(control_id: str, source: str, caller: str, day: str, channel: str, expected: int, evidence: str) -> dict:
    return {
        "id": control_id,
        "source_system": source,
        "caller_id": caller,
        "day": day,
        "channel": channel,
        "expected_count": expected,
        "evidence_ref": evidence,
    }


def build() -> tuple[list[dict], list[dict]]:
    contacts: list[dict] = []
    controls: list[dict] = []
    seq = 1

    def next_id(prefix: str) -> str:
        nonlocal seq
        value = f"{prefix}-{seq:04d}"
        seq += 1
        return value

    # Genesys retail dialer: ordinary weekday volume, plus designed exceptions.
    # 20 normal weekdays x 32, plus Oct 9 (20), Oct 16 (32), two Saturdays (16),
    # and two timezone-boundary records = 710 Genesys rows.
    genesys_days = [
        date(2026, 10, d)
        for d in range(1, 31)
        if date(2026, 10, d).weekday() < 5
    ]
    for day in genesys_days:
        day_s = day.isoformat()
        if day == date(2026, 10, 9):
            # Source report says 32 attempts; extract contains 20.
            emit, expected = 20, 32
        elif day == date(2026, 10, 16):
            emit, expected = 31, 32  # last row is duplicated below, so 32 rows
        else:
            emit, expected = 32, 32
        day_rows = []
        for n in range(emit):
            local = datetime(day.year, day.month, day.day, 8 + (n // 6), 5 + (n % 6) * 8, tzinfo=CHICAGO)
            cid = next_id("NCB-G")
            purpose = "servicing" if n % 5 == 0 else "marketing"
            result = "no_answer" if n % 4 == 1 else "connected"
            evidence = "" if day == date(2026, 10, 22) and n == 2 else f"genesys://attempt/{cid}"
            row = contact(
                contact_id=cid,
                source="GENESYS-OUTBOUND",
                caller="NCB-RETAIL-01",
                recipient=f"NCB-R-{10000 + seq:05d}",
                channel="voice",
                purpose=purpose,
                result=result,
                local=local,
                evidence=evidence,
            )
            day_rows.append(row)
            contacts.append(row)
        if day == date(2026, 10, 16):
            dup = dict(day_rows[-1])
            dup["id"] = next_id("NCB-G")
            dup["evidence_ref"] = f"genesys://attempt/{dup['id']}"
            contacts.append(dup)
        controls.append(
            control(
                f"CTRL-G-{day_s}",
                "GENESYS-OUTBOUND",
                "NCB-RETAIL-01",
                day_s,
                "voice",
                expected,
                f"genesys://daily-control/{day_s}",
            )
        )

    # Saturday servicing on the retail dialer, fully reconciled.
    for day in (date(2026, 10, 3), date(2026, 10, 10)):
        day_s = day.isoformat()
        for n in range(8):
            local = datetime(day.year, day.month, day.day, 11, 5 + n * 5, tzinfo=CHICAGO)
            cid = next_id("NCB-G")
            contacts.append(
                contact(
                    contact_id=cid,
                    source="GENESYS-OUTBOUND",
                    caller="NCB-RETAIL-01",
                    recipient=f"NCB-R-{20000 + seq:05d}",
                    channel="voice",
                    purpose="servicing",
                    result="connected",
                    local=local,
                    evidence=f"genesys://attempt/{cid}",
                )
            )
        controls.append(
            control(
                f"CTRL-G-{day_s}",
                "GENESYS-OUTBOUND",
                "NCB-RETAIL-01",
                day_s,
                "voice",
                8,
                f"genesys://daily-control/{day_s}",
            )
        )

    # Timezone boundary records. Chicago local dates differ from the UTC dates.
    late = datetime(2026, 10, 31, 23, 15, tzinfo=CHICAGO)  # 2026-11-01T04:15:00Z
    early = datetime(2026, 9, 30, 22, 40, tzinfo=CHICAGO)  # 2026-10-01T03:40:00Z
    for cid_prefix, local, day_s, expected_note in (
        ("NCB-TZ-IN", late, "2026-10-31", 1),
        ("NCB-TZ-OUT", early, "2026-09-30", 1),
    ):
        contacts.append(
            contact(
                contact_id=cid_prefix,
                source="GENESYS-OUTBOUND",
                caller="NCB-RETAIL-01",
                recipient=f"NCB-R-{5000 if cid_prefix.endswith('IN') else 5001}",
                channel="voice",
                purpose="servicing",
                result="connected",
                local=local,
                evidence=f"genesys://attempt/{cid_prefix}",
            )
        )
        controls.append(
            control(
                f"CTRL-G-{day_s}",
                "GENESYS-OUTBOUND",
                "NCB-RETAIL-01",
                day_s,
                "voice",
                expected_note,
                f"genesys://daily-control/{day_s}",
            )
        )

    # Twilio SMS vendor.
    sms_plan = {
        date(2026, 10, 6): (0, 28),    # missing population slice
        date(2026, 10, 8): (18, 18),
        date(2026, 10, 13): (18, 18),
        date(2026, 10, 14): (18, 18),
        date(2026, 10, 15): (18, 18),
        date(2026, 10, 20): (18, None),  # records with no control total
        date(2026, 10, 21): (18, 18),
        date(2026, 10, 27): (18, 18),
        date(2026, 10, 28): (18, 18),
        date(2026, 10, 29): (18, 18),
    }
    for day, (emit, expected) in sms_plan.items():
        day_s = day.isoformat()
        for n in range(emit):
            local = datetime(day.year, day.month, day.day, 10 + (n // 6), 4 + (n % 6) * 8, tzinfo=CHICAGO)
            cid = next_id("NCB-S")
            contacts.append(
                contact(
                    contact_id=cid,
                    source="TWILIO-MESSAGING",
                    caller="NCB-SMS-01",
                    recipient=f"NCB-R-{30000 + seq:05d}",
                    channel="sms",
                    purpose="marketing",
                    result="delivered" if n % 5 else "failed",
                    local=local,
                    evidence=f"twilio://message/{cid}",
                )
            )
        if expected is not None:
            controls.append(
                control(
                    f"CTRL-S-{day_s}",
                    "TWILIO-MESSAGING",
                    "NCB-SMS-01",
                    day_s,
                    "sms",
                    expected,
                    f"twilio://daily-control/{day_s}",
                )
            )

    # Collections dialer: fully reconciled sample of the third source.
    for day in (
        date(2026, 10, 7), date(2026, 10, 9), date(2026, 10, 14), date(2026, 10, 16),
        date(2026, 10, 21), date(2026, 10, 23), date(2026, 10, 28), date(2026, 10, 30),
    ):
        day_s = day.isoformat()
        for n in range(16):
            local = datetime(day.year, day.month, day.day, 14 + (n // 8), 6 + (n % 8) * 6, tzinfo=CHICAGO)
            cid = next_id("NCB-C")
            contacts.append(
                contact(
                    contact_id=cid,
                    source="NICE-COLLECTIONS",
                    caller="NCB-COLL-01",
                    recipient=f"NCB-R-{40000 + seq:05d}",
                    channel="voice",
                    purpose="collections",
                    result="connected" if n % 3 else "no_answer",
                    local=local,
                    evidence=f"nice://contact/{cid}",
                )
            )
        controls.append(
            control(
                f"CTRL-C-{day_s}",
                "NICE-COLLECTIONS",
                "NCB-COLL-01",
                day_s,
                "voice",
                16,
                f"nice://daily-control/{day_s}",
            )
        )

    contacts.sort(key=lambda row: (row["occurred_at"], row["id"]))
    controls.sort(key=lambda row: (row["day"], row["source_system"], row["id"]))
    return contacts, controls


def main() -> None:
    contacts, controls = build()
    if len(contacts) != 1000:
        raise SystemExit(f"Expected 1000 population rows, generated {len(contacts)}")
    write("tcpa-02-communications.csv", COMM_FIELDS, contacts)
    write("tcpa-02-control-totals.csv", CTRL_FIELDS, controls)
    print(f"communications={len(contacts)} control_totals={len(controls)}")


if __name__ == "__main__":
    main()
