"""An auditor's work must be kept, described honestly and shown safely."""
import contextlib
import io
import json
import unittest
import zipfile
from copy import deepcopy
from datetime import date
from unittest.mock import patch

from tests.ui_support import attach, click, confirm, execute, isolate, start
from thirdcheck import load_catalog, run_audit
from thirdcheck.app import engagement_ui
from thirdcheck.app.plain_text import html_text, plain
from thirdcheck.app.procedure_runner import run_procedure_batch, sample_csv_downloads
from thirdcheck.app.workflow_state import engagement_zip
from thirdcheck.workspace import csv_bytes, read_table

TESTS = {test["id"]: test for test in load_catalog()["tests"]}
KEY = "TCPA-13"
IMAGE = "Stop ![x](http://evil.example/a.png)\n\n![y](http://evil.example/b.png) <img src=x> $a$ :red[b]"


def press(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception, [e.message for e in app.exception]


def call(at, **extra):
    return {"id": "C1", "caller_id": "B", "recipient_id": "R", "channel": "voice", "purpose": "marketing",
            "occurred_at": at, "recipient_timezone": "America/New_York", "timezone_evidence_ref": "tz://1",
            "evidence_ref": "call://1", f"{KEY}_decision": "yes", f"{KEY}_evidence_ref": "scope://1", **extra}


def october(rows, key=KEY, **options):
    return run_procedure_batch(key, rows, window_from=date(2026, 10, 1), window_through=date(2026, 10, 31), **options)


class KeepAuditorWorkTests(unittest.TestCase):
    def setUp(self):
        isolate(self)

    def concluded(self):
        app = start(KEY)
        execute(app, KEY)
        attach(app, KEY, renamed=True, limit=1150)
        confirm(app, KEY)
        click(app, f"proc_run_btn_{KEY}")
        self.conclude(app, "I checked every flagged call.")
        return app

    def conclude(self, app, note):
        next(t for t in app.text_input if t.label == "Reviewer").set_value("Auditor A")
        next(t for t in app.text_area if t.label.startswith("Work performed")).set_value(note)
        press(app, "Save procedure review")

    def decide(self, app):
        next(s for s in app.selectbox if s.label == "Your decision").set_value("Confirmed exception")
        next(t for t in app.text_input if t.label == "Reviewer name").set_value("Auditor A")
        next(t for t in app.text_area if t.label.startswith("Reason")).set_value("Confirmed in the dialer log.")
        press(app, "Save result review")

    def test_record_decision_keeps_the_conclusion_and_asks_for_another_look(self):
        app = self.concluded()
        self.decide(app)
        kept = app.session_state["conclusions"][KEY]
        self.assertEqual(kept["note"], "I checked every flagged call.")
        self.assertIn("changed", kept["recheck"])
        self.assertTrue(any("Check your conclusion" in w.value for w in app.warning))
        self.conclude(app, "One call confirmed as an exception.")
        self.assertNotIn("recheck", app.session_state["conclusions"][KEY])
        self.assertEqual(app.session_state["archived_work"][-1]["conclusion"]["note"], "I checked every flagged call.")

    def test_unchanged_rerun_keeps_work_and_changed_data_moves_it_to_history(self):
        app = self.concluded()
        self.decide(app)
        click(app, "step_Execute Test")
        confirm(app, KEY)
        click(app, f"proc_run_btn_{KEY}")
        self.assertEqual(app.session_state["conclusions"][KEY]["note"], "I checked every flagged call.")
        self.assertEqual(len(app.session_state["result_reviews"][KEY]), 1)
        click(app, "step_Execute Test")
        attach(app, KEY, renamed=True, limit=5)
        self.assertNotIn(KEY, app.session_state["conclusions"])
        self.assertEqual(app.session_state["archived_work"][-1]["conclusion"]["note"], "I checked every flagged call.")

    def test_a_click_during_a_save_does_not_block_later_saves(self):
        class Interrupted(BaseException):
            pass

        class State(dict):
            """Session state that a new click can interrupt, as Streamlit's can."""
            armed = False
            __getattr__ = dict.__getitem__

            def __setattr__(self, key, value):
                self[key] = value

            def __setitem__(self, key, value):
                if State.armed and not key.startswith("_last"):
                    raise Interrupted
                dict.__setitem__(self, key, value)

        class Store:
            revision = 0

            def save(self, state, context, engagement_id, expected):
                if expected != self.revision:
                    raise ValueError("saved in another session")
                self.revision += 1
                State.armed = self.revision == 1
                return {"id": engagement_id or "new-id", "revision": self.revision, "updated_at": "2026-10-01T00:00:00+00:00"}

        state = State(engagement_started=True, _engagement_store=Store(), _source_context={}, nav="A")
        with patch.object(engagement_ui.st, "session_state", state):
            with self.assertRaises(Interrupted):
                engagement_ui.persist_engagement()
            State.armed = False
            state["nav"] = "B"
            self.assertTrue(engagement_ui.persist_engagement())
        self.assertEqual((state["engagement_id"], state["save_revision"]), ("new-id", 2))
        self.assertNotIn("save_error", state)


class AuditPeriodTests(unittest.TestCase):
    def status(self, at, **extra):
        return october([call(at, **extra)])["report"]["results"][0]

    def test_the_last_evening_is_inside_the_period(self):
        for at in ("2026-10-31T21:30:00-04:00", "2026-11-01T01:30:00Z"):
            with self.subTest(at):
                self.assertEqual(self.status(at)["status"], "POTENTIAL_EXCEPTION")

    def test_the_evening_before_the_period_is_outside(self):
        result = self.status("2026-09-30T21:30:00-04:00")
        self.assertEqual((result["status"], result["event_date"]), ("NOT_APPLICABLE", "2026-09-30"))

    def test_without_a_timezone_the_offset_in_the_record_is_used(self):
        self.assertNotEqual(self.status("2026-10-31T21:30:00-04:00", recipient_timezone="")["status"], "NOT_APPLICABLE")
        self.assertEqual(self.status("2026-11-01T01:30:00Z", recipient_timezone="")["status"], "NOT_APPLICABLE")


class PlainTextTests(unittest.TestCase):
    def test_markdown_and_html_are_escaped(self):
        self.assertIn(r"\!\[x\]\(http\://evil.example", plain(IMAGE))
        self.assertNotIn("\n", plain(IMAGE))
        self.assertNotIn("\n", html_text(IMAGE))
        self.assertNotIn("<img", html_text(IMAGE))
        self.assertEqual(plain("tcpa-02-calls.csv"), "tcpa-02-calls.csv")

    def test_a_customer_message_is_never_shown_as_markdown(self):
        isolate(self)
        app = start("TCPA-07")
        execute(app, "TCPA-07")
        use_file_labels(app, message=IMAGE)
        for kind in ("markdown", "caption", "success", "info", "warning", "error"):
            for element in getattr(app, kind):
                self.assertNotIn("![", element.value, kind)
        self.assertTrue(any("![x]" in element.value for element in app.text))


def use_file_labels(app, message=None):
    """TCPA-07 with labels that a person already reviewed, and no AI model."""
    app.radio(key="label_source_TCPA-07").set_value("My file already has labels that a person reviewed").run()
    primary, supporting = sample_csv_downloads("TCPA-07")
    headers, rows = read_table(primary[2], primary[1])
    rows = rows[:3]
    for row in rows:
        row.update(revocation_label="REVOCATION", revocation_review_status="approved", revocation_evidence_ref="WP-7")
        if message:
            row["message_text"] = message
    app.file_uploader[0].set_value(("messages.csv", csv_bytes(rows, list(rows[0])), "text/csv"))
    app.file_uploader[1].set_value(("cases.csv", supporting[2], "text/csv"))
    app.run()
    confirm(app, "TCPA-07")
    click(app, "proc_run_btn_TCPA-07")


class FinishWithoutAiTests(unittest.TestCase):
    def setUp(self):
        isolate(self)

    def test_reviewed_labels_in_the_file_can_be_tested_and_concluded(self):
        app = start("TCPA-07")
        execute(app, "TCPA-07")
        self.assertEqual(app.radio(key="label_source_TCPA-07").value, "My file already has labels that a person reviewed")
        use_file_labels(app)
        self.assertEqual(len(app.session_state["runs"]["TCPA-07"]["bundle"]["inbound_messages"]), 3)
        self.assertTrue(any(b.label == "Save procedure review" for b in app.button))

    def test_an_auditor_without_data_can_record_a_manual_review(self):
        app = start("TCPA-03")
        execute(app, "TCPA-03")
        app.radio(key="method_TCPA-03").set_value("Control testing").run()
        app.text_area[0].set_value("Reviewed the campaign approval policy, section 2.")
        app.text_input[0].set_value("The bank could not supply message records.")
        press(app, "Save evidence references")
        press(app, "Record your review →")
        self.assertTrue(any(b.label == "Save procedure review" for b in app.button))
        self.assertTrue(any("Analytics not performed" in w.value for w in app.warning))


class HonestWorkpaperTests(unittest.TestCase):
    def files(self, run, conclusions=None, reviews=None, key=KEY, archived=None):
        raw = engagement_zip({"name": "Q4 <b>review</b>"}, [KEY, "TCPA-11"], TESTS, {key: run}, conclusions or {},
                             reviews or {}, {}, archived=archived)
        with zipfile.ZipFile(io.BytesIO(raw)) as outer, zipfile.ZipFile(
                io.BytesIO(outer.read(f"tests/{key}-workpapers.zip"))) as inner:
            return outer.read("engagement-report.html").decode(), inner.read("audit.md").decode(), inner.namelist()

    def test_completeness_is_only_claimed_when_the_auditor_confirmed_it(self):
        output = run_procedure_batch("TCPA-04", [], supporting_rows=[], supporting_complete=False, supporting_ref="")
        self.assertIs(output["bundle"]["completeness"]["consents"]["complete"], False)
        self.assertNotIn("batch-count", json.dumps(output["bundle"]))
        run = {**october([call("2026-10-15T18:00:00Z")]), "completeness": {"confirmed": False, "reference": ""}}
        self.assertEqual(run["report"]["population"]["count_reconciliation"], "UNRECONCILED")
        report, workpaper, _ = self.files(run)
        self.assertIn("NOT CONFIRMED", workpaper)
        self.assertIn("NOT CONFIRMED", report)
        run["completeness"] = {"confirmed": True, "reference": "WP-9"}
        self.assertIn("Reference: WP-9", self.files(run)[1])

    def test_unconfirmed_files_can_run_and_say_so(self):
        isolate(self)
        app = start(KEY)
        execute(app, KEY)
        attach(app, KEY, renamed=True, limit=3)
        self.assertTrue(app.button(key=f"proc_run_btn_{KEY}").disabled)
        app.radio(key=f"completeness_{KEY}").set_value("Not yet").run()
        click(app, f"proc_run_btn_{KEY}")
        self.assertEqual(app.session_state["runs"][KEY]["completeness"], {"confirmed": False, "reference": ""})

    def test_readable_files_carry_the_conclusion_and_only_this_test(self):
        run = {**october([call("2026-10-15T01:30:00Z")]), "source": "calls.csv"}
        conclusion = {"disposition": "Potential finding", "reviewer": "Auditor A", "note": "Late call <confirmed>.",
                      "at": "2026-11-02T00:00:00+00:00"}
        decision = {"test_id": KEY, "contact_id": "C1", "disposition": "Confirmed exception", "reviewer": "Auditor A",
                    "note": "See dialer log.", "saved_at": "x"}
        old = {"test_id": KEY, "reason": "Conclusion revised", "conclusion": {**conclusion, "note": "First draft."}}
        report, workpaper, names = self.files(run, {KEY: conclusion}, {KEY: {"communication:C1": decision}}, archived=[old])
        self.assertIn("Late call <confirmed>.", workpaper)
        self.assertNotIn("NOT_EXECUTED", workpaper)
        self.assertNotIn("TCPA-11", workpaper)
        self.assertIn("conclusion.json", names)
        self.assertIn("Late call &lt;confirmed&gt;.", report)
        self.assertIn("Q4 &lt;b&gt;review", report)
        self.assertIn("the auditor confirmed 1", report)
        self.assertIn("First draft.", report)
        self.assertIn("Not performed", report)

    def test_practice_runs_are_marked_and_left_out_of_totals(self):
        run = {**october([call("2026-10-15T01:30:00Z")]), "sample": True}
        report, workpaper, names = self.files(run)
        self.assertIn("FICTIONAL PRACTICE DATA", workpaper)
        self.assertIn("flagged 0 potential exceptions", report)
        self.assertIn("results-PRACTICE.csv", names)
        self.assertNotIn("results.csv", names)

    def test_ai_suggestions_and_decisions_are_in_the_workpaper(self):
        from thirdcheck.app.model_review_view import ai_review_record
        suggestion = {"row_number": 1, "input_ref": "m1", "text": "Stop", "label": "REVOCATION_SIGNAL", "valid": True,
                      "evidence_span": "Stop", "review_required": False, "model_repo": "org/model", "model_revision": "abc"}
        record = ai_review_record([suggestion], [{"decision": "Accepted suggestion"}])
        report, workpaper, names = self.files({**october([call("2026-10-15T18:00:00Z")]), "ai_review": record})
        for text in (report, workpaper):
            self.assertIn("accepted suggestion: 1", text)
            self.assertIn("can miss opt-out requests", text)
        self.assertIn("ai-suggestions.csv", names)


class ClearFailureTests(unittest.TestCase):
    def test_damaged_excel_file_is_explained(self):
        with self.assertRaisesRegex(ValueError, "could not be read as an Excel workbook"):
            read_table(b"not a workbook", "calls.xlsx")

    def test_blocked_model_download_is_explained(self):
        from thirdcheck import setup_guide
        from thirdcheck.ai import install
        output = io.StringIO()
        with (patch.object(install, "setup", side_effect=RuntimeError("Blocked by proxy.")),
              patch.object(install, "memory_problem", return_value=""),
              contextlib.redirect_stdout(output), contextlib.redirect_stderr(output)):
            self.assertEqual(setup_guide.run("none", True), 1)
        self.assertIn("The rest of ThirdCheck works", output.getvalue())

    def test_engine_results_are_unchanged_inside_the_period(self):
        bundle = october([call("2026-10-15T18:00:00Z")])["bundle"]
        without = deepcopy(bundle)
        without["reconciliation"] = {}
        self.assertEqual([r["status"] for r in run_audit(bundle, test_ids=[KEY])["results"]],
                         [r["status"] for r in run_audit(without, test_ids=[KEY])["results"]])


if __name__ == "__main__":
    unittest.main()
