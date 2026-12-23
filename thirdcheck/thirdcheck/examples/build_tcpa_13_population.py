"""Build the fictional October 2026 TCPA-13 recipient-local calling-hour population."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from practice_common import CALLERS, UTC, require_unique, stamp, write

COUNT = 1200
FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at",
    "recipient_timezone", "timezone_evidence_ref", "evidence_ref",
    "TCPA-13_decision", "TCPA-13_evidence_ref",
]
ZONES = (
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Phoenix",
)


def local_stamp(n: int, hour: int, minute: int, second: int = 0) -> tuple[str, str]:
    zone_name = ZONES[(n - 1) % len(ZONES)]
    day = 1 + ((n - 1) % 28)
    local = datetime(2026, 10, day, hour, minute, second, tzinfo=ZoneInfo(zone_name))
    return stamp(local.astimezone(UTC)), zone_name


def build() -> list[dict]:
    rows = []
    for n in range(1, COUNT + 1):
        hour = 9 + (n % 10)
        minute = (n * 7) % 60
        occurred, zone_name = local_stamp(n, hour, minute)
        contact_id = f"NCB-13-{n:04d}"
        channel = "sms" if n % 4 == 0 else "voice"
        row = {
            "id": contact_id,
            "caller_id": CALLERS[(n - 1) % len(CALLERS)],
            "recipient_id": f"NCB-R-13-{n:04d}",
            "channel": channel,
            "purpose": "marketing",
            "occurred_at": occurred,
            "recipient_timezone": zone_name,
            "timezone_evidence_ref": f"location://{contact_id}",
            "evidence_ref": f"dialer://{contact_id}" if channel == "voice" else f"sms://{contact_id}",
            "TCPA-13_decision": "yes",
            "TCPA-13_evidence_ref": "scope://tcpa-13/october-2026",
        }
        if 1101 <= n <= 1112:
            row["occurred_at"], row["recipient_timezone"] = local_stamp(n, 7, 59)
        elif 1113 <= n <= 1124:
            row["occurred_at"], row["recipient_timezone"] = local_stamp(n, 21, 0)
        elif 1125 <= n <= 1136:
            row["occurred_at"], row["recipient_timezone"] = local_stamp(n, 21, 0, 1)
        elif 1137 <= n <= 1144:
            row["recipient_timezone"] = ""
        elif 1145 <= n <= 1152:
            row["recipient_timezone"] = "Not/A_Zone"
        elif 1153 <= n <= 1160:
            row["timezone_evidence_ref"] = ""
        elif 1161 <= n <= 1166:
            row["TCPA-13_decision"] = ""
            row["TCPA-13_evidence_ref"] = ""
        elif 1167 <= n <= 1170:
            row["TCPA-13_decision"] = "no"
            row["TCPA-13_evidence_ref"] = "scope://tcpa-13/out-of-scope"
        elif 1171 <= n <= 1176:
            row["occurred_at"] = "not-a-timestamp"
        elif 1177 <= n <= 1182:
            row["evidence_ref"] = ""
        rows.append(row)
    return rows


def main() -> None:
    rows = build()
    if len(rows) != COUNT:
        raise SystemExit(f"Expected {COUNT} communications, generated {len(rows)}")
    require_unique(rows)
    write("tcpa-13-communications.csv", FIELDS, rows)
    print(f"communications={len(rows)}")


if __name__ == "__main__":
    main()
