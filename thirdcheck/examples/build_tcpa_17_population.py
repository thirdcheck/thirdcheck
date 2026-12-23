"""Build the fictional October 2026 TCPA-17 financial-institution eligibility population."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import UTC, require_unique, stamp, write

COUNT = 1200
COMM_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at",
    "exemption_basis", "account_token", "event_id", "number_source",
    "charged_to_recipient", "purpose_label", "purpose_review_status", "evidence_ref",
]
EVENT_FIELDS = ["id", "account_token", "event_type", "occurred_at", "evidence_ref"]
CALLER = "NCB-CARD-01"
EVENT_TYPES = ("fraud_alert", "identity_theft", "data_breach", "money_transfer")


def occurred_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 16, (n * 4) % 60, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict]]:
    messages = []
    events = []
    for n in range(1, COUNT + 1):
        when = occurred_at(n)
        message_id = f"NCB-17-{n:04d}"
        event_id = f"EVT-17-{n:04d}"
        account = f"ACCT-17-{n:04d}"
        row = {
            "id": message_id,
            "caller_id": CALLER,
            "recipient_id": f"NCB-R-17-{n:04d}",
            "channel": "sms",
            "purpose": "servicing",
            "occurred_at": stamp(when),
            "exemption_basis": "financial_institution",
            "account_token": account,
            "event_id": event_id,
            "number_source": "customer_provided",
            "charged_to_recipient": "false",
            "purpose_label": "INFORMATIONAL",
            "purpose_review_status": "approved",
            "evidence_ref": f"sms://{message_id}",
        }
        event = {
            "id": event_id,
            "account_token": account,
            "event_type": EVENT_TYPES[(n - 1) % len(EVENT_TYPES)],
            "occurred_at": stamp(when - timedelta(hours=2)),
            "evidence_ref": f"event://{event_id}",
        }
        include_event = True
        if 1121 <= n <= 1135:
            row["event_id"] = f"EVT-17-MISSING-{n:04d}"
            include_event = False
        elif 1136 <= n <= 1145:
            event["occurred_at"] = stamp(when + timedelta(hours=1))
        elif 1146 <= n <= 1155:
            event["event_type"] = "collections"
        elif 1156 <= n <= 1165:
            row["number_source"] = "purchased_list"
        elif 1166 <= n <= 1175:
            row["charged_to_recipient"] = "true"
        elif 1176 <= n <= 1185:
            row["purpose_label"] = "MARKETING"
        elif 1186 <= n <= 1193:
            row["purpose_review_status"] = "pending"
        elif 1194 <= n <= 1200:
            row["number_source"] = ""
        messages.append(row)
        if include_event:
            events.append(event)
    return messages, events


def main() -> None:
    messages, events = build()
    if len(messages) != COUNT:
        raise SystemExit(f"Expected {COUNT} communications, generated {len(messages)}")
    require_unique(messages)
    require_unique(events)
    write("tcpa-17-communications.csv", COMM_FIELDS, messages)
    write("tcpa-17-event-records.csv", EVENT_FIELDS, events)
    print(f"communications={len(messages)} events={len(events)}")


if __name__ == "__main__":
    main()
