"""Build the fictional TCPA-27 artifact index and retention schedule."""

from __future__ import annotations

import hashlib

from practice_common import require_unique, write

COUNT = 1200
INDEX_FIELDS = [
    "id", "evidence_ref", "record_type", "recorded_sha256", "observed_sha256",
    "created_at", "deleted_at",
]
SCHEDULE_FIELDS = ["record_type", "min_retention_days", "source_ref"]
RECORD_TYPES = ("consent", "recording", "suppression", "complaint")


def digest(label: str) -> str:
    return hashlib.sha256(label.encode()).hexdigest()


def build() -> tuple[list[dict], list[dict]]:
    artifacts = []
    for n in range(1, COUNT + 1):
        artifact_id = f"NCB-27-{n:04d}"
        record_type = RECORD_TYPES[(n - 1) % len(RECORD_TYPES)]
        hashed = digest(artifact_id)
        row = {
            "id": artifact_id,
            "evidence_ref": f"artifact://{artifact_id}",
            "record_type": record_type,
            "recorded_sha256": hashed,
            "observed_sha256": hashed,
            "created_at": "2026-01-15",
            "deleted_at": "",
        }
        if 1121 <= n <= 1140:
            row["observed_sha256"] = digest(artifact_id + "-changed")
        elif 1141 <= n <= 1155:
            row["deleted_at"] = "2026-01-20"
        elif 1156 <= n <= 1165:
            row["record_type"] = "training-deck"
        elif 1166 <= n <= 1175:
            row["observed_sha256"] = ""
        elif 1176 <= n <= 1180:
            row["deleted_at"] = "2026-01-25"
        artifacts.append(row)
    schedule = [
        {"record_type": "consent", "min_retention_days": "365", "source_ref": "schedule://consent"},
        {"record_type": "recording", "min_retention_days": "365", "source_ref": "schedule://recording"},
        {"record_type": "suppression", "min_retention_days": "365", "source_ref": "schedule://suppression"},
        {"record_type": "complaint", "min_retention_days": "365", "source_ref": "schedule://complaint"},
    ]
    return artifacts, schedule


def main() -> None:
    artifacts, schedule = build()
    if len(artifacts) != COUNT:
        raise SystemExit(f"Expected {COUNT} artifacts, generated {len(artifacts)}")
    require_unique(artifacts)
    write("tcpa-27-artifact-index.csv", INDEX_FIELDS, artifacts)
    write("tcpa-27-retention-schedule.csv", SCHEDULE_FIELDS, schedule)
    print(f"artifacts={len(artifacts)} schedule={len(schedule)}")


if __name__ == "__main__":
    main()
