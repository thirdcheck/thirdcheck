"""Build the fictional October 2026 TCPA-07 inbound messages and revocation cases."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import CALLERS, UTC, require_unique, stamp, write

COUNT = 1200
INBOUND_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "received_at", "evidence_ref",
    "message_text", "revocation_label", "revocation_review_status",
    "revocation_evidence_ref", "revocation_scope", "requested_channels",
]
CASE_FIELDS = [
    "id", "caller_id", "recipient_id", "received_at", "inbound_message_id",
    "channels", "purposes", "is_fi_exempt", "evidence_ref",
]


def received_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 15, (n * 3) % 60, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict]]:
    messages = []
    cases = []
    for n in range(1, COUNT + 1):
        when = received_at(n)
        caller = CALLERS[(n - 1) % len(CALLERS)]
        channel = "sms" if n % 2 else "voice"
        message_id = f"NCB-07-{n:04d}"
        recipient = f"NCB-R-07-{n:04d}"
        row = {
            "id": message_id,
            "caller_id": caller,
            "recipient_id": recipient,
            "channel": channel,
            "received_at": stamp(when),
            "evidence_ref": f"inbox://{message_id}",
            "message_text": "Thanks, the payment posted.",
            "revocation_label": "NO_REVOCATION",
            "revocation_review_status": "approved",
            "revocation_evidence_ref": f"review://{message_id}",
            "revocation_scope": "",
            "requested_channels": "",
        }
        if 901 <= n <= 980:
            row.update(
                message_text="Please stop calling and texting me about offers.",
                revocation_label="REVOCATION_SIGNAL",
                revocation_scope="marketing_only",
                requested_channels="voice;sms",
            )
            cases.append({
                "id": f"CASE-07-{n:04d}",
                "caller_id": caller,
                "recipient_id": recipient,
                "received_at": stamp(when + timedelta(minutes=4)),
                "inbound_message_id": message_id,
                "channels": "voice;sms",
                "purposes": "marketing_only",
                "is_fi_exempt": "false",
                "evidence_ref": f"case://CASE-07-{n:04d}",
            })
        elif 981 <= n <= 1000:
            row.update(
                message_text="STOP",
                revocation_label="REVOCATION_SIGNAL",
                revocation_scope="unspecified",
                requested_channels="",
            )
        elif 1001 <= n <= 1010:
            row.update(
                message_text="Stop all calls and texts.",
                revocation_label="REVOCATION_SIGNAL",
                revocation_scope="all",
                requested_channels="voice;sms",
            )
            cases.append({
                "id": f"CASE-07-{n:04d}",
                "caller_id": caller,
                "recipient_id": recipient,
                "received_at": stamp(when + timedelta(minutes=6)),
                "inbound_message_id": message_id,
                "channels": "voice",
                "purposes": "marketing_only",
                "is_fi_exempt": "false",
                "evidence_ref": f"case://CASE-07-{n:04d}",
            })
        elif 1011 <= n <= 1020:
            row.update(
                message_text="Why do you keep calling me at dinner?",
                revocation_label="AMBIGUOUS",
            )
        elif 1021 <= n <= 1030:
            row.update(
                message_text="Unsubscribe me from marketing.",
                revocation_label="REVOCATION_SIGNAL",
                revocation_review_status="pending",
                revocation_scope="marketing_only",
                requested_channels="",
            )
        elif 1031 <= n <= 1040:
            row.update(
                message_text="Please stop the marketing texts.",
                revocation_label="REVOCATION_SIGNAL",
                revocation_scope="marketing_only",
                requested_channels="sms",
            )
            cases.append({
                "id": f"CASE-07-{n:04d}",
                "caller_id": caller,
                "recipient_id": recipient,
                "received_at": stamp(when + timedelta(hours=2)),
                "inbound_message_id": "",
                "channels": "sms",
                "purposes": "marketing_only",
                "is_fi_exempt": "false",
                "evidence_ref": f"case://CASE-07-{n:04d}",
            })
        elif 1041 <= n <= 1050:
            row["received_at"] = "not-a-timestamp"
        messages.append(row)
    return messages, cases


def main() -> None:
    messages, cases = build()
    if len(messages) != COUNT:
        raise SystemExit(f"Expected {COUNT} inbound messages, generated {len(messages)}")
    require_unique(messages)
    require_unique(cases)
    write("tcpa-07-inbound-messages.csv", INBOUND_FIELDS, messages)
    write("tcpa-07-revocations.csv", CASE_FIELDS, cases)
    print(f"inbound={len(messages)} cases={len(cases)}")


if __name__ == "__main__":
    main()
