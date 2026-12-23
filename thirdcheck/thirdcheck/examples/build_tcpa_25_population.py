"""Build the fictional October 2026 TCPA-25 vendor operating-control population."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import CALLERS, UTC, require_unique, stamp, write

COUNT = 1200
COMM_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at",
    "vendor_id", "evidence_ref",
]
INV_FIELDS = ["id", "vendor_id", "in_scope", "contract_ref", "evidence_ref"]
SUPP_FIELDS = [
    "id", "caller_id", "recipient_id", "channels", "purposes", "valid_from",
    "valid_to", "evidence_ref",
]
PROP_FIELDS = ["id", "suppression_id", "vendor_id", "acknowledged_at", "evidence_ref"]

PASSING_VENDORS = (
    "VEND-NCB-DIAL",
    "VEND-NCB-SMS",
    "VEND-NCB-CARD",
    "VEND-NCB-MORT",
)


def occurred_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 18, (n * 3) % 60, tzinfo=UTC)


def build() -> tuple[list[dict], list[dict], list[dict], list[dict]]:
    communications = []
    for n in range(1, COUNT + 1):
        contact_id = f"NCB-25-{n:04d}"
        vendor = PASSING_VENDORS[(n - 1) % len(PASSING_VENDORS)]
        if 1181 <= n <= 1190:
            vendor = "VEND-NCB-NEW"
        communications.append({
            "id": contact_id,
            "caller_id": CALLERS[(n - 1) % len(CALLERS)],
            "recipient_id": f"NCB-R-25-{n:04d}",
            "channel": "sms" if n % 3 == 0 else "voice",
            "purpose": "marketing",
            "occurred_at": stamp(occurred_at(n)),
            "vendor_id": vendor,
            "evidence_ref": f"vendorcall://{contact_id}",
        })
    inventory = []
    for index, vendor in enumerate(PASSING_VENDORS, start=1):
        inventory.append({
            "id": f"INV-25-{index:02d}",
            "vendor_id": vendor,
            "in_scope": "true",
            "contract_ref": f"contract://{vendor}",
            "evidence_ref": f"vendor://{vendor}",
        })
    inventory.extend([
        {
            "id": "INV-25-LATE",
            "vendor_id": "VEND-NCB-LATE",
            "in_scope": "true",
            "contract_ref": "contract://VEND-NCB-LATE",
            "evidence_ref": "vendor://VEND-NCB-LATE",
        },
        {
            "id": "INV-25-QUIET",
            "vendor_id": "VEND-NCB-QUIET",
            "in_scope": "true",
            "contract_ref": "contract://VEND-NCB-QUIET",
            "evidence_ref": "vendor://VEND-NCB-QUIET",
        },
        {
            "id": "INV-25-OUT",
            "vendor_id": "VEND-NCB-OUT",
            "in_scope": "false",
            "contract_ref": "contract://VEND-NCB-OUT",
            "evidence_ref": "vendor://VEND-NCB-OUT",
        },
        {
            "id": "INV-25-DUP-A",
            "vendor_id": "VEND-NCB-DUP",
            "in_scope": "true",
            "contract_ref": "contract://VEND-NCB-DUP",
            "evidence_ref": "vendor://VEND-NCB-DUP-A",
        },
        {
            "id": "INV-25-DUP-B",
            "vendor_id": "VEND-NCB-DUP",
            "in_scope": "true",
            "contract_ref": "contract://VEND-NCB-DUP",
            "evidence_ref": "vendor://VEND-NCB-DUP-B",
        },
        {
            "id": "INV-25-MISS",
            "vendor_id": "VEND-NCB-MISS",
            "in_scope": "",
            "contract_ref": "contract://VEND-NCB-MISS",
            "evidence_ref": "vendor://VEND-NCB-MISS",
        },
    ])
    suppression_start = datetime(2026, 10, 1, 0, 0, tzinfo=UTC)
    suppressions = [{
        "id": "SUP-25-0001",
        "caller_id": "NCB-RETAIL-01",
        "recipient_id": "NCB-R-25-0001",
        "channels": "voice;sms",
        "purposes": "marketing",
        "valid_from": stamp(suppression_start),
        "valid_to": "",
        "evidence_ref": "optout://SUP-25-0001",
    }]
    propagation = []
    for index, vendor in enumerate(PASSING_VENDORS, start=1):
        propagation.append({
            "id": f"PROP-25-{index:02d}",
            "suppression_id": "SUP-25-0001",
            "vendor_id": vendor,
            "acknowledged_at": stamp(suppression_start),
            "evidence_ref": f"prop://PROP-25-{index:02d}",
        })
    propagation.append({
        "id": "PROP-25-LATE",
        "suppression_id": "SUP-25-0001",
        "vendor_id": "VEND-NCB-LATE",
        "acknowledged_at": stamp(suppression_start + timedelta(seconds=1)),
        "evidence_ref": "prop://PROP-25-LATE",
    })
    # Give the late vendor a communication so the finding is about propagation.
    communications[0]["vendor_id"] = "VEND-NCB-LATE"
    return communications, inventory, suppressions, propagation


def main() -> None:
    communications, inventory, suppressions, propagation = build()
    if len(communications) != COUNT:
        raise SystemExit(f"Expected {COUNT} communications, generated {len(communications)}")
    require_unique(communications)
    require_unique(inventory)
    require_unique(suppressions)
    require_unique(propagation)
    write("tcpa-25-communications.csv", COMM_FIELDS, communications)
    write("tcpa-25-vendor-inventory.csv", INV_FIELDS, inventory)
    write("tcpa-25-suppressions.csv", SUPP_FIELDS, suppressions)
    write("tcpa-25-suppression-propagation.csv", PROP_FIELDS, propagation)
    print(
        f"communications={len(communications)} inventory={len(inventory)} "
        f"suppressions={len(suppressions)} propagation={len(propagation)}"
    )


if __name__ == "__main__":
    main()
