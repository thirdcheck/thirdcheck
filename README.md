# Workpaper

Audit testing assistant that dispositions a list of potential exceptions. Deterministic rules decide mechanical cases, pinned ML models route cases the rules cannot decide alone, and an audit LLM handles the nuanced remainder. A reviewer approves every final disposition. See [plan.md](plan.md) for the full design and implementation plan.

**Current state: Phase 1 (Streamlit UI layer).** The full auditor workflow works end to end on synthetic data with durable run state. Dispositions on the Results and Disposition review screens are placeholder fixtures, clearly labeled in the UI; the rule engine replaces them in Phase 2.

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run streamlit run app/Home.py
```

Create a run, save the scope, and use **Load synthetic demo files** on the Exceptions and evidence screen. The same demo files are in `app/fixtures/` for manual upload.

Run state (SQLite metadata and uploaded files) is written to `.workpaper/` in the working directory, or to `WORKPAPER_DATA_DIR` if set. Do not upload real customer data in Phase 1: there is no authentication, and files are stored unencrypted on local disk.

## Workflow

1. **Scope:** test pack, auditee, product, jurisdictions, examination period.
2. **Exceptions and evidence:** upload the primary exception list and supporting evidence (CSV or XLSX), pick sheets, and map columns to pack fields. Previews mask identifiers.
3. **Data review:** row counts, duplicate IDs, nulls, date parse failures, join coverage, and required-field checks. Warnings are recorded as run limitations.
4. **Test instructions:** the auditor's procedure, versioned on every save.
5. **Plan review:** a `TestSpec` drafted from the pack, mapping, and instructions. The auditor edits and approves it; any later change to scope, files, mappings, or instructions makes the approval stale.
6. **Results:** tier funnel, status counts, fact patterns, and case detail.
7. **Disposition review:** accept, change (reason required), or request evidence, individually or for a whole fact pattern. Confirming a finding requires listing the evidence reviewed.
8. **Workpaper:** population reconciliation, versions, limitations, and CSV/JSON exports with a run manifest.

## Layout

```text
app/            Streamlit UI (Home.py router, pages/, ui/components.py, fixtures/)
audit_core/     Engine with no Streamlit dependency: schemas, store, ingestion, planner, exports
packs/          Test packs (fields, file roles, rules, routing, instruction template)
tests/          Unit tests and Streamlit AppTest workflow tests
```

## Develop

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
uv run python -m audit_core.demo app/fixtures   # regenerate demo files
```

## License

Apache-2.0
