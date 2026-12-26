import unittest
from pathlib import Path

from tests.ui_support import click, confirm, execute, isolate, start
from thirdcheck.app.procedure_runner import (
    AUDITOR_METHOD_VALUES,
    PROCEDURE_GUIDANCE,
    PROCEDURE_SPECS,
    SINGLE_SAMPLES,
    auditor_method,
    prepare_procedure_rows,
    procedure_result_cards_html,
    run_procedure_batch,
    run_procedure_single,
    sample_csv_downloads,
    subject_of,
)
from thirdcheck.workspace import read_table

try:
    from streamlit.testing.v1 import AppTest
except ImportError:
    AppTest = None

ROOT = Path(__file__).resolve().parents[1]


class ProcedureRunnerHelperTests(unittest.TestCase):
    def test_guidance_covers_every_procedure_spec(self):
        self.assertEqual(set(PROCEDURE_GUIDANCE), set(PROCEDURE_SPECS))
        for test_id, guidance in PROCEDURE_GUIDANCE.items():
            with self.subTest(test_id=test_id):
                self.assertTrue(guidance["objective"])
                self.assertTrue(guidance["deterministic_steps"])
                self.assertTrue(guidance["required_data"])
                self.assertTrue(guidance["reviewer_boundary"])
                self.assertIn(guidance["method"], AUDITOR_METHOD_VALUES)
                self.assertEqual(guidance["method"], auditor_method(test_id))

    def test_auditor_methods_match_manual_and_ai_assisted_set(self):
        expected = {
            "TCPA-01": "Manual",
            "TCPA-03": "AI-assisted analytics",
            "TCPA-07": "AI-assisted analytics",
            "TCPA-24": "Manual",
            "TCPA-28": "Manual",
            "TCPA-29": "Manual",
        }
        for test_id, method in expected.items():
            self.assertEqual(auditor_method(test_id), method)
        for test_id in PROCEDURE_SPECS:
            if test_id not in expected:
                self.assertEqual(auditor_method(test_id), "Analytics")

    def test_prepare_procedure_rows_requires_required_fields_and_uniqueness(self):
        spec = PROCEDURE_SPECS["TCPA-13"]
        rows = [{"col_a": "C1", "col_b": "BANK-A"}]
        with self.assertRaisesRegex(ValueError, "required column"):
            prepare_procedure_rows(rows, {"id": "col_a"}, spec["primary_fields"])
        with self.assertRaisesRegex(ValueError, "at most one"):
            prepare_procedure_rows(
                rows,
                {"id": "col_a", "caller_id": "col_a"},
                spec["primary_fields"],
            )

    def test_single_item_execution_for_all_implemented_procedures(self):
        from datetime import date

        for test_id, samples in SINGLE_SAMPLES.items():
            sample = dict(samples[0])
            if test_id == "TCPA-02":
                sample["window_from"] = date.fromisoformat(sample["window_from"])
                sample["window_through"] = date.fromisoformat(sample["window_through"])
            out = run_procedure_single(test_id, sample)
            self.assertEqual(out["report"]["selected_test_ids"], [test_id])
            self.assertTrue(out["report"]["results"])
            html_out = procedure_result_cards_html(out["report"]["results"][0])
            self.assertIn("Disposition", html_out)

    def test_sample_csv_downloads_roundtrip_through_batch_runner(self):
        for test_id, spec in PROCEDURE_SPECS.items():
            if spec.get("runner") in {"slm", "manual"}:
                continue
            with self.subTest(test_id=test_id):
                downloads = sample_csv_downloads(test_id)
                _, comm_records = read_table(downloads[0][2], downloads[0][1])
                comm_mapping = {
                    key: key
                    for key, _, _ in spec["primary_fields"]
                    if key in comm_records[0]
                }
                comm_rows = prepare_procedure_rows(
                    comm_records, comm_mapping, spec["primary_fields"]
                )
                supp_rows = []
                next_file = 1
                if spec["supporting_table"]:
                    _, supp_records = read_table(downloads[1][2], downloads[1][1])
                    supp_mapping = {
                        key: key
                        for key, _, _ in spec["supporting_fields"]
                        if key in supp_records[0]
                    }
                    supp_rows = prepare_procedure_rows(
                        supp_records, supp_mapping, spec["supporting_fields"]
                    )
                    next_file = 2
                extra_tables = {}
                for file_spec, item in zip(
                    spec.get("extra_files") or [], downloads[next_file:]
                ):
                    _, records = read_table(item[2], item[1])
                    mapping = {
                        key: key
                        for key, _, _ in file_spec["fields"]
                        if records and key in records[0]
                    }
                    extra_tables[file_spec["table"]] = prepare_procedure_rows(
                        records, mapping, file_spec["fields"]
                    )
                out = run_procedure_batch(
                    test_id,
                    comm_rows,
                    supporting_rows=supp_rows,
                    supporting_complete=True,
                    extra_tables=extra_tables,
                )
                self.assertEqual(out["report"]["selected_test_ids"], [test_id])
                self.assertTrue(out["report"]["results"])
                for result in out["report"]["results"]:
                    self.assertTrue(subject_of(result))


@unittest.skipIf(AppTest is None, "Install the app extra to run interface tests")
class ProcedureRunnerPageTests(unittest.TestCase):
    def setUp(self):
        isolate(self)

    def test_one_record_population_reconciles(self):
        app = start("TCPA-02")
        execute(app, "TCPA-02")
        files = [
            ("calls.csv", b"id,source_system,caller_id,recipient_id,channel,purpose,attempt_result,occurred_at,evidence_ref\n"
                          b"C1,dialer,B1,R1,voice,marketing,connected,2026-10-01T15:00:00Z,call://1\n"),
            ("totals.csv", b"id,source_system,caller_id,day,channel,expected_count,evidence_ref\n"
                           b"T1,dialer,B1,2026-10-01,voice,1,control://1\n"),
        ]
        for widget, (name, data) in zip(app.file_uploader, files):
            widget.set_value((name, data, "text/csv"))
        app.run()
        confirm(app, "TCPA-02")
        click(app, "proc_run_btn_TCPA-02")
        results = app.session_state["runs"]["TCPA-02"]["report"]["results"]
        self.assertEqual([r["status"] for r in results], ["NO_EXCEPTION"])
        self.assertTrue(any("Ready for testing" in x.value for x in app.success))

    def test_plan_shortcut_opens_procedure_in_fieldwork(self):
        app = start("TCPA-13", "TCPA-02")
        execute(app, "TCPA-02")
        self.assertEqual(app.session_state["nav"], "Fieldwork")
        self.assertEqual(app.session_state["active_test"], "TCPA-02")
        self.assertEqual([w.key for w in app.file_uploader], ["proc_comm_csv_TCPA-02","proc_supp_csv_TCPA-02"])

    def test_population_batch_results_render_without_contact_id(self):
        downloads = sample_csv_downloads("TCPA-07")
        spec = PROCEDURE_SPECS["TCPA-07"]
        _, messages = read_table(downloads[0][2], downloads[0][1])
        _, cases = read_table(downloads[1][2], downloads[1][1])
        out = run_procedure_batch(
            "TCPA-07",
            prepare_procedure_rows(
                messages,
                {key: key for key, _, _ in spec["primary_fields"]},
                spec["primary_fields"],
            ),
            supporting_rows=prepare_procedure_rows(
                cases,
                {key: key for key, _, _ in spec["supporting_fields"]},
                spec["supporting_fields"],
            ),
        )
        app = start("TCPA-07")
        app.session_state["runs"] = {"TCPA-07": {"source": downloads[0][1], "sample": True, **out}}
        click(app, "open_TCPA-07")
        click(app, "step_Review")
        for status in ("POTENTIAL_EXCEPTION", "NO_EXCEPTION"):
            click(app, "filter_TCPA-07_" + status)
            expected = [r for r in out["report"]["results"] if r["status"] == status]
            self.assertTrue(expected)
            self.assertTrue(all(not r.get("contact_id") for r in expected))
            table = next(f.value for f in app.dataframe if "Item" in f.value.columns)
            self.assertEqual(table["Item"].tolist(), [r["subject_id"] for r in expected])


if __name__ == "__main__":
    unittest.main()
