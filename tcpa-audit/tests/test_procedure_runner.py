import unittest
from pathlib import Path

from procedure_runner import (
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
from regaudit.workspace import read_table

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
    def test_run_analytics_single_item_procedure_execution(self):
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=20).run()
        app.radio(key="page").set_value("Run analytics").run()
        self.assertFalse(app.exception)

        app.selectbox(key="proc_runner_select").set_value("TCPA-02").run()
        self.assertFalse(app.exception)

        next(b for b in app.button if b.label == "Run TCPA-02 check").click().run()
        self.assertFalse(app.exception)
        self.assertIn("TCPA-02", app.session_state["proc_single_results"])
        res = app.session_state["proc_single_results"]["TCPA-02"]["report"]["results"]
        self.assertEqual(res[0]["status"], "NO_EXCEPTION")

    def test_checklist_shortcut_opens_procedure_in_run_analytics(self):
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=20).run()
        app.radio(key="page").set_value("Audit checklist").run()
        next(
            s for s in app.selectbox if s.label == "Open a procedure"
        ).set_value("TCPA-02").run()
        next(
            b for b in app.button if b.label == "Run TCPA-02 in Run analytics"
        ).click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.session_state["page"], "Run analytics")
        self.assertEqual(app.session_state["proc_test_id"], "TCPA-02")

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
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=20).run()
        app.session_state["proc_test_id"] = "TCPA-07"
        app.session_state["proc_batch_results"] = {
            "TCPA-07": {"filename": "tcpa-07-inbound-messages.csv", **out}
        }
        app.radio(key="page").set_value("Run analytics").run()
        self.assertFalse(app.exception)
        subjects = " ".join(str(frame.value) for frame in app.dataframe)
        self.assertIn("STOP-OK", subjects)
        self.assertIn("STOP-MISS", subjects)


if __name__ == "__main__":
    unittest.main()
