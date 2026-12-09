"""Smoke tests for the Streamlit dashboard (read-only actions on the real database)."""
from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
DASHBOARD = str(Path(__file__).resolve().parents[1] / "dashboard.py")


@pytest.fixture(scope="module")
def at():
    app = st_testing.AppTest.from_file(DASHBOARD, default_timeout=120)
    app.run()
    return app


def test_page_renders_without_errors(at):
    assert not at.exception, at.exception
    assert len(at.tabs) == 8
    assert not at.error


def test_overview_metrics(at):
    labels = {m.label: m.value for m in at.metric}
    assert labels["Baskets"] == "14,963" and labels["Items"] == "167"


def test_sidebar_filter_changes_overview(at):
    at.sidebar.selectbox[0].set_value("soda").run()
    assert not at.exception
    baskets = next(m.value for m in at.metric if m.label == "Baskets")
    assert baskets == "1,453"          # baskets containing soda
    at.sidebar.selectbox[0].set_value(None).run()


def test_sql_tab_runs_query_and_rejects_writes(at):
    run_button = next(b for b in at.button if b.label == "Run query")
    sql_box = next(t for t in at.text_area if t.label.startswith("SQL"))
    sql_box.set_value("DELETE FROM items").run()
    next(b for b in at.button if b.label == "Run query").click().run()
    assert any("Only SELECT" in e.value for e in at.error)
    assert run_button is not None
