"""Build the fictional October 2026 TCPA-11 communications and DNC checks."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import CALLERS, UTC, require_unique, stamp, write

COUNT = 1200
COMM_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at",
    "evidence_ref", "TCPA-11_decision", "TCPA-11_evidence_ref",
]
CHECK_FIELDS = ["id", "contact_id", "snapshot_at", "checked_at", "evidence_ref"]


def occurred_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 16, (n * 5) % 60, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict]]:
    contacts = []
    checks = []
    for n in range(1, COUNT + 1):
        when = occurred_at(n)
        contact_id = f"NCB-11-{n:04d}"
        channel = "sms" if n % 3 == 0 else "voice"
        row = {
            "id": contact_id,
            "caller_id": CALLERS[(n - 1) % len(CALLERS)],
            "recipient_id": f"NCB-R-11-{n:04d}",
            "channel": channel,
            "purpose": "marketing",
            "occurred_at": stamp(when),
            "evidence_ref": f"dialer://{contact_id}" if channel == "voice" else f"sms://{contact_id}",
            "TCPA-11_decision": "yes",
            "TCPA-11_evidence_ref": "scope://tcpa-11/october-2026",
        }
        checked = when - timedelta(hours=2)
        snapshot = checked - timedelta(days=12)
        include_check = True
        if 1121 <= n <= 1140:
            snapshot = checked - timedelta(days=35)
        elif 1141 <= n <= 1148:
            snapshot = when - timedelta(days=31)
            checked = when - timedelta(hours=1)
        elif 1149 <= n <= 1156:
            snapshot = when - timedelta(days=31, seconds=1)
            checked = when - timedelta(hours=1)
        elif 1157 <= n <= 1166:
            include_check = False
        elif 1167 <= n <= 1172:
            checked = when + timedelta(minutes=5)
            snapshot = when - timedelta(days=3)
        elif 1173 <= n <= 1178:
            row["evidence_ref"] = ""
        elif 1179 <= n <= 1184:
            row["TCPA-11_decision"] = ""
            row["TCPA-11_evidence_ref"] = ""
        elif 1185 <= n <= 1188:
            row["TCPA-11_decision"] = "no"
            row["TCPA-11_evidence_ref"] = "scope://tcpa-11/out-of-scope"
        elif 1189 <= n <= 1192:
            row["occurred_at"] = "not-a-timestamp"
        contacts.append(row)
        if include_check:
            checks.append({
                "id": f"DNC-11-{n:04d}",
                "contact_id": contact_id,
                "snapshot_at": stamp(snapshot),
                "checked_at": stamp(checked),
                "evidence_ref": f"dnc://DNC-11-{n:04d}",
            })
    return contacts, checks


def main() -> None:
    contacts, checks = build()
    if len(contacts) != COUNT:
        raise SystemExit(f"Expected {COUNT} communications, generated {len(contacts)}")
    require_unique(contacts)
    require_unique(checks)
    write("tcpa-11-communications.csv", COMM_FIELDS, contacts)
    write("tcpa-11-dnc-checks.csv", CHECK_FIELDS, checks)
    print(f"communications={len(contacts)} checks={len(checks)}")


if __name__ == "__main__":
    main()
