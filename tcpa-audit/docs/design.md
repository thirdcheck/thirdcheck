# Project design for bank internal audit

## Product objective

Build an executable audit program: regulation → obligation → risk/control → audit procedure → data/evidence → analytical result → reviewer disposition → remediation. The useful unit is a versioned audit test with a clear boundary between facts, legal interpretation and professional judgment.

An auditor should be able to select a regulation and period, understand the available tests, identify which can cover the population, request the right data, run supported analytics and see the remaining coverage gaps. A rule-based analytics core provides reproducibility. AI can assist research and evidence review without becoming the authority for legal requirements or findings.

## Engagement workflow

1. **Scope.** Identify bank entities, products, jurisdictions, channels, technology and providers. Review regulatory applicability and prepare an obligation matrix. Record in-scope and excluded requirements with a rationale.
2. **Plan.** Select procedures from the catalog, define controls and hypotheses, assign owners, and approve period-specific criteria. Distinguish control design, operating effectiveness and substantive transaction tests.
3. **Acquire.** Request communication attempts, permission histories, opt-outs, registry checks and related artifacts from every relevant system. Preserve source extracts and normalization lineage.
4. **Validate.** Reconcile source/day/entity/channel totals, test joins and cutoff, and verify the accuracy of critical attributes. Missing or unreliable populations limit the audit conclusion.
5. **Execute.** Run deterministic tests across all reliable in-scope records. Track unresolved applicability, evidence failures and deliberate exclusions. Execute manual and functional procedures separately.
6. **Validate findings.** Inspect underlying records, challenge exemptions and false positives, obtain management responses and document reviewer conclusions. Expand testing where a failure suggests an untested scenario.
7. **Report and follow up.** State the supported population, tested assertions, residual gaps, root cause and corrective actions. Retest remediation using preserved cases and refreshed population data.

The alpha implements a Streamlit interface for catalog selection, CSV/Excel column mapping, normalized input checks, five analytical tests, session-based reviewer notes and evidence exports. It does not implement direct source-system integration, persistent engagements, formal workpaper sign-off or remediation scheduling.

## Architecture

```mermaid
flowchart LR
  A[Primary legal sources] --> B[Reviewed regulation pack]
  B --> C[Audit plan and applicability]
  D[Bank and vendor evidence] --> E[Adapters and reconciliation]
  E --> F[Normalized historical evidence]
  C --> G[Deterministic checks]
  F --> G
  G --> H[Results and coverage gaps]
  C --> I[Manual and functional tests]
  H --> J[Auditor review]
  I --> J
  J --> K[Findings and remediation]
```

The initial catalog is package data in `regaudit/packs/tcpa.json`. `catalog.py` loads it, `engine.py` executes a small registered set of checks, and `cli.py` exposes discovery and JSON/Markdown reports. `streamlit_app.py` provides the auditor interface; `workspace.py` handles table normalization and review exports. This separation permits broader catalogs without pretending every listed procedure is executable. Only TCPA is currently loadable; a public pack/plugin API is future work.

## Regulation pack model

Each pack needs a jurisdiction, version, research date, supported event dates, sources and known changes. Each procedure carries an ID, objective, applicability, source provision, required data, steps, automation class, implementation status, population potential and limitations.

Production packs should add signed review provenance, an explicit obligation-to-control graph, parameter schemas, effective-dated rule variants, evidence of publication/commencement and maintained regression scenarios. Do not apply a current rule retrospectively merely because a current website shows it. Preserve the source version used for the audit.

Automation class describes the **whole audit assertion**, not just whether a piece of code exists. Consent is hybrid because temporal joins can cover every record while signature validity and the adequacy of permission remain reviewed assertions. Governance is manual even if roster reconciliation can be automated.

## Full-population analytics and scale

Full-population processing requires more than replacing sampling with a SQL query. Define the population unit, audit-period boundaries, historical context, join keys and exclusion rules. Retain missing-key rates and unmatched populations. For windowed tests, obtain lookback/lookahead records to avoid truncated counts. Prove the population reconciles to independent operational sources before using population-level conclusions.

This prototype indexes supporting evidence by caller/recipient or contact and processes every supplied contact. It keeps inputs and results in memory; it has no production-scale benchmark. A later DuckDB/SQL implementation should use partitioned Parquet, indexed temporal joins and streaming result exports. Compare it against the reference engine on adversarial fixtures before measuring performance.

Report both the distinct contacts flagged and the result count per assertion. Do not add those counts as if they represent unique violations. Missing evidence and unresolved scope are visible coverage limitations, not zeros in a compliance score. This release deliberately omits a composite compliance score.

## Appropriate AI assistance

Possible future uses include proposing clause-to-procedure mappings, extracting evidence from forms, classifying message purpose, locating opt-out language in recordings, clustering complaints and drafting findings from reviewed evidence. None is implemented in this alpha.

For each AI task, retain the model and prompt versions, exact source spans, extracted values, uncertainty and reviewer changes. Evaluate against labeled bank-specific holdouts, including false negatives, and route uncertain or high-impact decisions to review. Measure performance separately for channels, vendors, languages and document types. Validate audio extraction against what was actually delivered.

Do not let an LLM invent the legal requirement, infer a missing consent artifact, approve an exemption, silently change deterministic thresholds or issue the final audit opinion. Use approved primary sources and a maintained review workflow. Sensitive records should remain within approved deployment and access boundaries.

## Prioritized roadmap

| Milestone | Deliverable | Acceptance evidence |
|---|---|---|
| 1 — usable foundation (this repository) | Catalog, five checks, synthetic bank fixture, workpapers, regression tests | Reproducible local run with visible gaps |
| 2 — bank pilot | One product and vendor, approved scope, adapters, partition reconciliation | Traceable source-to-finding cases and independent reviewer validation |
| 3 — broader TCPA execution | Revocation intake/latency, exemption conditions, dialing events | Boundary fixtures and legal/audit review for each new assertion |
| 4 — scale and workflow | SQL backend, manual workpapers, disposition, access controls | Engine equivalence, workload benchmark and review audit trail |
| 5 — maintained ecosystem | Pack contributor process, legal updates, additional regulations | Versioned source provenance and independent release approval |
| 6 — evaluated AI assistance | Evidence extraction and suggested classification | Measured errors on holdouts, traceable evidence and human overrides |

For a first pilot, choose one bank campaign family with accessible dialer, consent and suppression histories. A narrow, reconciled population gives stronger validation than broad ingestion with uncertain scope. Add other regulations only after establishing the pack and evidence contracts.
