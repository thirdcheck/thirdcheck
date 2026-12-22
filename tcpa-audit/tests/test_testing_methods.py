import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from streamlit.testing.v1 import AppTest
from regaudit import load_catalog
from testing_methods import available, CONTROL, DATA, BOTH
from workflow_state import engagement_zip

ROOT = Path(__file__).resolve().parents[1]
KEY = "TCPA-13"


class TestingMethods(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, REGAUDIT_DATA_DIR=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    def start(self, view="plan"):
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=20)
        app.session_state["engagement_saved"] = True
        app.session_state["planning_view"] = view
        app.session_state["selected_tests"] = [KEY]
        return app.run()

    def click(self, app, label):
        next(b for b in app.button if b.label == label).click().run()
        self.assertFalse([e.message for e in app.exception])

    def test_catalog(self):
        ids = [t["id"] for t in load_catalog()["tests"]]
        self.assertEqual(len(ids), 29)
        self.assertEqual({k for k in ids if not available(k)}, {"TCPA-01","TCPA-24","TCPA-28","TCPA-29"})
        app = self.start("tests")
        app.button(key="bulk_True").click().run()
        self.assertFalse(app.exception)
        for key in filter(available, ids):
            self.assertEqual(app.selectbox(key=f"method_planning_{key}").options, [CONTROL, DATA, BOTH])

    def test_control_and_resume(self):
        app = self.start("tests")
        app.selectbox(key="method_planning_TCPA-13").select(CONTROL).run()
        app.radio(key="nav").set_value("Fieldwork").run()
        self.assertEqual(app.selectbox(key="method_fieldwork_TCPA-13").value, CONTROL)
        self.click(app, "Continue to Execute Test →")
        self.assertFalse(app.get("file_uploader"))
        app.text_area[0].set_value("Policy 3 p. 4")
        self.click(app, "Save evidence references")
        self.assertTrue(app.error)
        app.text_input[0].set_value("No source extract")
        self.click(app, "Save evidence references")
        self.click(app, "Record your review →")
        app.text_input[0].set_value("Auditor")
        app.text_area[0].set_value("Checked the policy only")
        self.click(app, "Save procedure review")
        self.click(app, "Open reporting →")
        self.assertTrue(any("Analytics not performed" in w.value for w in app.warning))
        fresh = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=15).run()
        self.click(fresh, "Continue")
        detail = fresh.session_state["conclusions"][KEY]["coverage"]
        self.assertEqual(detail["skip_reason"], "No source extract")
        self.assertEqual(fresh.session_state["testing_methods"][KEY], CONTROL)
        raw = engagement_zip({}, [KEY], {t["id"]:t for t in load_catalog()["tests"]}, {}, {}, {}, {}, coverage={KEY:detail})
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            row = json.loads(archive.read("audit-plan.json"))[0]
            self.assertEqual(row["method"], CONTROL)
            self.assertEqual(row["analytics"], "Analytics not performed")

    def test_both(self):
        app = self.start()
        app.button(key="open_TCPA-13").click().run()
        picker = "method_fieldwork_TCPA-13"
        app.selectbox(key=picker).select(BOTH).run()
        self.click(app, "Continue to Execute Test →")
        app.text_area[0].set_value("Reviewed SOP section 3.")
        self.click(app, "Save evidence references")
        app.button(key="step_Review").click().run()
        self.assertFalse(any(b.label == "Save procedure review" for b in app.button))
        path = ROOT / "examples/tcpa-13-communications.csv"
        app.session_state["procedure_uploads"][KEY] = {"primary":{"name":path.name,"bytes":path.read_bytes()}}
        self.click(app, "Open Execute Test →")
        app.button(key="proc_run_btn_TCPA-13").click().run()
        self.assertFalse([e.message for e in app.exception])
        self.assertEqual(app.session_state["stage"], "Review")
        self.assertEqual(len(app.session_state["runs"][KEY]["report"]["results"]), len(path.read_text().splitlines()) - 1)
        self.assertTrue(any(b.label == "Save procedure review" for b in app.button))
        app.button(key="step_Understand").click().run()
        app.selectbox(key=picker).select(CONTROL).run()
        self.assertIn(KEY, app.session_state["runs"])
        self.click(app, "Apply method change")
        self.assertNotIn(KEY, app.session_state["runs"])
        self.assertIn(KEY, app.session_state["manual_evidence"])
        self.assertTrue(app.session_state["archived_work"][-1]["run"])
        app.button(key="step_Review").click().run()
        self.assertFalse(any(b.label == "Save procedure review" for b in app.button))
        self.assertTrue(any("explain why" in i.value for i in app.info))
