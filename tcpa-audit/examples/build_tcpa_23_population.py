"""Build the fictional October 2026 TCPA-23 fax advertising population."""

from __future__ import annotations

from datetime import datetime, timedelta

from practice_common import UTC, require_unique, stamp, write

COUNT = 1200
COMM_FIELDS = [
    "id", "caller_id", "recipient_id", "channel", "purpose", "occurred_at",
    "is_advertisement", "notice_review_status", "fax_scope", "evidence_ref",
]
CONSENT_FIELDS = [
    "id", "caller_id", "recipient_id", "channels", "purposes", "valid_from",
    "valid_to", "level", "review_status", "evidence_ref",
]
SUPP_FIELDS = [
    "id", "caller_id", "recipient_id", "channels", "purposes", "valid_from",
    "valid_to", "evidence_ref",
]
CALLER = "NCB-RETAIL-01"


def occurred_at(n: int) -> datetime:
    day = 1 + ((n - 1) % 28)
    return datetime(2026, 10, day, 17, (n * 2) % 60, tzinfo=UTC)


def permission(n: int, recipient: str, *, status: str = "approved", start: datetime | None = None) -> dict:
    return {
        "id": f"FAXCON-23-{n:04d}",
        "caller_id": CALLER,
        "recipient_id": recipient,
        "channels": "fax",
        "purposes": "marketing",
        "valid_from": stamp(start or datetime(2026, 1, 15, 0, 0, tzinfo=UTC)),
        "valid_to": "",
        "level": "written",
        "review_status": status,
        "evidence_ref": f"faxperm://FAXCON-23-{n:04d}",
    }


def build() -> tuple[list[dict], list[dict], list[dict]]:
    communications = []
    consents = []
    suppressions = []
    for n in range(1, COUNT + 1):
        when = occurred_at(n)
        fax_id = f"NCB-23-{n:04d}"
        recipient = f"NCB-R-23-{n:04d}"
        row = {
            "id": fax_id,
            "caller_id": CALLER,
            "recipient_id": recipient,
            "channel": "fax",
            "purpose": "marketing",
            "occurred_at": stamp(when),
            "is_advertisement": "true",
            "notice_review_status": "approved",
            "fax_scope": "yes",
            "evidence_ref": f"fax://{fax_id}",
        }
        include_permission = True
        permission_status = "approved"
        if 1101 <= n <= 1120:
            suppressions.append({
                "id": f"FAXSUP-23-{n:04d}",
                "caller_id": CALLER,
                "recipient_id": recipient,
                "channels": "fax",
                "purposes": "marketing",
                "valid_from": stamp(when - timedelta(days=3)),
                "valid_to": "",
                "evidence_ref": f"faxopt://FAXSUP-23-{n:04d}",
            })
        elif 1121 <= n <= 1140:
            include_permission = False
        elif 1141 <= n <= 1150:
            permission_status = "pending"
        elif 1151 <= n <= 1160:
            row["notice_review_status"] = "pending"
        elif 1161 <= n <= 1170:
            row["is_advertisement"] = "false"
            row["notice_review_status"] = ""
            include_permission = False
        elif 1171 <= n <= 1176:
            row["fax_scope"] = "no"
        elif 1177 <= n <= 1184:
            row["is_advertisement"] = ""
        elif 1185 <= n <= 1190:
            row["occurred_at"] = "not-a-timestamp"
        communications.append(row)
        if include_permission:
            consents.append(permission(n, recipient, status=permission_status))
    return communications, consents, suppressions


def main() -> None:
    communications, consents, suppressions = build()
    if len(communications) != COUNT:
        raise SystemExit(f"Expected {COUNT} communications, generated {len(communications)}")
    require_unique(communications)
    require_unique(consents)
    require_unique(suppressions)
    write("tcpa-23-communications.csv", COMM_FIELDS, communications)
    write("tcpa-23-consents.csv", CONSENT_FIELDS, consents)
    write("tcpa-23-suppressions.csv", SUPP_FIELDS, suppressions)
    print(
        f"communications={len(communications)} consents={len(consents)} "
        f"suppressions={len(suppressions)}"
    )


if __name__ == "__main__":
    main()
