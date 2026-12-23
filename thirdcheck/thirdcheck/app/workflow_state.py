"""Small, UI-independent helpers for the auditor workspace."""

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone

from thirdcheck.planning import citations, potential_sources
from thirdcheck.workspace import export_workpapers


def ordered_test_ids(keys):
    """Sort numbered TCPA procedures first, followed by custom procedures."""
    def sort_key(key):
        match = re.fullmatch(r"TCPA-(\d+)", key)
        if match:
            return 0, int(match[1]), key
        prefix, sep, suffix = key.rpartition("-")
        return 1, prefix.casefold(), int(suffix) if sep and suffix.isdigit() else -1, key.casefold(), key

    return sorted(dict.fromkeys(keys), key=sort_key)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def evidence_roles(spec):
    roles = [{"table": spec.get("population_table", "communications"),
              "fields": spec["primary_fields"], "primary": True}]
    if spec.get("supporting_table"):
        roles.append({"table": spec["supporting_table"],
                      "fields": spec["supporting_fields"], "primary": False})
    roles.extend({**item, "primary": False} for item in spec.get("extra_files", []))
    return roles


def state_label(test_id, runs, prepared, conclusions):
    if test_id in conclusions:
        return "Review recorded"
    if test_id in runs:
        return "Awaiting review"
    if test_id in prepared:
        return "Evidence ready"
    return "Not started"


def invalidate_test(test_id, state):
    """Keep uploaded files, but remove results/reviews tied to changed evidence."""
    for name in ("runs", "conclusions", "result_reviews"):
        state.setdefault(name, {}).pop(test_id, None)


def engagement_zip(engagement, selected, tests, runs, conclusions, reviews, notes, history=None, archived=None, scope_assessment=None, coverage=None):
    """Export all tests without losing earlier runs when another test is opened."""
    buffer = io.BytesIO()
    plan = [{"test_id": key, "title": tests[key]["title"],
             "objective": tests[key]["objective"],
             "method": tests[key].get("method", "Manual"),
             "applies_to": tests[key].get("applicability", "Defined by the auditor for this engagement."),
             "steps": tests[key]["steps"],
             "automation_boundary": tests[key]["limitation"],
             "required_data": tests[key].get("required_data", []),
             "evidence_to_request": (tests[key]["evidence_requests"] if "evidence_requests" in tests[key]
                                     else potential_sources(tests[key])),
             "source_mapping": {"provision": tests[key]["provision"],
                                "source_ids": tests[key].get("source_ids", []),
                                "links": [{"label": label, "url": url} for label, url in citations(tests[key])]},
             "auditor_notes": notes.get(key, ""),
             "status": "Review recorded" if key in conclusions else
                       "Awaiting review" if key in runs else "Not started"}
            for key in ordered_test_ids(selected)]
    for item in plan:
        details = (coverage or {}).get(item["test_id"])
        if details:
            item["catalog_method"] = item["method"]
            item.update(details)
            if item["status"] != "Review recorded":
                if details["control"] == "Pending" or details["analytics"] == "Pending":
                    item["status"] = "In progress" if item["test_id"] in runs or details.get("control_evidence") else "Not started"
                elif details.get("control_evidence"):
                    item["status"] = "Awaiting review"
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("engagement.json", json.dumps(engagement, indent=2, default=str))
        archive.writestr("scope-assessment.json", json.dumps(scope_assessment or {}, indent=2, default=str))
        archive.writestr("audit-plan.json", json.dumps(plan, indent=2))
        archive.writestr("review-notes.json", json.dumps(conclusions, indent=2))
        archive.writestr("procedure-history.json", json.dumps(history or [], indent=2, default=str))
        archive.writestr("superseded-work.json", json.dumps(archived or [], indent=2, default=str))
        archive.writestr("README.txt", "DRAFT AUDIT WORKPAPERS\n"
                         "Automated checks cover limited assertions, not the whole audit procedure.\n"
                         "Review recorded means a reviewer note exists, not an independent sign-off.\n"
                         "Unperformed steps and unresolved evidence gaps remain with the auditor.\n")
        for test_id, run in runs.items():
            row_reviews = list(reviews.get(test_id, {}).values())
            payload = export_workpapers(run["report"], run["bundle"],
                                       run.get("engagement", engagement), row_reviews, row_reviews)
            archive.writestr(f"tests/{test_id}-workpapers.zip", payload)
            archive.writestr(f"tests/{test_id}-run-context.json", json.dumps({
                "sample": run.get("sample", False), "source": run.get("source"),
                "run_at": run.get("run_at"), "procedure_notes": run.get("procedure_notes", ""),
                "evidence_manifest": run.get("evidence_manifest", []),
                "result_exports": run.get("result_exports", []),
                "procedure_snapshot": run.get("procedure_snapshot"),
                "test_id": test_id}, indent=2))
    return buffer.getvalue()
