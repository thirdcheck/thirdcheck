"""Recreate fictional 1,000-contact CSV examples for TCPA-09, 11 and 13."""

import csv
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path


OUT = Path(__file__).resolve().parent
RNG = random.Random(20261205)
BASE = datetime(2026, 10, 15, 12, tzinfo=timezone.utc)


def stamp(value):
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def write(name, fields, rows):
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def contact(number, at, test, channel="voice", purpose="marketing"):
    code = f"{test}-{number:04d}"
    return dict(id=code, caller_id=f"BANK-{1 + number % 3}",
                recipient_id=f"CUST-{number:05d}", channel=channel,
                purpose=purpose, occurred_at=stamp(at),
                evidence_ref=f"synthetic://dialer/{code}",
                **{f"TCPA-{test}_decision": "yes",
                   f"TCPA-{test}_evidence_ref": f"synthetic://scope/{test}"})


def build():
    contacts09, suppressions, contacts11, checks, contacts13 = [], [], [], [], []
    zones = ["America/New_York", "America/Chicago", "America/Denver",
             "America/Los_Angeles", "America/Phoenix"]
    for number in range(1, 1001):
        at = BASE + timedelta(days=RNG.randrange(0, 15),
                              minutes=RNG.randrange(0, 720))
        channel = "sms" if number % 4 == 0 else "voice"
        contacts09.append(contact(number, at, "09", channel))
        if number % 5 == 0:
            suppressions.append(dict(id=f"SUP-{number:04d}",
                                     caller_id=f"BANK-{1 + number % 3}",
                                     recipient_id=f"CUST-{number:05d}",
                                     channels="voice;sms", purposes="marketing",
                                     valid_from=stamp(at - timedelta(days=number % 4 + 1)),
                                     valid_to="", evidence_ref=f"synthetic://suppression/{number}"))
        elif number % 17 == 0:
            suppressions.append(dict(id=f"SUP-{number:04d}",
                                     caller_id=f"BANK-{1 + number % 3}",
                                     recipient_id=f"CUST-{number:05d}",
                                     channels="voice;sms", purposes="marketing",
                                     valid_from=stamp(at + timedelta(days=1)),
                                     valid_to="", evidence_ref=f"synthetic://suppression/{number}"))
        contacts11.append(contact(number, at, "11"))
        check_at = at - timedelta(hours=2)
        age = 12 if number % 10 == 0 else 35 if number % 7 == 0 else RNG.randrange(0, 25)
        checks.append(dict(id=f"DNC-{number:04d}", contact_id=f"11-{number:04d}",
                           snapshot_at=stamp(check_at - timedelta(days=age)),
                           checked_at=stamp(check_at),
                           evidence_ref=f"synthetic://dnc/{number}"))
        local_hour = 7 if number % 19 == 0 else 22 if number % 23 == 0 else RNG.randrange(9, 20)
        zone = zones[number % len(zones)]
        # Pick a UTC time whose local hour is realistic for the chosen US time zone.
        from zoneinfo import ZoneInfo
        local = datetime(2026, 10, 15 + number % 15, local_hour,
                         RNG.randrange(0, 60), tzinfo=ZoneInfo(zone))
        item = contact(number, local.astimezone(timezone.utc), "13")
        item.update(recipient_timezone=zone,
                    timezone_evidence_ref=f"synthetic://location/{number}")
        contacts13.append(item)
    fields = list(contacts09[0])
    write("tcpa-09-large-communications.csv", fields, contacts09)
    write("tcpa-09-large-suppressions.csv", list(suppressions[0]), suppressions)
    write("tcpa-11-large-communications.csv", list(contacts11[0]), contacts11)
    write("tcpa-11-large-dnc-checks.csv", list(checks[0]), checks)
    write("tcpa-13-large-communications.csv", list(contacts13[0]), contacts13)
    upload13 = [{**row, "source_system": "DIALER-EAST" if number % 2 else "DIALER-WEST",
                 "campaign_id": f"CMP-{1 + number % 8:02d}",
                 "extract_batch": "DEMO-2026-10"}
                for number, row in enumerate(contacts13, 1)]
    write("tcpa-13-upload-practice-1000.csv", list(upload13[0]), upload13)


if __name__ == "__main__":
    build()
