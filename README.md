# Workpaper

Workpaper is an open-source Python project that guides auditors from a regulatory requirement to a documented conclusion. It starts with the **Telephone Consumer Protection Act (TCPA)**. The auditor decides what applies, which evidence is sufficient and what to report.

[Open the TCPA workspace instructions](#run-the-tcpa-procedure-workspace) · [Browse the test catalog](tcpa-audit/docs/tcpa-test-catalog.md) · [Read the engineering plan](plan.md)

## Product vision

For every test, an auditor should be able to answer **What did we check? What evidence supports the result? What did we leave untested?** The diagram shows the target workflow, including planned capabilities.

```mermaid
flowchart TD
    A["Select regulation, version and audit period"] --> B["Define scope and compare prior audit coverage"]
    B --> C["Select, edit or add tests and approve the plan"]
    C --> D{"Choose methods for each test"}
    D -->|Control review| E["Collect policies and operating evidence"]
    D -->|Data analytics| F["Upload files or connect to a data source"]
    D -->|Both| H["Perform both reviews"]
    H --> E
    H --> F
    E --> I["Assess each criterion and cite supporting passages"]
    R["Shared retrieval of applicable rules and engagement evidence"] -.-> I
    F --> J["Map fields and reconcile population coverage"]
    J --> K["Run rules using reviewed AI labels where needed"]
    I --> L["Combine results and record skipped work"]
    K --> L
    L --> M{"Auditor reviews results and evidence gaps"}
    M -->|More evidence needed| N["Request evidence and repeat affected steps"]
    N --> D
    M -->|Decision recorded| O["Draft and approve each test workpaper"]
    O --> P["Consolidate approved results and limitations"]
    P --> Q["Auditor reviews and signs off the engagement report"]
    classDef planning fill:#e8efff,stroke:#4567a1,color:#10294a
    classDef review fill:#fff1d6,stroke:#b7791f,color:#643609
    classDef reporting fill:#dcf6ed,stroke:#24836b,color:#104b3d
    class A,B,C,D planning
    class L,M,N review
    class O,P,Q reporting
```

### What works today

The [TCPA workspace](tcpa-audit/) has **29 proposed procedures**. Of these, **25 can run checks on uploaded tables**. Many still require judgment. TCPA-01, TCPA-24, TCPA-28 and TCPA-29 are reviewer-led. Running a check does not establish that the entire audit objective was met.

| Area | Available in this branch | Planned additions |
| --- | --- | --- |
| Planning | Engagement setup, scope questions, editable test selection, custom tests and saved local engagements | Import prior audits, compare coverage and manage regulation updates across packs |
| Fieldwork | CSV and Excel uploads, field mapping, readiness checks, rule execution and result review | Snowflake and Databricks connections, independent method selection and explicit reporting of skipped analytics |
| AI assistance | Optional local classification for TCPA-03 and TCPA-07 with auditor review | Shared retrieval, cited document assessments and organization-hosted model support |
| Reporting | Reviewer decisions, workpaper preview and downloadable outputs | AI-drafted test narratives, consolidated engagement workpaper and formal sign-off |

### 1. Audit planning

Start a new engagement or resume one. Select the regulation and the version covering the audit period, then identify the business activities, products and channels in scope. A reviewed catalog proposes tests with objectives, applicability, steps, source references, required data and evidence requests. Auditors can edit criteria, add procedures or explain exclusions. The approved criteria govern subsequent testing.

When a prior audit is available, compare its procedures with the current plan. Highlight new requirements, changed criteria and previously tested areas that are now omitted. Ask the auditor to resolve differences before confirming scope.

### 2. Choose how to test each objective

| Method | Auditor's question | Example |
| --- | --- | --- |
| Control and evidence review | Is the control documented, and what shows it operated? | **TCPA-24** — Compare procedures with training records and evidence of staff readiness. |
| Data analytics | Which supplied records meet or fail a defined rule? | **TCPA-13** — Compare contact time in the recipient's time zone with the applicable window. |
| Both | Do the records corroborate the documented process? | **TCPA-07** — Review how revocation requests are recognized and check how incoming messages were classified. |

If an auditor reviews a procedure but skips available analytics, the workpaper should say **Analytics not performed**, record the reason and explain the limit on coverage. A policy can describe a control without proving that staff followed it.

### 3. Execute tests and trace the evidence

**Structured data.** Show required files, fields and examples before upload or connection. Map columns, check missing values and duplicates, and reconcile totals against the source population. Explain the rule, exclusions and exception criteria before showing results. Each flag should lead back to the input records and rule version. Processing every supplied row alone cannot establish population completeness.

**AI-assisted analytics.** A local model can suggest communication purpose for TCPA-03 or flag possible revocation language for TCPA-07. The auditor reviews ambiguous labels and can correct them. Deterministic rules use the reviewed values. A label alone does not establish a finding.

**Document review.** Use a local model or an organization-approved model to assess each approved criterion. Show **Supported**, **Potential gap** or **Insufficient evidence** with an explanation, the applicable regulatory provision and relevant document page or section. If evidence is missing, identify what was reviewed and what to request. Never invent a supporting citation.

#### Why share retrieval across tests?

Retrieval-augmented generation (RAG) gives the model relevant passages to read before it answers. Keep versioned regulatory material separate from each engagement's private evidence. Reuse the same retrieval process across tests, filtering by regulation version, scope and approved criteria. Prefer direct links for known clauses. Search longer documents for supporting or conflicting passages and let the auditor open the sources.

For example, TCPA-24 could retrieve the staff training requirement from a bank procedure and compare it with a training roster. If the roster is missing, the model can cite the procedure and explain why completion remains unverified. A straightforward TCPA-13 timestamp comparison needs neither retrieval nor a model. Start with direct references and a base model, then measure retrieval and citation accuracy before considering fine-tuning.

### 4. Review and resolve results

Separate records with no exception detected from potential exceptions, missing or invalid evidence, items requiring judgment and out-of-scope records. Auditors can inspect the evidence, request more information, rerun affected checks and document why they accepted or changed a result. Preserve the original output alongside the review decision.

### 5. Draft and approve workpapers

Draft each test workpaper from its approved objective, methods performed, evidence references, population or sample size, exceptions, limitations and auditor conclusion. Use the local model to consolidate approved workpapers into an engagement report. Carry forward skipped tests and unresolved gaps, link findings back to their evidence and require auditor approval before release.

**Across the workflow**, preserve engagement progress, isolate private evidence, record regulation and model versions, and retain a history of edits and approvals. Use fictional data in the prototype until the required security and access controls are in place.

## Repository guide

The repository contains three projects. The TCPA workspace can optionally use the evidence model.

| Path | What it is |
| --- | --- |
| `app/`, `audit_core/`, `packs/`, `tests/` | Track A application (Arun). Phase 1 Streamlit workflow on synthetic data. Results on the review screens are fixture dispositions. |
| `tcpa-audit/` | TCPA catalog and deterministic procedure engine, plus its own Streamlit workspace. 25 of 29 procedures run on uploaded tables. TCPA-01, TCPA-24, TCPA-28, and TCPA-29 stay with the reviewer. |
| `audit-llm/` | Track B evidence model (Santosh). Classifies revocation intent (TCPA-07) and message purpose (TCPA-03). Training data, benchmarks, and local inference live here. |
| `docs/slm-fine-tuning-plan.md` | Phase plan and acceptance gates for the evidence model. |

`tcpa-audit/regaudit` uses the Python standard library only. It does not import `audit-llm`. The evidence model returns a suggested label through `analyze_evidence(...)`. The `tcpa-audit` workspace can show that suggestion for TCPA-03 and TCPA-07; the auditor accepts or rejects it. Model weights stay on Hugging Face, not in git.

## Run the Track A app

Requires [uv](https://docs.astral.sh/uv/). From the repository root:

```bash
uv sync
uv run streamlit run app/Home.py
```

Open http://127.0.0.1:8501. Create a run, save the scope, and use **Load synthetic demo files** on the Exceptions and evidence screen. The same demo files are in `app/fixtures/`.

Run state (SQLite metadata and uploaded files) is written to `.workpaper/` in the working directory, or to `WORKPAPER_DATA_DIR` if set. Do not upload real customer data: there is no authentication, and files are stored unencrypted on local disk.

1. **Scope:** test pack, auditee, product, jurisdictions, examination period.
2. **Exceptions and evidence:** upload the primary exception list and supporting evidence (CSV or XLSX), pick sheets, and map columns to pack fields. Previews mask identifiers.
3. **Data review:** row counts, duplicate IDs, nulls, date parse failures, join coverage, and required-field checks. Warnings are recorded as run limitations.
4. **Test instructions:** the auditor's procedure, versioned on every save.
5. **Plan review:** a `TestSpec` drafted from the pack, mapping, and instructions. The auditor edits and approves it; any later change to scope, files, mappings, or instructions makes the approval stale.
6. **Results:** tier funnel, status counts, fact patterns, and case detail.
7. **Disposition review:** accept, change (reason required), or request evidence, individually or for a whole fact pattern. Confirming a finding requires listing the evidence reviewed.
8. **Workpaper:** population reconciliation, versions, limitations, and CSV/JSON exports with a run manifest.

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
uv run python -m audit_core.demo app/fixtures   # regenerate demo files
```

## Run the TCPA procedure workspace

From `tcpa-audit/`. Python 3.11+ for the interface. Use port 8502 when the Track A app is already on 8501.

```bash
cd tcpa-audit
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[app]'
.venv/bin/python -m streamlit run streamlit_app.py --server.port 8502
```

Open http://127.0.0.1:8502. Sample tables for each implemented procedure are in `tcpa-audit/examples/`. The engine alone, including on Python 3.9+:

```bash
cd tcpa-audit
python3 -m regaudit catalog --implemented
python3 -m unittest discover -s tests
```

Details, the data contract, and the procedure catalog are in [tcpa-audit/README.md](tcpa-audit/README.md).

## Run the evidence model

From `audit-llm/`. This install is separate from the root app and from `tcpa-audit`.

```bash
cd audit-llm
uv sync
uv run pytest
```

See [audit-llm/README.md](audit-llm/README.md) for the inference, training, and baseline extras.

## License

The root project and `audit-llm/` are Apache-2.0. `tcpa-audit/` is MIT. See the `LICENSE` file in each tree.
