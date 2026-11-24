# Workpaper

Audit testing assistant for TCPA. A reviewer approves every final disposition. See [plan.md](plan.md) for the design and the Track A / Track B split.

The repository holds three separate projects. They do not import one another.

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
