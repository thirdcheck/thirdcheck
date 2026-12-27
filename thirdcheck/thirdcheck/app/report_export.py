"""Readable workpapers: one for each test, and one report for the whole engagement.

Everything here is copied from recorded work. Nothing is concluded on the auditor's behalf.
"""
import html
from collections import Counter

from thirdcheck.cli import cell, render_report
from thirdcheck.planning import citations

STATUS = {
    "NO_EXCEPTION": "No exception",
    "POTENTIAL_EXCEPTION": "Potential exception",
    "INSUFFICIENT_DATA": "Missing or invalid evidence",
    "REVIEW_REQUIRED": "Auditor judgment required",
    "NOT_APPLICABLE": "Outside scope",
}
PRACTICE = "FICTIONAL PRACTICE DATA. Not engagement evidence."
AI_LIMIT = ("The model can miss opt-out requests, especially indirect or angry ones. "
            "Check that a sample of the messages it did not flag was reviewed.")


def completeness_text(run):
    """Say who confirmed completeness, and never imply that someone did."""
    if run.get("sample"):
        return "Not applicable. The files are fictional practice data."
    record = run.get("completeness")
    if not record:
        return "Not recorded for this run."
    if record.get("confirmed"):
        return f"The auditor confirmed that the files are complete. Reference: {record.get('reference', '')}"
    return "NOT CONFIRMED. The auditor had not checked the files against an independent source."


def ai_counts(run):
    items = (run.get("ai_review") or {}).get("items") or []
    return Counter(item["auditor_decision"] for item in items), items


def ai_text(run):
    counts, items = ai_counts(run)
    if not items:
        return ""
    decided = ", ".join(f"{label.lower()}: {number:,}" for label, number in counts.items())
    return (f"A model on {(run['ai_review'].get('location') or 'this computer')} suggested labels for "
            f"{len(items):,} messages. The auditor's decisions were {decided}. "
            f"Model: {items[0].get('model_repo', '')} {str(items[0].get('model_revision', ''))[:12]}. {AI_LIMIT}")


def decision_rows(reviews):
    return [(item["contact_id"], item["disposition"], item["reviewer"], item["note"])
            for item in (reviews or {}).values()]


def conclusion_lines(conclusion):
    if not conclusion:
        return ["**No conclusion has been recorded.**"]
    lines = [f"**{conclusion.get('disposition', '')}**", "",
             f"Reviewer: {conclusion.get('reviewer', '')}. Recorded: {conclusion.get('at', '')}.", "",
             conclusion.get("note", "")]
    if conclusion.get("historical_source"):
        lines += ["", f"Historical source: {conclusion['historical_source']}"]
    if conclusion.get("recheck"):
        lines += ["", f"**Needs another look:** {conclusion['recheck']}"]
    return lines


def test_workpaper(test_id, test, run, conclusion, reviews):
    """The auditor's work first, then the detailed results of the check."""
    lines = [f"# {test_id} · {test['title']}", "", "DRAFT WORKPAPER. Not an independent sign-off.", ""]
    if run.get("sample"):
        lines += [f"> **{PRACTICE}**", ""]
    lines += ["## Auditor's conclusion", "", *conclusion_lines(conclusion), "",
              "## Objective and requirement", "", test["objective"], "", f"Requirement: {test['provision']}", "",
              "## Evidence", "", f"Source: {run.get('source', '')}. Run: {run.get('run_at', '')}.", "",
              *[f"- {item['file']} ({item['used_as']}), SHA-256 {item['sha256']}" for item in run.get("files") or []], "",
              f"Completeness: {completeness_text(run)}", ""]
    if ai_text(run):
        lines += ["## AI assistance", "", ai_text(run), "", "See ai-suggestions.csv for each message.", ""]
    lines += ["## Decisions on individual records", ""]
    rows = decision_rows(reviews)
    if rows:
        lines += ["| Record | Decision | Reviewer | Reason and evidence |", "|---|---|---|---|"]
        lines += ["| " + " | ".join(cell(value) for value in row) + " |" for row in rows]
    else:
        lines += ["None recorded."]
    lines += ["", "## Limits of this test", "", test["limitation"], "", "---", ""]
    return "\n".join(lines) + "\n" + render_report(run["report"], single_test=test_id)


_STYLE = """
body{font:15px/1.55 Arial,Helvetica,sans-serif;color:#182c3b;max-width:900px;margin:32px auto;padding:0 20px}
h1{font-size:26px;margin-bottom:4px}h2{font-size:20px;border-bottom:2px solid #176d73;padding-bottom:4px;margin-top:34px}
h3{font-size:17px;margin:28px 0 6px}h4{font-size:14px;margin:16px 0 4px;color:#39717b}
table{border-collapse:collapse;width:100%;margin:8px 0}th,td{border:1px solid #ccd8de;padding:6px 8px;text-align:left;vertical-align:top}
th{background:#edf2f5}.note{white-space:pre-wrap}.flag{background:#fff1df;border:1px solid #f0cc97;padding:8px 12px}
.muted{color:#617581}@media print{body{margin:0}h3{page-break-after:avoid}}
"""


def _e(value):
    return html.escape(str(value if value is not None else ""))


def _table(headings, rows):
    return ("<table><tr>" + "".join(f"<th>{_e(h)}</th>" for h in headings) + "</tr>"
            + "".join("<tr>" + "".join(f"<td>{_e(c)}</td>" for c in row) + "</tr>" for row in rows) + "</table>")


def engagement_report(engagement, plan, tests, runs, conclusions, reviews, archived=None):
    """One page for the whole engagement. It opens in a browser or Word."""
    planned = [item for item in plan if item["test_id"] != "TCPA-01"]
    recorded = [item for item in planned if item["test_id"] in conclusions]
    exceptions = sum((run["report"].get("summary") or {}).get("POTENTIAL_EXCEPTION", 0)
                     for run in runs.values() if not run.get("sample"))
    confirmed = sum(item["disposition"] == "Confirmed exception"
                    for key, group in reviews.items() if not (runs.get(key) or {}).get("sample")
                    for item in group.values())
    practice = [key for key, run in runs.items() if run.get("sample")]
    out = [f"<h1>{_e(engagement.get('name', 'Audit engagement'))}</h1>",
           f"<p class='muted'>{_e(engagement.get('organization', ''))} · Audit period {_e(engagement.get('start', ''))} to "
           f"{_e(engagement.get('end', ''))} · Lead auditor: {_e(engagement.get('reviewer') or 'not recorded')}</p>",
           "<p class='flag'><b>Draft for auditor review.</b> This report collects recorded work. "
           "It is not a legal opinion, an independent sign-off or evidence of compliance.</p>"]
    if practice:
        out.append(f"<p class='flag'><b>{PRACTICE}</b> These tests used practice files: {_e(', '.join(practice))}. "
                   "They are left out of the totals below.</p>")
    out += ["<h2>Summary</h2>",
            f"<p>{len(recorded)} of {len(planned)} planned tests have a recorded conclusion. "
            f"Automated checks flagged {exceptions:,} potential exceptions, and the auditor confirmed {confirmed:,}. "
            "A potential exception is not a finding until the auditor confirms it.</p>",
            _table(["Test", "Work performed", "Potential exceptions", "Auditor's conclusion"], [
                (f"{item['test_id']} · {item['title']}", _performed(item, runs),
                 (runs[item["test_id"]]["report"].get("summary") or {}).get("POTENTIAL_EXCEPTION", 0)
                 if item["test_id"] in runs else "—",
                 _short_conclusion(conclusions.get(item["test_id"])))
                for item in planned]),
            "<h2>Scope and method</h2>",
            "<p>Fixed rules checked the records supplied for each test. The auditor decided which tests apply, "
            "reviewed the results and wrote the conclusions. Checks cover only the records supplied.</p>"]
    out.append("<h2>Tests</h2>")
    for item in planned:
        out += _test_section(item, tests[item["test_id"]], runs.get(item["test_id"]),
                             conclusions.get(item["test_id"]), reviews.get(item["test_id"]))
    kept = [entry for entry in archived or [] if (entry.get("conclusion") or {}).get("note")]
    if kept:
        out += ["<h2>Earlier conclusions</h2>", "<p>These were replaced. They are kept for traceability.</p>",
                _table(["Test", "Why it was replaced", "Earlier conclusion", "Reviewer"], [
                    (entry["test_id"], entry.get("reason", ""),
                     f"{entry['conclusion'].get('disposition', '')}: {entry['conclusion']['note']}",
                     entry["conclusion"].get("reviewer", "")) for entry in kept])]
    return ("<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Draft audit report</title>"
            f"<style>{_STYLE}</style></head><body>" + "\n".join(out) + "</body></html>")


def _performed(item, runs):
    run = runs.get(item["test_id"])
    parts = []
    if run:
        parts.append("Practice run" if run.get("sample") else "Automated check")
    if item.get("control_evidence"):
        parts.append("Evidence reviewed by the auditor")
    return " and ".join(parts) or "Not performed"


def _short_conclusion(conclusion):
    if not conclusion:
        return "Not recorded"
    return conclusion.get("disposition", "") + (" (needs another look)" if conclusion.get("recheck") else "")


def _test_section(item, test, run, conclusion, reviews):
    out = [f"<h3>{_e(item['test_id'])} · {_e(test['title'])}</h3>", f"<p>{_e(test['objective'])}</p>",
           "<h4>Requirement</h4><p>" + _e(test["provision"]) + "<br>" + " · ".join(
               f"<a href='{_e(url)}'>{_e(label)}</a>" for label, url in citations(test)) + "</p>",
           f"<h4>Work performed</h4><p>{_e(_performed(item, {item['test_id']: run} if run else {}))}</p>"]
    if item.get("skip_reason"):
        out.append("<p class='flag'>The records were not tested with the automated check. "
                   f"Reason: {_e(item['skip_reason'])}</p>")
    if item.get("control_evidence"):
        out.append(f"<p class='note'>{_e(item['control_evidence'])}</p>")
    if item.get("auditor_notes"):
        out.append(f"<h4>Additional instructions</h4><p class='note'>{_e(item['auditor_notes'])}</p>")
    if run:
        if run.get("sample"):
            out.append(f"<p class='flag'><b>{PRACTICE}</b></p>")
        summary = run["report"].get("summary") or {}
        out += [f"<h4>Evidence</h4><p>{_e(run.get('source', ''))}<br>Completeness: {_e(completeness_text(run))}</p>",
                "<h4>Results</h4>", _table(["Result", "Records"], [
                    (label, f"{summary[key]:,}") for key, label in STATUS.items() if summary.get(key)])]
        if ai_text(run):
            out.append(f"<h4>AI assistance</h4><p>{_e(ai_text(run))}</p>")
        rows = decision_rows(reviews)
        flagged = sum(summary.get(key, 0) for key in ("POTENTIAL_EXCEPTION", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"))
        if rows:
            out += ["<h4>Decisions on individual records</h4>",
                    _table(["Record", "Decision", "Reviewer", "Reason and evidence"], rows)]
        if flagged > len(rows):
            out.append(f"<p class='flag'>{flagged - len(rows):,} items that need review have no recorded decision.</p>")
    out.append("<h4>Auditor's conclusion</h4>")
    if conclusion:
        out.append(f"<p><b>{_e(conclusion.get('disposition', ''))}</b> · {_e(conclusion.get('reviewer', ''))} · "
                   f"{_e(str(conclusion.get('at', ''))[:10])}</p><p class='note'>{_e(conclusion.get('note', ''))}</p>")
        if conclusion.get("historical_source"):
            out.append(f"<p>Historical source: {_e(conclusion['historical_source'])}</p>")
        if conclusion.get("recheck"):
            out.append(f"<p class='flag'><b>Needs another look.</b> {_e(conclusion['recheck'])}</p>")
    else:
        out.append("<p class='flag'>No conclusion has been recorded.</p>")
    gaps = (item.get("rule_coverage") or {}).get("unverified_periods")
    out.append(f"<h4>Limits</h4><p>{_e(test['limitation'])}"
               + (f" No checked rule covers {_e(', '.join(gaps))}." if gaps else "") + "</p>")
    return out
