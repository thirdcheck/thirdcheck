"""Build the fictional October 2026 TCPA-21 answer-event population."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import UTC, require_unique, stamp, write

ANSWER_FIELDS = [
    "id", "communication_id", "campaign_id", "answer_type", "greeting_end_at",
    "agent_connect_at", "fallback_message_played", "evidence_ref",
]
CAMPAIGN_FIELDS = [
    "id", "caller_id", "is_telemarketing", "predictive_dialer", "prerecorded",
    "opt_out_review_status", "evidence_ref",
]
CALLER = "NCB-RETAIL-01"

# Greeting times stay inside October 2026. Each campaign's 30-day period starts on its first live answer.
CAMPAIGNS = [
    ("CAMP-NCB-21-OK", True, 400, 8, True, False),
    ("CAMP-NCB-21-AT", True, 300, 9, True, False),
    ("CAMP-NCB-21-HI", True, 200, 8, True, False),
    ("CAMP-NCB-21-FALL", True, 150, 3, False, False),
    ("CAMP-NCB-21-MISS", True, 50, 0, True, True),
    ("CAMP-NCB-21-NA", False, 50, 0, True, False),
    ("CAMP-NCB-21-MACH", True, 50, 0, True, False),
]


def greeting_at(n: int) -> datetime:
    day = 5 + ((n - 1) % 16)
    return datetime(2026, 10, day, 14, n % 60, tzinfo=UTC)


def campaign_row(campaign_id: str, predictive: bool) -> dict:
    return {
        "id": campaign_id,
        "caller_id": CALLER,
        "is_telemarketing": "true",
        "predictive_dialer": "true" if predictive else "false",
        "prerecorded": "false",
        "opt_out_review_status": "approved",
        "evidence_ref": f"camp://{campaign_id}",
    }


def build() -> tuple[list[dict], list[dict]]:
    events = []
    campaigns = []
    seq = 0
    for campaign_id, predictive, live_count, abandoned_count, fallback, missing in CAMPAIGNS:
        campaigns.append(campaign_row(campaign_id, predictive))
        machine = campaign_id.endswith("MACH")
        for index in range(1, live_count + 1):
            seq += 1
            greet = greeting_at(seq)
            abandoned = index <= abandoned_count
            connect = None if abandoned else greet + timedelta(seconds=1)
            if abandoned:
                connect = greet + timedelta(seconds=5)
            event_id = f"NCB-21-{seq:04d}"
            row = {
                "id": event_id,
                "communication_id": event_id,
                "campaign_id": campaign_id,
                "answer_type": "machine" if machine else "live",
                "greeting_end_at": stamp(greet),
                "agent_connect_at": "" if machine else stamp(connect),
                "fallback_message_played": "true" if (abandoned and fallback) or not abandoned else "false",
                "evidence_ref": f"ans://{event_id}",
            }
            if machine:
                row["agent_connect_at"] = ""
                row["fallback_message_played"] = "false"
            if missing and index <= 2:
                row["greeting_end_at"] = ""
            events.append(row)
    return events, campaigns


def main() -> None:
    events, campaigns = build()
    if len(events) < 1000:
        raise SystemExit(f"Expected at least 1000 answer events, generated {len(events)}")
    require_unique(events)
    require_unique(campaigns)
    write("tcpa-21-answer-events.csv", ANSWER_FIELDS, events)
    write("tcpa-21-campaigns.csv", CAMPAIGN_FIELDS, campaigns)
    print(f"answers={len(events)} campaigns={len(campaigns)}")


if __name__ == "__main__":
    main()
