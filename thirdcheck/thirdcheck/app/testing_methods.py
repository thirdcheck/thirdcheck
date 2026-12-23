"""Engagement-specific choices. Catalog capabilities never change."""
from thirdcheck.app.procedure_runner import PROCEDURE_SPECS

CONTROL = "Control testing"
DATA = "Analytics"
BOTH = "Both"


def available(key):
    spec = PROCEDURE_SPECS.get(key, {})
    return bool(spec.get("primary_fields") and spec.get("runner") != "manual")


def chosen(ss, key):
    if not available(key):
        return CONTROL
    return ss.get("testing_methods", {}).get(key, DATA)


def coverage(ss, key):
    method = chosen(ss, key)
    if key == "TCPA-01":
        return {"method": "Scope assessment", "analytics": "No automated check available",
                "control": "Scope confirmed" if ss.scope_assessment.get("approved") else "Scope pending"}
    run = ss.runs.get(key)
    return {
        "method": method,
        "analytics": ("No automated check available" if not available(key) else
                      "Analytics not performed" if method == CONTROL else
                      "Pending" if not run else "Practice run" if run.get("sample") else "Run recorded"),
        "control": ("Not selected" if method == DATA else
                    "Evidence recorded" if ss.manual_evidence.get(key) else "Pending"),
        "skip_reason": ss.skip_reasons.get(key, ""),
        "control_evidence": ss.manual_evidence.get(key, ""),
    }
