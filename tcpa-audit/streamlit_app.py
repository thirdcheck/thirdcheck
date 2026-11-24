"""Run with: streamlit run streamlit_app.py"""

import hashlib
import json
from copy import deepcopy
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from regaudit import load_catalog, run_audit
from regaudit.planning import METHODS, citations, potential_sources
from regaudit.workspace import (
    TABLE_FIELDS,
    TEST_IDS,
    bundle_from_tables,
    csv_bytes,
    export_workpapers,
    flatten_bundle,
    map_rows,
    period_issues,
    read_json,
    read_table,
    readiness,
    review_record,
    templates_zip,
    validate_bundle,
)
from slm_demo import (
    SLM_CHANNELS,
    SLM_DISPOSITIONS,
    SLM_SAMPLES,
    SLM_TESTS,
    build_slm_review_record,
    highlighted_html,
    run_evidence_analysis,
    slm_available,
)

ROOT = Path(__file__).resolve().parent
PACK = load_catalog()
TESTS = {test["id"]: test for test in PACK["tests"]}
PAGES = [
    "Overview",
    "Audit checklist",
    "Data workspace",
    "Run analytics",
    "Results & review",
    "Evidence review (SLM)",
]
STATUS_LABELS = {
    "NO_EXCEPTION": "No exception detected",
    "POTENTIAL_EXCEPTION": "Potential exception",
    "INSUFFICIENT_DATA": "Missing or invalid evidence",
    "REVIEW_REQUIRED": "Review needed",
    "NOT_APPLICABLE": "Not applicable",
}
TABLE_LABELS = {
    "communications": "Communication attempts",
    "consents": "Consent history",
    "suppressions": "Effective suppressions",
    "dnc_checks": "Historical DNC checks",
}

st.set_page_config(
    page_title="RegAudit · Auditor workspace", page_icon="🔎", layout="wide"
)
st.markdown(
    """<style>
.stMainBlockContainer {max-width: 1280px; padding-top: 2.4rem; padding-bottom: 3rem;}
h1, h2, h3 {letter-spacing: -0.035em;}
[data-testid="stMetric"] {background: white; border: 1px solid #dce5eb; border-radius: 12px; padding: 17px 20px;}
[data-testid="stMetricLabel"] {color: #536675;}
[data-testid="stSidebar"] {border-right: 1px solid #dce5eb;}
.hero {background: #102e42; color: #fff; padding: 32px 36px; border-radius: 16px; margin: 8px 0 24px;}
.hero h2 {color: #fff; margin: 8px 0 12px; font-size: 2rem;}
.hero p {color: #d3e5ee; max-width: 740px; font-size: 1.05rem; margin: 0;}
.eyebrow {color: #77d4d6; font-size: .75rem; text-transform: uppercase; letter-spacing: .14em; font-weight: 700;}
</style>""",
    unsafe_allow_html=True,
)

if "page" not in st.session_state:
    st.session_state.page = "Overview"
if "engagement" not in st.session_state:
    st.session_state.engagement = {
        "name": "TCPA audit",
        "organization": "",
        "reviewer": "",
        "start": date(2026, 10, 1),
        "end": date(2026, 10, 31),
    }
if "reviews" not in st.session_state:
    st.session_state.reviews = {}
    st.session_state.review_history = []
if "slm_reviews" not in st.session_state:
    st.session_state.slm_reviews = []
if "slm_task_id" not in st.session_state:
    st.session_state.slm_task_id = "TCPA-07"


def navigate(page):
    st.session_state.page = page


def open_slm_demo(task_id):
    st.session_state.slm_task_id = task_id
    st.session_state.page = "Evidence review (SLM)"


def clear_results():
    for key in ("report", "run_bundle", "run_engagement", "run_selection"):
        st.session_state.pop(key, None)
    st.session_state.reviews = {}
    st.session_state.review_history = []
    st.session_state["generation"] = st.session_state.get("generation", 0) + 1


def load_bundle(bundle, label):
    validate_bundle(bundle)
    clear_results()
    st.session_state.bundle = deepcopy(bundle)
    st.session_state.source_label = label


def execute(selected):
    bundle = st.session_state.bundle
    engagement = st.session_state.engagement
    problems = period_issues(bundle, engagement["start"], engagement["end"])
    if problems:
        raise ValueError(" ".join(problems))
    if not bundle["communications"]:
        raise ValueError("Load at least one communication before running analytics.")
    report = run_audit(bundle, test_ids=selected)
    clear_results()
    st.session_state.report = report
    st.session_state.run_bundle = deepcopy(bundle)
    st.session_state.run_engagement = deepcopy(engagement)
    st.session_state.run_selection = list(selected)


def sample_bundle():
    return read_json((ROOT / "examples/tcpa-bank.json").read_bytes())


def demo(run=True):
    load_bundle(sample_bundle(), "Sample bank · fictional data")
    st.session_state.engagement = {
        "name": "Sample bank — October 2026",
        "organization": "Fictional Bank A",
        "reviewer": "",
        "start": date(2026, 10, 1),
        "end": date(2026, 10, 31),
    }
    if run:
        execute(TEST_IDS)
        navigate("Results & review")
    else:
        navigate("Data workspace")


def intro(title, description, step=None):
    if step:
        st.caption(f"AUDITOR WORKSPACE  /  {step}")
    st.title(title)
    st.write(description)


def empty_workspace():
    st.info(
        "Start with the fictional bank example, or upload your own evidence in Data workspace."
    )
    st.button("Try sample bank data", type="primary", on_click=demo)
    st.button("Go to data workspace", on_click=navigate, args=("Data workspace",))


with st.sidebar:
    st.markdown("## 🔎 RegAudit")
    st.caption("REGULATION → EVIDENCE → REVIEW")
    st.radio("Workspace navigation", PAGES, key="page", label_visibility="collapsed")
    st.divider()
    st.caption("CURRENT ENGAGEMENT")
    st.write(st.session_state.engagement["name"])
    st.caption(st.session_state.get("source_label", "No evidence loaded"))
    if "bundle" in st.session_state:
        st.caption(
            f"{len(st.session_state.bundle['communications'])} communication records"
        )
    st.divider()
    st.caption("TCPA · US federal · research prototype")
    st.caption("29 proposed procedures · 5 executable checks")
    st.caption("Supported event dates: Jan 6–Nov 24, 2026 (UTC).")
    st.caption(
        "Session workspace. Download workpapers before closing; notes are not automatically saved to disk."
    )

page = st.session_state.page
if st.session_state.get("notice"):
    st.success(st.session_state.pop("notice"))

if page == "Overview":
    intro(
        "Plan TCPA tests from regulation to evidence.",
        "Identify possible audit tests, understand how each can be performed, and determine which organizational data or procedural evidence you need.",
    )
    st.markdown(
        """<div class="hero"><div class="eyebrow">The purpose of this project</div>
    <h2>What can we test, how can we test it, and what evidence do we need?</h2>
    <p>Connect a TCPA provision to suggested audit steps, assess the role of analytics and procedural review, and identify potential data sources.</p></div>""",
        unsafe_allow_html=True,
    )
    st.subheader("Choose a testing approach for each audit question")
    st.table(
        pd.DataFrame(
            [
                {
                    "Approach": "Analytics-led",
                    "What the auditor can do": "Apply defined comparisons or calculations across reliable records.",
                    "Example": "Compare contact timestamps with recipient-local calling hours.",
                },
                {
                    "Approach": "Analytics + procedural review",
                    "What the auditor can do": "Analyze records and examine the process or underlying evidence.",
                    "Example": "Match consent history to calls, then review consent artifacts.",
                },
                {
                    "Approach": "Procedural / judgment-led",
                    "What the auditor can do": "Inspect documents, interview owners, conduct walkthroughs or assess meaning and adequacy.",
                    "Example": "Assess whether the DNC policy and training address the applicable requirements.",
                },
            ]
        )
    )
    st.caption(
        "These are assessment methods, not software availability labels. One procedure can contain both analytical and procedural steps. Analytics can support parts of a judgment-led procedure without resolving the whole audit question."
    )
    st.subheader("What is documented, and what is implemented?")
    a, b = st.columns(2)
    a.metric("Candidate procedures documented", len(PACK["tests"]))
    b.metric("Analytical checks implemented so far", len(TEST_IDS))
    st.info(
        "29 is the current starter catalog, not an exhaustive count of possible TCPA tests. Five procedures have working analytical code. The other 24 have no executor yet; several also have analytics potential. They are not a group of 24 procedural-only tests."
    )
    st.caption(
        "The catalog also includes supporting audit practices such as population reconciliation and finding review. These are identified as audit methodology rather than separate TCPA mandates."
    )
    st.subheader("Preview a suggested test and its evidence")
    preview_id = st.selectbox(
        "Select a test to understand its design",
        list(TESTS),
        index=list(TESTS).index("TCPA-13"),
        format_func=lambda key: f"{key} · {TESTS[key]['title']}",
    )
    preview_test = TESTS[preview_id]
    with st.container(border=True):
        st.markdown("**Audit question**")
        st.write(preview_test["objective"])
        left, right = st.columns(2)
        with left:
            st.markdown(
                "**Testing approach: " + METHODS[preview_test["automation"]] + "**"
            )
            for i, step in enumerate(preview_test["steps"], 1):
                st.write(f"{i}. {step}")
            st.markdown("**Where analytics or judgment reaches its limit**")
            st.write(preview_test["limitation"])
        with right:
            st.markdown("**Potential organizational data / evidence sources**")
            for source in potential_sources(preview_test):
                st.write("• " + source)
            st.markdown("**Regulatory basis**")
            st.write(preview_test["provision"])
            for label, url in citations(preview_test):
                st.markdown(f"[{label}]({url})")
        st.caption(
            "Software availability: "
            + (
                "Analytical check implemented."
                if preview_test["executor"]
                else "No executor implemented yet. See the testing approach above for analytics potential."
            )
        )
    st.caption(
        "Source links open the official text for auditor reference. Procedure steps are proposed audit methods derived from the mapped provisions; the regulation does not prescribe this exact checklist. The catalog research snapshot remains November 2, 2026; assess the rule version applicable to your audit period."
    )
    st.subheader("Use the workspace")
    left, right = st.columns(2)
    left.button(
        "Explore the checklist",
        type="primary",
        width="stretch",
        on_click=navigate,
        args=("Audit checklist",),
    )
    right.button("Try sample bank data", width="stretch", on_click=demo)
    st.write(
        "Start with the checklist to choose audit questions and evidence. The sample demonstration uses eight fictional contacts to illustrate only the five implemented checks."
    )
    st.caption(
        "Full-population testing requires a complete, reliable population from all relevant systems. Running a check over every uploaded row alone does not establish that completeness."
    )
    with st.expander("What will I see in the sample?"):
        st.table(
            pd.DataFrame(
                [
                    {
                        "Contact": "C001",
                        "Scenario": "All five metadata checks find no exception.",
                    },
                    {
                        "Contact": "C002",
                        "Scenario": "Contact at 9:30 p.m. in the recipient’s timezone.",
                    },
                    {
                        "Contact": "C003",
                        "Scenario": "No matching approved prior consent.",
                    },
                    {
                        "Contact": "C004",
                        "Scenario": "Contact during an effective suppression interval.",
                    },
                    {
                        "Contact": "C005",
                        "Scenario": "National DNC match with no approved exception.",
                    },
                    {
                        "Contact": "C006",
                        "Scenario": "Stale registry snapshot; screening cannot establish a clean result.",
                    },
                    {"Contact": "C007", "Scenario": "Recipient timezone missing."},
                    {
                        "Contact": "C008",
                        "Scenario": "Consent-test applicability unresolved.",
                    },
                ]
            )
        )

elif page == "Audit checklist":
    intro(
        "TCPA audit checklist",
        "29 proposed procedures. Filter the program, then open a procedure to see the actual steps and evidence requirements.",
        "01 / PLAN",
    )
    a, b, c = st.columns([2, 1, 1])
    query = a.text_input(
        "Search procedures", placeholder="Consent, vendors, exemptions…"
    )
    area = b.selectbox(
        "Audit area", ["All areas"] + sorted({t["area"] for t in PACK["tests"]})
    )
    mode = c.selectbox(
        "Availability", ["All procedures", "Ready to run", "Procedure only"]
    )
    filtered = [
        t
        for t in PACK["tests"]
        if (not query or query.lower() in json.dumps(t).lower())
        and (area == "All areas" or t["area"] == area)
        and (
            mode == "All procedures"
            or (t["implementation"] == "implemented") == (mode == "Ready to run")
        )
    ]
    st.caption(
        f"{len(filtered)} of 29 procedures shown. Population potential depends on complete, reliable data and reviewed applicability."
    )
    st.dataframe(
        pd.DataFrame(
            [
                {
                    "ID": t["id"],
                    "Procedure": t["title"],
                    "Approach": t["automation"].title(),
                    "Population potential": t["full_population_feasibility"],
                    "Software": "Ready to run" if t["executor"] else "Procedure only",
                }
                for t in filtered
            ]
        ),
        hide_index=True,
        width="stretch",
    )
    if filtered:
        selected = st.selectbox(
            "Open a procedure",
            [t["id"] for t in filtered],
            format_func=lambda key: f"{key} · {TESTS[key]['title']}",
        )
        test = TESTS[selected]
        with st.container(border=True):
            st.subheader(test["title"])
            st.write(test["objective"])
            st.markdown("**Applies to**")
            st.write(test["applicability"])
            left, right = st.columns([1.5, 1])
            with left:
                st.markdown("**Audit steps**")
                for i, step in enumerate(test["steps"], 1):
                    st.write(f"{i}. {step}")
                st.markdown("**Automation boundary**")
                st.write(test["limitation"])
            with right:
                st.markdown("**Evidence to request**")
                for source in potential_sources(test):
                    st.write("• " + source)
                st.markdown("**Source mapping**")
                st.write(test["provision"])
                for label, url in citations(test):
                    st.markdown(f"[{label}]({url})")
            if test["executor"]:
                st.success(
                    "This procedure has an executable analytical check. Human evidence review may still be required."
                )
            else:
                st.info(
                    "Procedure only: the current engine does not execute this test."
                )
            if selected in SLM_TESTS:
                st.button(
                    f"Open optional local SLM review for {selected}",
                    on_click=open_slm_demo,
                    args=(selected,),
                )
    st.download_button(
        "Download the complete checklist",
        (ROOT / "docs/tcpa-test-catalog.md").read_bytes(),
        "tcpa-audit-checklist.md",
        "text/markdown",
    )

elif page == "Data workspace":
    intro(
        "Prepare your evidence",
        "Inspect the sample, set the audit period, or load your own communication and supporting records.",
        "02 / PREPARE",
    )
    with st.expander("Engagement details", expanded=True):
        e = st.session_state.engagement
        with st.form("engagement_form"):
            a, b = st.columns(2)
            name = a.text_input("Engagement name", value=e["name"])
            organization = b.text_input("Organization", value=e["organization"])
            start = a.date_input("Audit start (UTC)", value=e["start"])
            end = b.date_input("Audit end (UTC)", value=e["end"])
            reviewer = st.text_input("Lead reviewer", value=e["reviewer"])
            st.caption(
                "Changing engagement details clears prior results and review notes. Download existing workpapers first."
            )
            if st.form_submit_button("Save engagement"):
                if not name.strip() or start > end:
                    st.error("Enter an engagement name and a valid date range.")
                else:
                    new = dict(
                        name=name.strip(),
                        organization=organization,
                        reviewer=reviewer,
                        start=start,
                        end=end,
                    )
                    if new != e:
                        clear_results()
                        st.session_state.engagement = new
                    st.session_state.notice = "Engagement details saved."
                    st.rerun()
    preview, uploads = st.tabs(["Current evidence", "Upload / replace evidence"])
    with preview:
        if "bundle" not in st.session_state:
            empty_workspace()
        else:
            bundle = st.session_state.bundle
            st.caption(st.session_state.source_label)
            table = st.selectbox(
                "Evidence table",
                list(TABLE_FIELDS),
                format_func=lambda key: TABLE_LABELS[key],
            )
            flat = flatten_bundle(bundle)
            st.dataframe(
                pd.DataFrame(flat[table], columns=TABLE_FIELDS[table]),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download this table as CSV",
                csv_bytes(flat[table], TABLE_FIELDS[table]),
                f"{table}.csv",
                "text/csv",
            )
            st.button(
                "Check readiness and run",
                type="primary",
                on_click=navigate,
                args=("Run analytics",),
            )
        st.button("Load / reset sample data", on_click=demo, args=(False,))
    with uploads:
        st.caption(
            "Replacing evidence clears previous results and review notes. Each file is limited to 20 MB in this local prototype."
        )
        a, b = st.columns(2)
        a.download_button(
            "Download blank CSV templates",
            templates_zip(),
            "regaudit-templates.zip",
            "application/zip",
        )
        b.download_button(
            "Download sample CSV tables",
            templates_zip(sample_bundle()),
            "regaudit-sample-tables.zip",
            "application/zip",
        )
        with st.expander("How to prepare the files"):
            st.write(
                "One file per table. Excel uploads read the first worksheet. Use values, not formulas. Keep identifiers and timestamps as text; timestamps need a UTC offset, such as 2026-10-15T18:00:00Z."
            )
            st.write(
                "Separate multiple channels or purposes with semicolons. For each test, applicability is yes, no, or unknown; yes and no need a supporting evidence reference. Blank applicability remains unresolved."
            )
            st.write(
                "Completeness declarations are auditor assertions supported by reconciliation workpapers. Do not mark a missing extract complete."
            )
            st.download_button(
                "Download the full data guide",
                (ROOT / "docs/data-contract.md").read_bytes(),
                "data-contract.md",
                "text/markdown",
            )
        upload_mode = st.radio(
            "Upload format",
            ["CSV / Excel tables", "Prepared JSON bundle"],
            horizontal=True,
        )
        if upload_mode == "Prepared JSON bundle":
            uploaded = st.file_uploader("Upload an evidence bundle", type=["json"])
            if uploaded and st.button("Load JSON evidence", type="primary"):
                try:
                    load_bundle(read_json(uploaded.getvalue()), uploaded.name)
                    st.session_state.notice = "Evidence loaded. Open Current evidence to inspect it, then Run analytics."
                    st.rerun()
                except (ValueError, TypeError, UnicodeError) as exc:
                    st.error(str(exc))
        else:
            tables, declarations = {}, {}
            upload_errors = []
            for table, fields in TABLE_FIELDS.items():
                with st.expander(
                    TABLE_LABELS[table], expanded=table == "communications"
                ):
                    upload = st.file_uploader(
                        f"Upload {TABLE_LABELS[table].lower()}",
                        type=["csv", "xlsx"],
                        key=f"file_{table}",
                    )
                    if upload:
                        try:
                            headers, records = read_table(
                                upload.getvalue(), upload.name
                            )
                            st.caption(
                                f"{len(records)} records found. Map your columns below; exact template headings are matched automatically."
                            )
                            stamp = hashlib.sha256(upload.getvalue()).hexdigest()[:12]
                            mapping = {}
                            with st.expander("Column mapping", expanded=False):
                                cols = st.columns(2)
                                for i, field in enumerate(fields):
                                    options = ["— Not provided —"] + headers
                                    source = cols[i % 2].selectbox(
                                        field,
                                        options,
                                        index=options.index(field)
                                        if field in headers
                                        else 0,
                                        key=f"map_{table}_{stamp}_{field}",
                                    )
                                    mapping[field] = (
                                        "" if source == options[0] else source
                                    )
                            tables[table] = map_rows(records, mapping)
                            st.dataframe(
                                pd.DataFrame(tables[table]).head(5),
                                hide_index=True,
                                width="stretch",
                            )
                        except Exception as exc:
                            upload_errors.append(f"{TABLE_LABELS[table]}: {exc}")
                            st.error(upload_errors[-1])
                    if table != "communications":
                        complete = st.checkbox(
                            "I have reconciled this complete historical table (including an evidenced empty table).",
                            key=f"complete_{table}",
                        )
                        ref = st.text_input(
                            "Completeness evidence reference",
                            key=f"complete_ref_{table}",
                            placeholder="Workpaper or source-system reference",
                        )
                        declarations[table] = {
                            "complete": complete,
                            "evidence_ref": ref.strip(),
                        }
            a, b = st.columns(2)
            expected_text = a.text_input(
                "Independent expected contact count",
                placeholder="Leave blank if not established",
            )
            count_ref = b.text_input("Count reconciliation evidence reference")
            if st.button(
                "Load mapped evidence",
                type="primary",
                disabled=bool(upload_errors) or "communications" not in tables,
            ):
                try:
                    expected = int(expected_text) if expected_text.strip() else None
                    if expected is not None and expected < 0:
                        raise ValueError("Expected count cannot be negative.")
                    bundle = bundle_from_tables(
                        tables,
                        declarations,
                        {
                            "expected_contacts": expected,
                            "evidence_ref": count_ref.strip(),
                        },
                    )
                    load_bundle(bundle, "Uploaded bank evidence")
                    st.session_state.notice = "Evidence loaded. Inspect Current evidence, then open Run analytics."
                    st.rerun()
                except (ValueError, TypeError) as exc:
                    st.error(str(exc))

elif page == "Run analytics":
    intro(
        "Check readiness. Run the tests.",
        "Select the analytical checks for this engagement. Evidence gaps remain visible in the results.",
        "03 / EXECUTE",
    )
    if "bundle" not in st.session_state:
        empty_workspace()
    else:
        bundle, engagement = st.session_state.bundle, st.session_state.engagement
        st.write(
            f"**{engagement['name']}** · {engagement['start']} to {engagement['end']} (UTC)"
        )
        st.dataframe(pd.DataFrame(readiness(bundle)), hide_index=True, width="stretch")
        issues = period_issues(bundle, engagement["start"], engagement["end"])
        for issue in issues:
            st.error(issue)
        st.caption(
            "Pack support: Jan 6–Nov 24, 2026. Contacts outside these dates will receive missing-evidence results; use a reviewed pack for other periods."
        )
        selected = st.multiselect(
            "Checks to run",
            TEST_IDS,
            default=TEST_IDS,
            format_func=lambda key: f"{key} · {TESTS[key]['title']}",
        )
        st.info(
            "The other 24 catalog procedures require separate audit work. Matching source counts alone does not establish full-population assurance."
        )
        if "report" in st.session_state:
            st.caption(
                "Running again replaces the current results and clears reviewer notes. Download workpapers first."
            )
        if st.button(
            "Run selected checks",
            type="primary",
            disabled=bool(issues) or not selected or not bundle["communications"],
        ):
            try:
                execute(selected)
                st.success(
                    "Analysis complete. Open Results & review to inspect the output."
                )
            except (ValueError, TypeError) as exc:
                st.error(str(exc))
        if "report" in st.session_state:
            st.button(
                "View results",
                type="primary",
                on_click=navigate,
                args=("Results & review",),
            )

elif page == "Results & review":
    intro(
        "From results to evidence.",
        "Review each analytical result, inspect the source records, and document your conclusion.",
        "04 / REVIEW",
    )
    if "report" not in st.session_state:
        st.info(
            "No analytical run yet. Try the sample or run checks against your loaded evidence."
        )
        st.button("Try sample bank data", type="primary", on_click=demo)
        st.button("Go to run analytics", on_click=navigate, args=("Run analytics",))
    else:
        report = st.session_state.report
        bundle = st.session_state.run_bundle
        count = report["population"]["supplied_contacts"]
        if st.session_state.source_label.startswith("Sample"):
            st.info(
                "SAMPLE RUN · All eight contacts and their evidence are fictional. The dataset includes deliberate exceptions and evidence gaps."
            )
        st.caption(
            f"{st.session_state.run_engagement['name']} · {len(report['selected_test_ids'])} checks · {report['generated_at'][:19].replace('T', ' ')} UTC"
        )
        a, b, c, d = st.columns(4)
        a.metric("Contacts processed", count)
        b.metric(
            "Contacts with potential exceptions",
            report["unique_contacts_with_potential_exceptions"],
        )
        c.metric(
            "Results needing evidence or review",
            report["summary"].get("INSUFFICIENT_DATA", 0)
            + report["summary"].get("REVIEW_REQUIRED", 0),
        )
        d.metric("Reviewer notes saved", len(st.session_state.reviews))
        st.subheader("Results by analytical test")
        coverage = [
            row
            for row in report["coverage"]
            if row["test_id"] in report["selected_test_ids"]
        ]
        rows = []
        for row in coverage:
            counts = row["counts"]
            rows.append(
                {
                    "Test": row["test_id"],
                    "Analytical check": row["title"],
                    "No exception": counts["NO_EXCEPTION"],
                    "Potential exceptions": counts["POTENTIAL_EXCEPTION"],
                    "Missing evidence": counts["INSUFFICIENT_DATA"],
                    "Review needed": counts["REVIEW_REQUIRED"],
                    "Excluded": counts["NOT_APPLICABLE"],
                    "Assessment coverage": f"{row['assessment_coverage']:.0%}"
                    if row["assessment_coverage"] is not None
                    else "—",
                }
            )
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
        st.caption(
            "Counts above are test-contact results, not legal violations. One contact can appear in several tests. Assessment coverage is not a compliance score."
        )
        findings_tab, evidence_tab, download_tab = st.tabs(
            ["Inspect & review", "Input evidence", "Workpapers & coverage"]
        )
        with findings_tab:
            a, b = st.columns([1, 2])
            control = a.selectbox(
                "Filter by check",
                ["All checks"] + report["selected_test_ids"],
                format_func=lambda key: (
                    key if key == "All checks" else f"{key} · {TESTS[key]['title']}"
                ),
            )
            statuses = b.multiselect(
                "Show dispositions",
                list(STATUS_LABELS),
                default=["POTENTIAL_EXCEPTION", "INSUFFICIENT_DATA", "REVIEW_REQUIRED"],
                format_func=lambda key: STATUS_LABELS[key],
            )
            filtered = [
                r
                for r in report["results"]
                if r["status"] in statuses
                and (control == "All checks" or r["test_id"] == control)
            ]
            st.caption(
                f"Showing {len(filtered)} of {len(report['results'])} analytical results. Add “No exception detected” to see clean results."
            )
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Test": r["test_id"],
                            "Contact": r["contact_id"],
                            "Result": STATUS_LABELS[r["status"]],
                            "Reason": r["reason"],
                            "Reviewer disposition": st.session_state.reviews.get(
                                (r["test_id"], r["contact_id"]), {}
                            ).get("disposition", "Open"),
                        }
                        for r in filtered
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
            if filtered:
                choices = {f"{r['test_id']} / {r['contact_id']}": r for r in filtered}
                choice = st.selectbox("Open a result", list(choices))
                result = choices[choice]
                st.markdown(
                    f"**{TESTS[result['test_id']]['title']} · {result['contact_id']}**"
                )
                st.write(result["reason"])
                st.caption(
                    "Evidence references (recorded references; artifacts are not downloaded or authenticated):"
                )
                for ref in result["evidence_refs"]:
                    st.code(ref, language=None)
                contact = next(
                    row
                    for row in bundle["communications"]
                    if row["id"] == result["contact_id"]
                )
                with st.expander("Contact and linked supporting records"):
                    st.json(contact)
                    for table in ("consents", "suppressions", "dnc_checks"):
                        related = [
                            row
                            for row in bundle.get(table, [])
                            if row.get("contact_id") == contact["id"]
                            or (
                                contact.get("caller_id")
                                and contact.get("recipient_id")
                                and row.get("caller_id") == contact.get("caller_id")
                                and row.get("recipient_id")
                                == contact.get("recipient_id")
                            )
                        ]
                        st.write(TABLE_LABELS[table])
                        st.json(related)
                key = (result["test_id"], result["contact_id"])
                previous = st.session_state.reviews.get(key, {})
                generation = st.session_state.get("generation", 0)
                with st.form(f"review_{generation}_{choice}"):
                    a, b = st.columns(2)
                    options = [
                        "Open",
                        "Confirmed exception",
                        "Explained / no finding",
                        "More evidence needed",
                    ]
                    disposition = a.selectbox(
                        "Reviewer disposition",
                        options,
                        index=options.index(previous.get("disposition", "Open")),
                    )
                    reviewer = b.text_input(
                        "Reviewer name",
                        value=previous.get(
                            "reviewer", st.session_state.run_engagement["reviewer"]
                        ),
                    )
                    note = st.text_area(
                        "Rationale and supporting evidence",
                        value=previous.get("note", ""),
                        placeholder="Explain your assessment and reference supporting evidence.",
                    )
                    st.caption(
                        "Notes are kept in this session and included in your download. The original analytical result remains unchanged."
                    )
                    if st.form_submit_button("Save review note", type="primary"):
                        try:
                            saved = review_record(
                                result["test_id"],
                                result["contact_id"],
                                disposition,
                                reviewer,
                                note,
                            )
                            st.session_state.reviews[key] = saved
                            st.session_state.review_history.append(saved.copy())
                            st.session_state.notice = "Review note saved in this session. Download workpapers to retain it."
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
        with evidence_tab:
            table = st.selectbox(
                "Inspect input table",
                list(TABLE_FIELDS),
                format_func=lambda key: TABLE_LABELS[key],
            )
            flat = flatten_bundle(bundle)
            st.dataframe(
                pd.DataFrame(flat[table], columns=TABLE_FIELDS[table]),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Download original run input",
                json.dumps(bundle, indent=2),
                "run-input.json",
                "application/json",
            )
        with download_tab:
            st.write(
                "The download contains the original input, results, readable report, engagement details, current reviewer notes, and the session’s review history."
            )
            st.download_button(
                "Download audit workpapers (.zip)",
                export_workpapers(
                    report,
                    bundle,
                    st.session_state.run_engagement,
                    list(st.session_state.reviews.values()),
                    st.session_state.review_history,
                ),
                "regaudit-workpapers.zip",
                "application/zip",
                type="primary",
            )
            st.download_button(
                "Download results as CSV",
                csv_bytes(
                    report["results"],
                    ["test_id", "contact_id", "status", "reason", "evidence_refs"],
                ),
                "analytical-results.csv",
                "text/csv",
            )
            st.subheader("Procedures not executed")
            remaining = [
                row for row in report["coverage"] if row["execution"] == "NOT_EXECUTED"
            ]
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Test": row["test_id"],
                            "Procedure": row["title"],
                            "Status": "Not executed",
                        }
                        for row in remaining
                    ]
                ),
                hide_index=True,
                width="stretch",
            )
            st.write(
                "**Population reconciliation:** "
                + report["population"]["count_reconciliation"]
            )
            st.write(
                "Full-population assurance has not been established by this application."
            )
            with st.expander("Run provenance and limitations"):
                st.json(
                    {
                        key: report[key]
                        for key in [
                            "pack_version",
                            "input_sha256",
                            "pack_sha256",
                            "code_sha256",
                            "supported_event_dates",
                        ]
                    }
                )
                for limitation in report["limitations"]:
                    st.write("• " + limitation)

elif page == "Evidence review (SLM)":
    intro(
        "Evidence review (optional local SLM)",
        "Run the private Phase 4 local GGUF model on one TCPA-07 or TCPA-03 communication item. Suggestions never clear a finding automatically; invalid or uncertain output routes to human review.",
        "05 / SLM DEMO",
    )
    if not slm_available():
        st.warning(
            "Optional `audit-llm` extra is not installed in this environment. Install `../audit-llm` alongside `regaudit[app]` to run local SLM inference. The core `regaudit` engine requires no model dependency."
        )
    else:
        st.info(
            "Private dev build: Qwen3-4B Q4_K_M with GBNF grammar constraints (`audit_llm.analyze_evidence`). All interpretations require auditor confirmation."
        )
    task_id = st.selectbox(
        "TCPA procedure",
        list(SLM_TESTS),
        index=list(SLM_TESTS).index(st.session_state.get("slm_task_id", "TCPA-07")),
        format_func=lambda key: f"{key} · {TESTS[key]['title']}",
    )
    st.session_state.slm_task_id = task_id
    samples = SLM_SAMPLES[task_id]
    sample_names = [s["name"] for s in samples]
    sample_choice = st.selectbox("Fictional sample item", sample_names)
    selected_sample = next(s for s in samples if s["name"] == sample_choice)

    left, right = st.columns([1.1, 1])
    with left:
        st.subheader("Evidence item")
        with st.form("slm_evidence_form"):
            a, b = st.columns(2)
            channel = a.selectbox(
                "Channel",
                list(SLM_CHANNELS),
                index=list(SLM_CHANNELS).index(selected_sample["channel"]),
            )
            direction = b.selectbox(
                "Direction",
                ["inbound", "outbound"],
                index=0 if selected_sample["direction"] == "inbound" else 1,
            )
            input_ref = st.text_input(
                "Evidence reference",
                value=selected_sample["input_ref"],
            )
            context = st.text_area(
                "Context (not quoted as evidence)",
                value=selected_sample["context"],
                height=68,
            )
            evidence_text = st.text_area(
                "Communication text",
                value=selected_sample["text"],
                height=110,
            )
            submitted = st.form_submit_button(
                "Analyze evidence",
                type="primary",
                disabled=not slm_available(),
            )
        if submitted:
            if not evidence_text.strip():
                st.error("Enter communication text to analyze.")
            else:
                try:
                    st.session_state.slm_analysis = run_evidence_analysis(
                        task_id,
                        evidence_text,
                        {
                            "channel": channel,
                            "direction": direction,
                            "context": context.strip() or None,
                            "input_ref": input_ref.strip() or None,
                        },
                    )
                    st.session_state.slm_analyzed_text = evidence_text
                except Exception as exc:
                    st.error(f"Local SLM run failed: {exc}")

    with right:
        st.subheader("SLM suggestion & review status")
        analysis = st.session_state.get("slm_analysis")
        if not analysis or analysis["tcpa_test_id"] != task_id:
            st.caption(
                "Submit an evidence item on the left to inspect the local model's suggested label, evidence span, and review routing."
            )
        else:
            if not analysis["valid"]:
                st.error(
                    "Invalid output routed to human review: "
                    + "; ".join(analysis["violations"])
                )
            elif analysis["review_required"]:
                st.warning(
                    "Review required: uncertain, partial-scope, or mixed evidence must be confirmed by an auditor."
                )
            else:
                st.success(
                    "Schema-valid suggestion (no automatic review flag; auditor confirmation still required)."
                )
            m1, m2 = st.columns(2)
            m1.metric("Suggested label", analysis["label"])
            m2.metric(
                "Review status",
                "Review required" if analysis["review_required"] else "Suggested clear",
            )
            st.markdown("**Highlighted evidence span**")
            source_text = st.session_state.get(
                "slm_analyzed_text", selected_sample["text"]
            )
            st.markdown(
                highlighted_html(source_text, analysis.get("evidence_span")),
                unsafe_allow_html=True,
            )
            details = {
                "tcpa_test_id": analysis["tcpa_test_id"],
                "task": analysis["task"],
                "valid": analysis["valid"],
                "evidence_span": analysis["evidence_span"],
                "review_required": analysis["review_required"],
                "input_ref": analysis["input_ref"],
                "model_repo": analysis["model_repo"],
                "model_revision": analysis["model_revision"],
                "model_file": analysis["model_file"],
                "schema_version": analysis["schema_version"],
            }
            if analysis["task"] == "revocation_intent":
                details["requested_scope"] = analysis["requested_scope"]
                details["requested_channels"] = analysis["requested_channels"]
            st.json(details)

            with st.form("slm_auditor_decision"):
                c1, c2 = st.columns(2)
                disposition = c1.selectbox("Auditor decision", list(SLM_DISPOSITIONS))
                reviewer = c2.text_input(
                    "Reviewer name",
                    value=st.session_state.engagement.get("reviewer", ""),
                )
                note = st.text_area(
                    "Auditor rationale",
                    placeholder="Confirm, override, or request supporting evidence.",
                )
                if st.form_submit_button("Save SLM review decision"):
                    try:
                        saved = build_slm_review_record(
                            analysis, disposition, reviewer, note
                        )
                        st.session_state.slm_reviews.append(saved)
                        st.session_state.notice = (
                            "SLM review decision saved in this session."
                        )
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    if st.session_state.slm_reviews:
        st.subheader("Saved SLM review decisions (this session)")
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Test": r["tcpa_test_id"],
                        "Ref": r["input_ref"],
                        "Suggested": r["suggested_label"],
                        "Valid": r["valid"],
                        "Review flag": r["review_required"],
                        "Decision": r["disposition"],
                        "Reviewer": r["reviewer"],
                    }
                    for r in st.session_state.slm_reviews
                ]
            ),
            hide_index=True,
            width="stretch",
        )
        st.download_button(
            "Download SLM review log (.json)",
            json.dumps(st.session_state.slm_reviews, indent=2),
            "slm-evidence-reviews.json",
            "application/json",
        )
