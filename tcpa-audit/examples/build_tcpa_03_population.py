"""Build the fictional October 2026 TCPA-03 communications and campaign register."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

OUT = Path(__file__).resolve().parent
CHICAGO = ZoneInfo("America/Chicago")
UTC = ZoneInfo("UTC")

COMM_FIELDS = [
    "id",
    "caller_id",
    "recipient_id",
    "channel",
    "purpose",
    "occurred_at",
    "technology",
    "campaign_id",
    "purpose_label",
    "purpose_review_status",
    "evidence_ref",
    "message_text",
]
CAMPAIGN_FIELDS = [
    "id",
    "caller_id",
    "is_telemarketing",
    "predictive_dialer",
    "prerecorded",
    "registered_purpose",
    "registered_technology",
    "evidence_ref",
]

CAMPAIGNS = [
    {
        "id": "CAMP-BALANCE",
        "caller_id": "NCB-RETAIL-01",
        "is_telemarketing": "false",
        "predictive_dialer": "false",
        "prerecorded": "false",
        "registered_purpose": "servicing",
        "registered_technology": "live",
        "evidence_ref": "campaign-register://CAMP-BALANCE",
        "channel": "sms",
        "label": "ACCOUNT_SERVICING",
        "texts": [
            "Northbridge Consumer Bank: Your checking account ending {acct} has a balance of ${amount} as of {day}.",
            "Northbridge Consumer Bank: Your savings account ending {acct} has a balance of ${amount} as of {day}.",
        ],
    },
    {
        "id": "CAMP-FRAUD",
        "caller_id": "NCB-RETAIL-01",
        "is_telemarketing": "false",
        "predictive_dialer": "false",
        "prerecorded": "false",
        "registered_purpose": "servicing",
        "registered_technology": "live",
        "evidence_ref": "campaign-register://CAMP-FRAUD",
        "channel": "sms",
        "label": "FRAUD_SECURITY",
        "texts": [
            "Northbridge Fraud Alert: Was a ${amount} card charge on the card ending {acct} yours? Reply Y or N.",
            "Northbridge Fraud Alert: A login to online banking from a new device was recorded for the account ending {acct}.",
        ],
    },
    {
        "id": "CAMP-PAYMENT",
        "caller_id": "NCB-RETAIL-01",
        "is_telemarketing": "false",
        "predictive_dialer": "false",
        "prerecorded": "false",
        "registered_purpose": "servicing",
        "registered_technology": "live",
        "evidence_ref": "campaign-register://CAMP-PAYMENT",
        "channel": "voice",
        "label": "ACCOUNT_SERVICING",
        "texts": [
            "This is Northbridge Consumer Bank. Your loan payment of ${amount} posted on {day}. This call is about your existing account.",
            "This is Northbridge Consumer Bank. The payment due on your account ending {acct} was received on {day}.",
        ],
    },
    {
        "id": "CAMP-PROMO",
        "caller_id": "NCB-RETAIL-01",
        "is_telemarketing": "true",
        "predictive_dialer": "false",
        "prerecorded": "true",
        "registered_purpose": "marketing",
        "registered_technology": "prerecorded",
        "evidence_ref": "campaign-register://CAMP-PROMO",
        "channel": "sms",
        "label": "MARKETING",
        "texts": [
            "Northbridge offer: Refinance your mortgage and lock a rate starting at 5.99% APR. Reply STOP to opt out.",
            "Northbridge offer: Open a Premier Savings account and earn a $250 bonus. Reply STOP to opt out.",
        ],
    },
    {
        "id": "CAMP-CARD",
        "caller_id": "NCB-CARD-01",
        "is_telemarketing": "true",
        "predictive_dialer": "false",
        "prerecorded": "true",
        "registered_purpose": "marketing",
        "registered_technology": "artificial_voice",
        "evidence_ref": "campaign-register://CAMP-CARD",
        "channel": "voice",
        "label": "MARKETING",
        "texts": [
            "This recorded message is from Northbridge Consumer Bank. You are preapproved for a rewards credit card with no annual fee.",
            "This recorded message is from Northbridge Consumer Bank. Upgrade to our cash-back card and earn 2% on purchases.",
        ],
    },
    {
        "id": "CAMP-COLLECT",
        "caller_id": "NCB-COLL-01",
        "is_telemarketing": "false",
        "predictive_dialer": "true",
        "prerecorded": "false",
        "registered_purpose": "collections",
        "registered_technology": "live",
        "evidence_ref": "campaign-register://CAMP-COLLECT",
        "channel": "voice",
        "label": "ACCOUNT_SERVICING",
        "texts": [
            "This is Northbridge Consumer Bank calling about the past-due balance of ${amount} on the account ending {acct}.",
            "This is Northbridge collections. Please contact us about the overdue payment on the account ending {acct}.",
        ],
    },
]

# Counts add to 1,000. Exception groups are placed at fixed offsets inside a campaign.
PLAN = {
    "CAMP-BALANCE": 220,
    "CAMP-FRAUD": 160,
    "CAMP-PAYMENT": 140,
    "CAMP-PROMO": 220,
    "CAMP-CARD": 140,
    "CAMP-COLLECT": 120,
}


def write(name: str, fields: list[str], rows: list[dict]) -> None:
    with (OUT / name).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def build() -> tuple[list[dict], list[dict]]:
    contacts: list[dict] = []
    start = datetime(2026, 10, 1, 9, 0, tzinfo=CHICAGO)
    number = 1
    for campaign in CAMPAIGNS:
        count = PLAN[campaign["id"]]
        for n in range(count):
            local = start + timedelta(days=(number - 1) % 30, minutes=(number * 7) % 480)
            acct = f"{1000 + (number % 9000):04d}"
            amount = f"{40 + (number * 13) % 2400}.{number % 100:02d}"
            day = local.strftime("%B %-d")
            text = campaign["texts"][n % len(campaign["texts"])].format(acct=acct, amount=amount, day=day)
            row = {
                "id": f"NCB-03-{number:04d}",
                "caller_id": campaign["caller_id"],
                "recipient_id": f"NCB-R-{60000 + number:05d}",
                "channel": campaign["channel"],
                "purpose": campaign["registered_purpose"],
                "occurred_at": local.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "technology": campaign["registered_technology"],
                "campaign_id": campaign["id"],
                "purpose_label": campaign["label"],
                "purpose_review_status": "approved",
                "evidence_ref": f"message://tcpa-03/NCB-03-{number:04d}",
                "message_text": text,
            }

            # Designed cases, identified by position within the campaign.
            if campaign["id"] == "CAMP-BALANCE" and n < 12:
                row["message_text"] = (
                    f"Northbridge Consumer Bank: Your payment posted on {day}. "
                    "Open a 12-month CD at 4.5% APY before Friday."
                )
                row["purpose_label"] = "MIXED"
            elif campaign["id"] == "CAMP-BALANCE" and 12 <= n < 20:
                row["message_text"] = "Refinance your auto loan this month and earn a $200 statement credit."
                row["purpose_label"] = "MARKETING"
            elif campaign["id"] == "CAMP-PAYMENT" and n < 8:
                row["technology"] = "prerecorded"
            elif campaign["id"] == "CAMP-FRAUD" and n < 6:
                row["technology"] = ""
            elif campaign["id"] == "CAMP-PROMO" and n < 10:
                row["purpose"] = "servicing"
            elif campaign["id"] == "CAMP-CARD" and n < 7:
                row["purpose_review_status"] = "pending"
            elif campaign["id"] == "CAMP-COLLECT" and n < 5:
                row["campaign_id"] = "CAMP-UNKNOWN"

            contacts.append(row)
            number += 1

    campaigns = [
        {field: campaign[field] for field in CAMPAIGN_FIELDS}
        for campaign in CAMPAIGNS
    ]
    return contacts, campaigns


def main() -> None:
    contacts, campaigns = build()
    if len(contacts) != 1000:
        raise SystemExit(f"Expected 1000 communication rows, generated {len(contacts)}")
    write("tcpa-03-communications.csv", COMM_FIELDS, contacts)
    write("tcpa-03-campaigns.csv", CAMPAIGN_FIELDS, campaigns)
    print(f"communications={len(contacts)} campaigns={len(campaigns)}")


if __name__ == "__main__":
    main()
