"""Small, UI-independent helpers for the auditor workspace."""

import hashlib
import io
import json
import re
import zipfile
from copy import deepcopy
from datetime import datetime, timezone

from thirdcheck.app.report_export import engagement_report, test_workpaper
from thirdcheck.planning import citations, potential_sources
from thirdcheck.workspace import csv_bytes, export_workpapers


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
        return ("Conclusion needs another look" if conclusions[test_id].get("recheck")
                else "Review recorded")
    if test_id in runs:
        return "Awaiting review"
    if test_id in prepared:
        return "Evidence ready"
    return "Not started"


def supersede_test(test_id, state, reason):
    """Clear results that no longer apply, keeping what the auditor wrote in history.

    The evidence itself is not copied, so removing a file still removes its contents.
    Returns True when there was auditor work to keep.
    """
    run = state.get("runs", {}).get(test_id) or {}
    conclusion = state.get("conclusions", {}).get(test_id)
    reviews = state.get("result_reviews", {}).get(test_id) or {}
    kept = bool(conclusion or reviews)
    if kept:
        report = run.get("report", {})
        state.setdefault("archived_work", []).append({
            "test_id": test_id, "archived_at": utc_now(), "reason": reason,
            "conclusion": deepcopy(conclusion), "reviews": deepcopy(reviews),
            "run_summary": {"run_at": run.get("run_at"), "source": run.get("source"),
                            "sample": run.get("sample", False), "summary": report.get("summary"),
                            "input_sha256": report.get("input_sha256")} if run else None})
        state["notice"] = (f"{reason}. Your earlier {test_id} decisions and conclusion are kept under "
                           "Reporting → Procedure revisions and superseded work.")
    invalidate_test(test_id, state)
    return kept


def same_run(old, new):
    """True when the same rules checked the same data."""
    keys = ("input_sha256", "pack_sha256", "code_sha256", "selected_test_ids")
    return bool(old) and all(old["report"].get(k) == new["report"].get(k) for k in keys)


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
             "status": state_label(key, runs, {}, conclusions) if key in conclusions else
                       "Awaiting review" if key in runs else "Not started"}
            for key in ordered_test_ids(selected)]
    for item in plan:
        details = (coverage or {}).get(item["test_id"])
        if details:
            item["catalog_method"] = item["method"]
            item.update(details)
            if item["test_id"] not in conclusions:
                if details["control"] == "Pending" or details["analytics"] == "Pending":
                    item["status"] = "In progress" if item["test_id"] in runs or details.get("control_evidence") else "Not started"
                elif details.get("control_evidence"):
                    item["status"] = "Awaiting review"
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("engagement-report.html", engagement_report(
            engagement, plan, tests, runs, conclusions, reviews, archived))
        archive.writestr("engagement.json", json.dumps(engagement, indent=2, default=str))
        archive.writestr("scope-assessment.json", json.dumps(scope_assessment or {}, indent=2, default=str))
        archive.writestr("audit-plan.json", json.dumps(plan, indent=2))
        archive.writestr("review-notes.json", json.dumps(conclusions, indent=2))
        archive.writestr("procedure-history.json", json.dumps(history or [], indent=2, default=str))
        archive.writestr("superseded-work.json", json.dumps(archived or [], indent=2, default=str))
        archive.writestr("README.txt", "DRAFT AUDIT WORKPAPERS\n"
                         "Start with engagement-report.html. It opens in a browser or Word.\n"
                         "The tests folder has the detailed workpaper and data for each test.\n"
                         "Automated checks cover limited assertions, not the whole audit procedure.\n"
                         "Review recorded means a reviewer note exists, not an independent sign-off.\n"
                         "Unperformed steps and unresolved evidence gaps remain with the auditor.\n")
        for test_id, run in runs.items():
            row_reviews = list(reviews.get(test_id, {}).values())
            conclusion = conclusions.get(test_id)
            extra = {"conclusion.json": json.dumps(conclusion, indent=2, default=str)} if conclusion else {}
            items = (run.get("ai_review") or {}).get("items")
            if items:
                extra["ai-suggestions.csv"] = csv_bytes(items, list(items[0]))
            payload = export_workpapers(
                run["report"], run["bundle"], run.get("engagement", engagement), row_reviews, row_reviews,
                readable=test_workpaper(test_id, tests[test_id], run, conclusion, reviews.get(test_id)),
                practice=bool(run.get("sample")), extra=extra)
            archive.writestr(f"tests/{test_id}-workpapers.zip", payload)
            archive.writestr(f"tests/{test_id}-run-context.json", json.dumps({
                "sample": run.get("sample", False), "source": run.get("source"),
                "completeness": run.get("completeness"), "ai_review": run.get("ai_review"),
                "run_at": run.get("run_at"), "procedure_notes": run.get("procedure_notes", ""),
                "evidence_manifest": run.get("evidence_manifest", []),
                "result_exports": run.get("result_exports", []),
                "procedure_snapshot": run.get("procedure_snapshot"),
                "test_id": test_id}, indent=2))
    return buffer.getvalue()
