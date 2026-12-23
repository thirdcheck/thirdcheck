"""Build the fictional October 2026 TCPA-15 IVR opt-out population."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import UTC, require_unique, stamp, write

COUNT = 1200
EVENT_FIELDS = [
    "id", "communication_id", "campaign_id", "event_type", "at", "call_ended_at",
    "caller_id", "recipient_id", "evidence_ref",
]
CAMPAIGN_FIELDS = [
    "id", "caller_id", "is_telemarketing", "predictive_dialer", "prerecorded",
    "opt_out_review_status", "evidence_ref",
]
SUPP_FIELDS = [
    "id", "caller_id", "recipient_id", "channels", "purposes", "valid_from",
    "valid_to", "evidence_ref",
]
CALLER = "NCB-RETAIL-01"


def keypress_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 15, (n * 2) % 60, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict], list[dict]]:
    events = []
    suppressions = []
    campaigns = [
        {
            "id": "CAMP-NCB-15-OK",
            "caller_id": CALLER,
            "is_telemarketing": "true",
            "predictive_dialer": "false",
            "prerecorded": "true",
            "opt_out_review_status": "approved",
            "evidence_ref": "camp://CAMP-NCB-15-OK",
        },
        {
            "id": "CAMP-NCB-15-PEND",
            "caller_id": CALLER,
            "is_telemarketing": "true",
            "predictive_dialer": "false",
            "prerecorded": "true",
            "opt_out_review_status": "pending",
            "evidence_ref": "camp://CAMP-NCB-15-PEND",
        },
    ]
    for n in range(1, COUNT + 1):
        when = keypress_at(n)
        event_id = f"NCB-15-{n:04d}"
        recipient = f"NCB-R-15-{n:04d}"
        campaign_id = "CAMP-NCB-15-OK"
        ended = when + timedelta(seconds=4)
        suppression_start = when + timedelta(seconds=20)
        include_suppression = True
        row = {
            "id": event_id,
            "communication_id": event_id,
            "campaign_id": campaign_id,
            "event_type": "opt_out",
            "at": stamp(when),
            "call_ended_at": stamp(ended),
            "caller_id": CALLER,
            "recipient_id": recipient,
            "evidence_ref": f"ivr://{event_id}",
        }
        if 1101 <= n <= 1120:
            suppression_start = when + timedelta(seconds=61)
        elif 1121 <= n <= 1140:
            include_suppression = False
        elif 1141 <= n <= 1155:
            ended = when + timedelta(seconds=6)
            row["call_ended_at"] = stamp(ended)
        elif 1156 <= n <= 1165:
            row["campaign_id"] = "CAMP-NCB-15-PEND"
        elif 1166 <= n <= 1175:
            row["at"] = "not-a-timestamp"
            include_suppression = False
        events.append(row)
        if include_suppression:
            suppressions.append({
                "id": f"SUP-15-{n:04d}",
                "caller_id": CALLER,
                "recipient_id": recipient,
                "channels": "voice",
                "purposes": "marketing",
                "valid_from": stamp(suppression_start),
                "valid_to": "",
                "evidence_ref": f"optout://SUP-15-{n:04d}",
            })
    for n in range(1, 41):
        when = keypress_at(n)
        events.append({
            "id": f"NCB-15-MENU-{n:04d}",
            "communication_id": f"NCB-15-MENU-{n:04d}",
            "campaign_id": "CAMP-NCB-15-OK",
            "event_type": "menu",
            "at": stamp(when),
            "call_ended_at": stamp(when + timedelta(seconds=8)),
            "caller_id": CALLER,
            "recipient_id": f"NCB-R-15-MENU-{n:04d}",
            "evidence_ref": f"ivr://NCB-15-MENU-{n:04d}",
        })
    return events, campaigns, suppressions


def main() -> None:
    events, campaigns, suppressions = build()
    opt_outs = [row for row in events if row["event_type"] == "opt_out"]
    if len(opt_outs) != COUNT:
        raise SystemExit(f"Expected {COUNT} opt-out events, generated {len(opt_outs)}")
    require_unique(events)
    require_unique(campaigns)
    require_unique(suppressions)
    write("tcpa-15-ivr-events.csv", EVENT_FIELDS, events)
    write("tcpa-15-campaigns.csv", CAMPAIGN_FIELDS, campaigns)
    write("tcpa-15-suppressions.csv", SUPP_FIELDS, suppressions)
    print(f"events={len(events)} campaigns={len(campaigns)} suppressions={len(suppressions)}")


if __name__ == "__main__":
    main()
