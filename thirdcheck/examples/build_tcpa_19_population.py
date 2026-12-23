"""Build the fictional October 2026 TCPA-19 exempt-message opt-out population."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import UTC, require_unique, stamp, write

COUNT = 1200
OPT_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "received_at", "exemption",
    "vendor_ids", "evidence_ref",
]
ACK_FIELDS = ["id", "opt_out_id", "vendor_id", "acknowledged_at", "evidence_ref"]
COMM_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at",
    "exemption_basis", "evidence_ref",
]
QUEUE_FIELDS = [
    "id", "caller_id", "recipient_id", "scheduled_at", "cancelled_at", "evidence_ref",
]
CALLER = "NCB-CARD-01"
VENDOR = "VEND-NCB-ALERT"


def received_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 12, (n * 3) % 60, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    opt_outs = []
    acks = []
    communications = []
    queue = []
    for n in range(1, COUNT + 1):
        when = received_at(n)
        opt_id = f"NCB-19-{n:04d}"
        recipient = f"NCB-R-19-{n:04d}"
        row = {
            "id": opt_id,
            "caller_id": CALLER,
            "recipient_id": recipient,
            "channel": "sms",
            "received_at": stamp(when),
            "exemption": "fraud_alert",
            "vendor_ids": VENDOR,
            "evidence_ref": f"opt://{opt_id}",
        }
        include_ack = True
        if 1121 <= n <= 1140:
            communications.append({
                "id": f"NCB-19-LATER-{n:04d}",
                "caller_id": CALLER,
                "recipient_id": recipient,
                "channel": "sms",
                "purpose": "servicing",
                "occurred_at": stamp(when + timedelta(seconds=1)),
                "exemption_basis": "fraud_alert",
                "evidence_ref": f"sms://NCB-19-LATER-{n:04d}",
            })
        elif 1141 <= n <= 1155:
            queue.append({
                "id": f"Q-19-{n:04d}",
                "caller_id": CALLER,
                "recipient_id": recipient,
                "scheduled_at": stamp(when + timedelta(hours=1)),
                "cancelled_at": "",
                "evidence_ref": f"queue://Q-19-{n:04d}",
            })
        elif 1156 <= n <= 1170:
            include_ack = False
        elif 1171 <= n <= 1180:
            row["received_at"] = "not-a-timestamp"
            include_ack = False
        else:
            communications.append({
                "id": f"NCB-19-SAME-{n:04d}",
                "caller_id": CALLER,
                "recipient_id": recipient,
                "channel": "sms",
                "purpose": "servicing",
                "occurred_at": stamp(when),
                "exemption_basis": "fraud_alert",
                "evidence_ref": f"sms://NCB-19-SAME-{n:04d}",
            })
            queue.append({
                "id": f"Q-19-CANCEL-{n:04d}",
                "caller_id": CALLER,
                "recipient_id": recipient,
                "scheduled_at": stamp(when + timedelta(hours=2)),
                "cancelled_at": stamp(when + timedelta(minutes=20)),
                "evidence_ref": f"queue://Q-19-CANCEL-{n:04d}",
            })
        opt_outs.append(row)
        if include_ack:
            acks.append({
                "id": f"ACK-19-{n:04d}",
                "opt_out_id": opt_id,
                "vendor_id": VENDOR,
                "acknowledged_at": stamp(when + timedelta(minutes=3)),
                "evidence_ref": f"ack://ACK-19-{n:04d}",
            })
    return opt_outs, acks, communications, queue


def main() -> None:
    opt_outs, acks, communications, queue = build()
    if len(opt_outs) != COUNT:
        raise SystemExit(f"Expected {COUNT} opt-out events, generated {len(opt_outs)}")
    require_unique(opt_outs)
    require_unique(acks)
    require_unique(communications)
    require_unique(queue)
    write("tcpa-19-opt-out-events.csv", OPT_FIELDS, opt_outs)
    write("tcpa-19-vendor-acknowledgments.csv", ACK_FIELDS, acks)
    write("tcpa-19-communications.csv", COMM_FIELDS, communications)
    write("tcpa-19-notification-queue.csv", QUEUE_FIELDS, queue)
    print(
        f"opt_outs={len(opt_outs)} acks={len(acks)} "
        f"communications={len(communications)} queue={len(queue)}"
    )


if __name__ == "__main__":
    main()
