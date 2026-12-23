# ThirdCheck product and working principles

We are building an open-source, regulation-driven audit platform that guides
auditors from regulatory requirements through testing, evidence assessment,
and final workpaper preparation.

Use this vision to guide design, implementation, and review across sessions.
These are product goals. Check the current code and tests before describing
what the application supports. Keep each change focused on the requested task.

## Working with the project owner

Keep changes local while we develop, test, and review them together. Never
push to GitHub automatically. Wait for the owner's explicit approval to push
the specific changes after review. Completing a task or passing tests does
not authorize a push.

## Design for a first-time auditor

Keep the interface intuitive and minimal. Use plain language, show the next
step, and explain why an input or decision matters. Reveal advanced options
as needed. Make scope, missing evidence, and coverage limitations easy to see.
Use AI only where interpretation or drafting adds value. The auditor owns the
final conclusion.

## 1. Start with the regulation

The auditor selects a regulation, starting with TCPA. Provide a curated,
version-controlled library of proposed audit tests derived from that
regulation. Aim for broad coverage without claiming the library is exhaustive.
Let auditors edit, exclude, and create tests.

Each proposed test should specify its audit objective, regulatory requirements
and citations, applicability, procedures, required data and evidence, available
testing methods, and limits of automation.

## 2. Let auditors choose how to test

- **Control and evidence testing** evaluates policies, procedures, and
  supporting documents.
- **Data analytics** uses Python to apply defined rules to population data.
- **Hybrid testing** offers both approaches. Let auditors select each
  independently and document each method's objective and coverage separately.
- **AI-assisted analytics** uses an LLM to interpret unstructured information
  before Python applies deterministic rules.

Distinguish methods available, selected, and actually performed. For example,
if an auditor assesses controls but skips full-population analytics, the
workpaper must say that population testing was not performed, explain the
coverage limitation, and identify any objectives left unresolved. Evidence
alone may be insufficient to meet an objective.

## 3. Keep analytical testing deterministic

Guide auditors through data requirements, column mapping, completeness checks,
execution, and exception investigation. Plan for CSV and Excel uploads,
Snowflake, and Databricks, with other database connections later.

Python owns deterministic testing. Use an LLM for interpretive steps such as
identifying customer opt-out requests in TCPA-07 or interpreting communication
purposes in TCPA-03. Keep those interpretations distinguishable from rule results.

## 4. Make AI-assisted evidence assessment a core strength

Help auditors assess uploaded policies, procedures, training materials, and
control documentation using either the bundled local open-source LLM or an
organization-approved LLM connected through the organization's infrastructure.

Assess each criterion separately. Use clear outcomes such as **Supported**,
**Potential gap**, **Insufficient evidence**, and **Auditor judgment required**.
For each assessment, include the applicable regulatory citation, supporting
document references where available (document, page, and section), reasoning,
and recommended follow-up. If no supporting passage was located, say so.
Missing evidence alone does not establish that a control failed.

## 5. Prepare traceable workpapers

After testing, use the LLM to draft individual test workpapers and a
consolidated engagement report for auditor review. Cover the executive
summary, scope and methodology, regulatory requirements, tests performed,
evidence reviewed, analytical results, potential findings, coverage
limitations, auditor conclusions, and supporting citations.

Preserve the link from each requirement to the work performed, evidence,
results, and conclusion. Keep proposed findings distinct from conclusions
the auditor has actually reached.
