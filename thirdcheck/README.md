# ThirdCheck

**Augmenting the third line, from regulation to workpaper.**

An open-source Python foundation for **regulation-specific audit programs and population analytics**, initially for bank and financial-services internal audit.

ThirdCheck connects a regulatory provision to a proposed audit procedure, required data, evidence, automation potential and reviewer disposition. It helps answer: **What should we test, which tests can cover the population, and what remains untested?**

The Streamlit workspace offers **29 proposed TCPA procedures**. Of these, **25 have executable checks on uploaded tables**, including procedures that also require human review. The Python core uses the standard library. The workspace can optionally use the local evidence model for TCPA-03 and TCPA-07. The auditor determines applicability and approves conclusions.

[See the product vision, workflow diagram and roadmap](../README.md#product-vision).

## Location in the shared repository

This independent TCPA audit prototype lives in `thirdcheck/`. From the repository root, run `cd thirdcheck` before using the commands below.

## Open the auditor workspace

The Streamlit app guides auditors through Audit Planning, Fieldwork and Reporting. It supports CSV and Excel uploads, column mapping, readiness checks, reviewer decisions and downloadable workpapers.

Use **Python 3.11+** for the interface (tested with Python 3.12 and Streamlit 1.66.1):

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[app]'
.venv/bin/thirdcheck app
```

Your browser opens http://127.0.0.1:8501. On Windows, use `.venv\Scripts\` instead of `.venv/bin/`.

**Start with fictional data.** In Audit Planning, create an engagement and include TCPA-13. In Fieldwork, download the practice CSV for that test, upload it through the audit data workflow and review the mapped fields before running the check.

A source checkout saves engagements in `audit-data/`. An installed copy uses your own application folder, which `thirdcheck app` prints when it starts. Saved engagements can retain files and review decisions on local disk. Use fictional data and keep the prototype local. It is not configured for shared bank deployment.

### If you used it before the rename

The folder was `tcpa-audit/` and the package was `regaudit`. Create a new `.venv` in `thirdcheck/`. Engagements saved in `tcpa-audit/audit-data/` still open. To keep everything in one place, close the app and move that folder to `thirdcheck/audit-data/`. The older `REGAUDIT_DATA_DIR` setting still works.

## Try the command-line example

Python 3.11+ with an IANA timezone database is required. macOS and most Linux environments provide one; on Windows, install the `tzdata` package if needed.

From the repository directory, no installation is necessary:

```sh
python3 -m thirdcheck catalog
python3 -m thirdcheck catalog --implemented
python3 -m thirdcheck show TCPA-04
python3 -m thirdcheck run --input thirdcheck/examples/tcpa-bank.json --output audit-output
python3 -m unittest discover -s tests -v
```

Optional installation provides the `thirdcheck` command:

```sh
python3 -m pip install -e .
thirdcheck catalog --automation hybrid --json
```

The synthetic bank example contains eight contacts. Its expected findings include five distinct contacts with potential exceptions: late contact, missing prior consent, contact during suppression, registry match and stale registry snapshot. It also demonstrates missing timezone evidence and unresolved applicability. The runner writes `audit.json` and `audit.md`, including all record dispositions and the 24 procedures it did not execute.

## What can be tested across a population?

| Audit area | Approach | Covered by the example |
|---|---|---|
| Recipient-local calling hours | Deterministic timestamp and timezone comparison | Yes |
| Prior consent | Match reviewed permission history before each contact; inspect artifacts separately | Metadata check |
| Effective suppression | Join every contact to approved suppression intervals | Yes |
| National do-not-call screening | Review historical screening matches and exception evidence | Metadata check |
| Registry freshness | Compare snapshot acquisition time with each contact | Yes |
| Request handling and propagation | Reconstruct request-to-suppression workflow | Outside this example |
| Bank messaging exemptions | Validate eligibility, event/account counts and opt-outs | Outside this example |
| Dialer behavior and abandonment | Reconstruct and aggregate raw call events | Outside this example |
| Recordings, scripts and disclosures | Content screening plus human review and functional tests | Outside this example |
| Governance, vendors and remediation | Walkthroughs, evidence review and retesting | Outside this example |

Read the [full test catalog](docs/tcpa-test-catalog.md), which provides specific steps, data requirements, source mappings and automation limitations for all 29 tests.

## Python API

```python
import json
from pathlib import Path
from thirdcheck import list_tests, run_audit

tests = list_tests("tcpa", implemented_only=True)
bundle = json.loads(Path("thirdcheck/examples/tcpa-bank.json").read_text())
report = run_audit(bundle)
print(report["unique_contacts_with_potential_exceptions"])
```

Use the [data contract](docs/data-contract.md) to map organization data. Every executable test needs an evidenced applicability decision; missing facts remain unresolved. Caller and recipient identifiers should be stable internal tokens. External artifact references are recorded but never fetched.

## Interpreting results

| Disposition | Meaning |
|---|---|
| `NO_EXCEPTION` | This limited check detected no exception using the supplied, reviewed metadata |
| `POTENTIAL_EXCEPTION` | An analytical condition needs validation and disposition |
| `INSUFFICIENT_DATA` | Required evidence is missing or invalid |
| `REVIEW_REQUIRED` | Applicability, historical rule coverage or an evidence judgment remains unresolved |
| `NOT_APPLICABLE` | An evidenced scoping decision excludes this test for the contact |
| `NOT_EXECUTED` | Catalog procedure has no executor, or the supplied population is empty |

Assessment coverage is reported per test. Passing five checks does not mean passing TCPA. Processing every supplied row does not prove that all organization activity was supplied. The report deliberately leaves full-population assurance unestablished; the auditor must reconcile source systems and evaluate data accuracy.

## Legal version and scope

Select the actual audit period. Each procedure has its own rule periods in [the catalog](thirdcheck/packs/tcpa.json). These describe software coverage. The auditor must verify legal applicability for the dates and jurisdictions under review.

This local preview covers January 1, 2025 through December 22, 2026. TCPA-01, 26, 28 and 29 are audit procedures. TCPA-02, 03, 05, 06, 09, 25 and 27 compare supplied evidence independently of legal effective dates. The remaining 18 have dated federal criteria. The software screens individual assertions. It cannot establish legal compliance or the applicability of a bank exemption.

| Test | Evidence for historical screening |
| --- | --- |
| TCPA-07 | Use an approved signal. Before April 11, 2025, document `method_review=prior_confirmed` and `method_evidence_ref`. Through November 24, 2026, review reasonable methods and waiver scope. From November 25 provide the reviewed method (`reasonable` when no exclusive method applies or `designated_valid` after verifying designation, disclosure and use), its evidence reference, `original_purpose` (marketing or informational) and the informational category when applicable. Marketing cases must cover voice and SMS. Route uncertain cases to the auditor. |
| TCPA-08 and TCPA-12 | Select the deadline by receipt or request date in UTC. Through April 10, 2025, screen internal do-not-call requests against 30 calendar days. Set `request_type=internal_dnc` on TCPA-08 for those rows. Refer other earlier revocations for review. From April 11 use an evidenced calendar and a 10-business-day maximum. Check reasonableness separately. TCPA-12 compares request and activation dates. Review continuity and any early termination separately. |
| TCPA-17 | Until November 25, 2026 only `customer_provided` qualifies for this check. From that date, also recognize `authorized_family` (authorized on the account), `customer_inbound_call` and `other_financial_institution_records` with a `number_source_ref`. Verify the underlying source. |

The catalog links to the [2025 effective date](https://www.federalregister.gov/d/2024-23605), [limited waiver](https://docs.fcc.gov/public/attachments/DA-25-312A1_Rcd.pdf), [waiver extension](https://docs.fcc.gov/public/attachments/DA-26-12A1.pdf) and [November 2026 amendment](https://www.federalregister.gov/d/2026-21821). The engagement ZIP includes period gaps and versions in `audit-plan.json`. Analytical workpapers identify the rules used, source links and limitations. Grouped tests can be withheld if excluding records would distort the result.

The catalog is a proposed, scoped bank audit program. It is not an exhaustive inventory of federal TCPA law. State restrictions, FTC TSR, FDCPA/Regulation F, international rules and telecom-provider-specific obligations require separate scope assessments and rule packs.

## Design and next steps

The [main README](../README.md#product-vision) covers the audit workflow, AI boundaries, what works today and what is planned. Legal-pack approval and remediation tracking remain future work.

The runtime is in-memory and unbenchmarked for large bank populations. Production adoption should add a validated SQL/DuckDB execution layer, partition-level reconciliation, access controls and reviewer workflow. Do not assume changing the compute backend preserves the audit semantics without equivalence tests.

Licensed under [Apache 2.0](LICENSE). See [contribution guidelines](CONTRIBUTING.md) and [data handling](SECURITY.md).
