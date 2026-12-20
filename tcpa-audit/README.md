# RegAudit

An open-source Python foundation for **regulation-specific audit programs and population analytics**, initially for bank and financial-services internal audit.

RegAudit connects a regulatory provision to a proposed audit procedure, required data, evidence, automation potential and reviewer disposition. It helps answer: **What should we test, which tests can cover the population, and what remains untested?**

This alpha contains a TCPA catalog with **29 proposed procedures and 5 executable checks**, plus a **Streamlit auditor workspace**. The core engine uses the Python standard library; the optional interface adds Streamlit, pandas and openpyxl. It does not call an AI service, infer legal applicability, or issue an audit opinion. The project name is provisional; package-registry availability has not been checked.

## Location in the shared repository

This independent TCPA audit prototype lives in `tcpa-audit/`. From the repository root, run `cd tcpa-audit` before using the commands below. The existing Workpaper application has its own setup and entry point.

## Open the auditor workspace

The Streamlit app runs in your browser and provides the checklist, a one-click fictional bank example, CSV/Excel uploads with column mapping, readiness checks, selectable analytics, reviewer notes and downloadable workpapers.

Use **Python 3.11+** for the interface (tested with Python 3.12 and Streamlit 1.66.1):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[app]'
.venv/bin/python -m streamlit run streamlit_app.py
```

Open http://127.0.0.1:8501. On Windows, use `.venv\Scripts\python` instead of `.venv/bin/python`.

**Start with “Try sample bank data” on Overview.** This loads eight fictional contacts, runs all five checks and displays the results. Use **Audit checklist** to read all procedures, or **Data workspace** to inspect the source tables and download sample CSV files. See the [auditor walkthrough](docs/app-guide.md).

The app binds to localhost by default. Data and reviewer notes remain in the current server-side session; download the workpaper ZIP before ending the session. This release has no persistent engagement database, authentication, reviewer authorization or signed audit trail. Do not expose this local prototype as a shared bank service without adding those controls.

## Try the working example

Python 3.9+ with an IANA timezone database is required. macOS and most Linux environments provide one; on Windows, install the `tzdata` package if needed.

From the repository directory, no installation is necessary:

```sh
python3 -m regaudit catalog
python3 -m regaudit catalog --implemented
python3 -m regaudit show TCPA-04
python3 -m regaudit run --input examples/archive/tcpa-bank.json --output audit-output
python3 -m unittest discover -s tests -v
```

Optional installation provides the `regaudit` command:

```sh
python3 -m pip install -e .
regaudit catalog --automation hybrid --json
```

The synthetic bank example contains eight contacts. Its expected findings include five distinct contacts with potential exceptions: late contact, missing prior consent, contact during suppression, registry match and stale registry snapshot. It also demonstrates missing timezone evidence and unresolved applicability. The runner writes `audit.json` and `audit.md`, including all record dispositions and the 24 procedures it did not execute.

## What can be tested across a population?

| Audit area | Approach | Implemented in this alpha |
|---|---|---|
| Recipient-local calling hours | Deterministic timestamp and timezone comparison | Yes |
| Prior consent | Match reviewed permission history before each contact; inspect artifacts separately | Metadata check |
| Effective suppression | Join every contact to approved suppression intervals | Yes |
| National do-not-call screening | Review historical screening matches and exception evidence | Metadata check |
| Registry freshness | Compare snapshot acquisition time with each contact | Yes |
| Request handling and propagation | Reconstruct request-to-suppression workflow | Procedure only |
| Bank messaging exemptions | Validate eligibility, event/account counts and opt-outs | Procedure only |
| Dialer behavior and abandonment | Reconstruct and aggregate raw call events | Procedure only |
| Recordings, scripts and disclosures | Content screening plus human review and functional tests | Procedure only |
| Governance, vendors and remediation | Walkthroughs, evidence review and retesting | Procedure only |

Read the [full test catalog](docs/tcpa-test-catalog.md), which provides specific steps, data requirements, source mappings and automation limitations for all 29 tests.

## Python API

```python
import json
from pathlib import Path
from regaudit import list_tests, run_audit

tests = list_tests("tcpa", implemented_only=True)
bundle = json.loads(Path("examples/archive/tcpa-bank.json").read_text())
report = run_audit(bundle)
print(report["unique_contacts_with_potential_exceptions"])
```

Use the [data contract](docs/data-contract.md) to map organization data. Every executable test needs an evidenced applicability decision; missing facts remain unresolved. Caller and recipient identifiers should be stable internal tokens. External artifact references are recorded but never fetched.

## Interpreting results

| Disposition | Meaning |
|---|---|
| `NO_EXCEPTION` | This limited check detected no exception using the supplied, reviewed metadata |
| `POTENTIAL_EXCEPTION` | An analytical condition needs validation and disposition |
| `INSUFFICIENT_DATA` | Required evidence is missing, invalid or outside the pack's supported dates |
| `REVIEW_REQUIRED` | Applicability or an evidence judgment remains unresolved |
| `NOT_APPLICABLE` | An evidenced scoping decision excludes this test for the contact |
| `NOT_EXECUTED` | Catalog procedure has no executor, or the supplied population is empty |

Assessment coverage is reported per test. Passing five checks does not mean passing TCPA. Processing every supplied row does not prove that all organization activity was supplied. The report deliberately leaves full-population assurance unestablished; the auditor must reconcile source systems and evaluate data accuracy.

## Legal version and scope

Research date: **November 2, 2026**. The initial pack is deliberately limited to UTC event dates **January 6–November 24, 2026**. These are software support bounds, not the inception or expiration of TCPA obligations. Earlier and later events receive `INSUFFICIENT_DATA`. Within those bounds, the team still needs an approved applicability memo and independent legal-change review.

The November 25, 2026 rule changes the revocation framework and financial-institution number-source provision; updating the engine's date bound alone is insufficient. See the [Federal Register rule](https://www.govinfo.gov/content/pkg/FR-2026-10-26/html/2026-21821.htm) and [legal notes](docs/legal-notes.md).

The catalog is a proposed, scoped bank audit program. It is not an exhaustive inventory of federal TCPA law. State restrictions, FTC TSR, FDCPA/Regulation F, international rules and telecom-provider-specific obligations require separate scope assessments and rule packs.

## Design and next steps

The [project design](docs/design.md) covers the complete engagement workflow, regulation-pack model, AI boundaries and delivery roadmap. The prototype handles catalog discovery → prepared data → analytics → session-based reviewer dispositions → evidence exports. Source-system integrations, persistent engagements, manual workpaper completion, legal-pack approval and remediation tracking remain future work.

The runtime is in-memory and unbenchmarked for large bank populations. Production adoption should add a validated SQL/DuckDB execution layer, partition-level reconciliation, access controls and reviewer workflow. Do not assume changing the compute backend preserves the audit semantics without equivalence tests.

MIT licensed. See [contribution guidelines](CONTRIBUTING.md) and [data handling](SECURITY.md).
