"""Shared Streamlit actions using isolated engagement storage and real upload widgets."""
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from thirdcheck.app.procedure_runner import sample_csv_downloads

ROOT = Path(__file__).resolve().parents[1]


def isolate(case):
    tmp = tempfile.TemporaryDirectory()
    case.addCleanup(tmp.cleanup)
    env = patch.dict(os.environ, THIRDCHECK_DATA_DIR=tmp.name)
    env.start()
    case.addCleanup(env.stop)


def start(*ids, view="plan"):
    from streamlit.testing.v1 import AppTest
    app = AppTest.from_file(str(ROOT / "thirdcheck/app/streamlit_app.py"), default_timeout=30)
    app.session_state["engagement_saved"] = True
    app.session_state["selected_tests"] = list(ids)
    app.session_state["planning_view"] = view
    return app.run()


def click(app, key):
    button = app.button(key=key)
    assert not button.disabled, button.label
    button.click().run()
    assert not app.exception, [e.message for e in app.exception]


def execute(app, key):
    click(app, "open_" + key)
    click(app, "step_Execute Test")


def confirm(app, key, reference="WP-1"):
    """Say that the files are complete, as an auditor must for real evidence."""
    app.radio(key="completeness_" + key).set_value("Yes, I checked").run()
    app.text_input(key="coverage_ref_" + key).set_value(reference).run()
    assert not app.exception, [e.message for e in app.exception]


def attach(app, key, *, renamed=False, limit=None):
    files = sample_csv_downloads(key)
    assert len(app.file_uploader) == len(files)
    for widget, (_, name, data) in zip(app.file_uploader, files):
        if limit:
            data = b"\n".join(data.splitlines()[:limit+1]) + b"\n"
        widget.set_value(("extract-" + name if renamed else name, data, "text/csv"))
    app.run()
    assert not app.exception, [e.message for e in app.exception]
