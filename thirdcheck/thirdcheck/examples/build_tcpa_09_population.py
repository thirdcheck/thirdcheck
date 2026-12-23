"""Build the fictional October 2026 TCPA-09 communications and suppression history."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent
UTC = ZoneInfo("UTC")

CONTACT_COUNT = 1200
SUPPRESSION_COUNT = 360

COMM_FIELDS = [
    "id",
    "caller_id",
    "recipient_id",
    "channel",
    "purpose",
    "occurred_at",
    "evidence_ref",
    "TCPA-09_decision",
    "TCPA-09_evidence_ref",
]
SUPP_FIELDS = [
    "id",
    "caller_id",
    "recipient_id",
    "channels",
    "purposes",
    "valid_from",
    "valid_to",
    "evidence_ref",
]

CALLERS = ("NCB-RETAIL-01", "NCB-CARD-01", "NCB-MORT-01", "NCB-AUTO-01")
CHANNELS = ("voice", "sms")
PURPOSES = ("marketing", "servicing", "collections")


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name: str, fields: list[str], rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def contact_id(n: int) -> str:
    return f"NCB-09-{n:04d}"


def recipient_id(n: int) -> str:
    return f"NCB-R-09-{n:04d}"


def suppression_id(n: int) -> str:
    return f"SUP-NCB-{n:04d}"


def contact_time(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    hour = 14 + (n % 5)
    minute = (n * 7) % 60
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def suppression(
    n: int,
    *,
    caller: str,
    recipient: str,
    channels: str,
    purposes: str,
    valid_from: datetime,
    valid_to: datetime | None = None,
) -> dict:
    return {
        "id": suppression_id(n),
        "caller_id": caller,
        "recipient_id": recipient,
        "channels": channels,
        "purposes": purposes,
        "valid_from": stamp(valid_from),
        "valid_to": stamp(valid_to) if valid_to else "",
        "evidence_ref": f"optout://{suppression_id(n)}",
    }


def build() -> tuple[list[dict], list[dict]]:
    contacts = []
    suppressions = []
    supp_n = 0

    def add_suppression(**kwargs) -> None:
        nonlocal supp_n
        supp_n += 1
        suppressions.append(suppression(supp_n, **kwargs))

    for n in range(1, CONTACT_COUNT + 1):
        occurred = contact_time(n)
        caller = CALLERS[(n - 1) % len(CALLERS)]
        channel = CHANNELS[(n - 1) % len(CHANNELS)]
        purpose = PURPOSES[(n - 1) % len(PURPOSES)]
        recipient = recipient_id(n)
        row = {
            "id": contact_id(n),
            "caller_id": caller,
            "recipient_id": recipient,
            "channel": channel,
            "purpose": purpose,
            "occurred_at": stamp(occurred),
            "evidence_ref": f"dialer://{contact_id(n)}" if channel == "voice" else f"sms://{contact_id(n)}",
            "TCPA-09_decision": "yes",
            "TCPA-09_evidence_ref": "scope://tcpa-09/october-2026",
        }

        if n <= 20:
            # Open suppression already in force when the contact was placed.
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels="voice;sms",
                purposes=purpose,
                valid_from=occurred - timedelta(days=4, hours=2),
            )
        elif n <= 28:
            # Suppression start is inclusive.
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels=channel,
                purposes=purpose,
                valid_from=occurred,
            )
        elif n <= 36:
            # Suppression end is exclusive, so a contact at valid_to is clear.
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels=channel,
                purposes=purpose,
                valid_from=occurred - timedelta(days=6),
                valid_to=occurred,
            )
        elif n <= 44:
            other_purpose = "servicing" if purpose != "servicing" else "marketing"
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels=channel,
                purposes=other_purpose,
                valid_from=occurred - timedelta(days=3),
            )
        elif n <= 52:
            other_caller = CALLERS[n % len(CALLERS)]
            if other_caller == caller:
                other_caller = CALLERS[(n + 1) % len(CALLERS)]
            add_suppression(
                caller=other_caller,
                recipient=recipient,
                channels=channel,
                purposes=purpose,
                valid_from=occurred - timedelta(days=3),
            )
        elif n <= 60:
            other_channel = "sms" if channel == "voice" else "voice"
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels=other_channel,
                purposes=purpose,
                valid_from=occurred - timedelta(days=3),
            )
        elif n <= 68:
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels=channel,
                purposes=purpose,
                valid_from=occurred - timedelta(days=10),
                valid_to=occurred - timedelta(days=1),
            )
        elif n <= 76:
            add_suppression(
                caller=caller,
                recipient=recipient,
                channels=channel,
                purposes=purpose,
                valid_from=occurred + timedelta(days=2),
            )
        elif n <= 82:
            row["evidence_ref"] = ""
        elif n <= 88:
            row["TCPA-09_decision"] = ""
            row["TCPA-09_evidence_ref"] = ""
        elif n <= 92:
            row["TCPA-09_decision"] = "no"
            row["TCPA-09_evidence_ref"] = "scope://tcpa-09/out-of-scope"
        elif n <= 96:
            row["occurred_at"] = "not-a-timestamp"

        contacts.append(row)

    # Historical suppressions with no matching October contact, plus later
    # re-opened windows that still do not cover a supplied attempt.
    while len(suppressions) < SUPPRESSION_COUNT:
        hist = len(suppressions) + 1
        caller = CALLERS[hist % len(CALLERS)]
        start = datetime(2026, 8, 1 + (hist % 27), 16, hist % 60, tzinfo=UTC)
        ended = hist % 3 != 0
        add_suppression(
            caller=caller,
            recipient=f"NCB-R-HIST-{hist:04d}",
            channels="voice;sms" if hist % 2 == 0 else CHANNELS[hist % 2],
            purposes=PURPOSES[hist % len(PURPOSES)],
            valid_from=start,
            valid_to=(start + timedelta(days=20)) if ended else None,
        )

    return contacts, suppressions


def main() -> None:
    contacts, suppressions = build()
    if len(contacts) != CONTACT_COUNT:
        raise SystemExit(f"Expected {CONTACT_COUNT} communications, generated {len(contacts)}")
    if len(suppressions) != SUPPRESSION_COUNT:
        raise SystemExit(f"Expected {SUPPRESSION_COUNT} suppressions, generated {len(suppressions)}")
    if len({row["id"] for row in contacts}) != len(contacts):
        raise SystemExit("Duplicate communication ids")
    if len({row["id"] for row in suppressions}) != len(suppressions):
        raise SystemExit("Duplicate suppression ids")
    write("tcpa-09-communications.csv", COMM_FIELDS, contacts)
    write("tcpa-09-suppressions.csv", SUPP_FIELDS, suppressions)
    print(f"communications={len(contacts)} suppressions={len(suppressions)}")


if __name__ == "__main__":
    main()
