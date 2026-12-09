"""End-to-end tests: drive the real menu with scripted keyboard input."""
import dataclasses
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from basket_system.app import BasketApp  # noqa: E402
from basket_system.config import AppConfig  # noqa: E402
from basket_system.user_interface import UserInterface  # noqa: E402

ROWS = [
    ["1", "01-01-2015", "whole milk"], ["1", "01-01-2015", "yogurt"],
    ["2", "05-01-2015", "whole milk"], ["2", "05-01-2015", "soda"],
    ["3", "07-02-2015", "yogurt"], ["3", "07-02-2015", "soda"], ["3", "07-02-2015", "whole milk"],
]


@pytest.fixture
def app(tmp_path):
    csv = tmp_path / "data.csv"
    pd.DataFrame(ROWS, columns=["Member_number", "Date", "itemDescription"]).to_csv(csv, index=False)
    config = dataclasses.replace(
        AppConfig.from_file(), raw_csv=csv, database=tmp_path / "t.db", cleaned_csv=tmp_path / "clean.csv",
        charts_dir=tmp_path / "charts", exports_dir=tmp_path / "exports", log_file=tmp_path / "log.txt",
    )
    return BasketApp(config)


def run(app, *keys):
    """Run the menu with the given key presses; return everything printed."""
    inputs, output = iter(keys), []
    UserInterface(app, input_fn=lambda _: next(inputs), output_fn=output.append).run()
    return "\n".join(output)


def test_builds_database_on_first_start_and_exits(app):
    out = run(app, "0")
    assert "Baskets (member + date):       3" in out and "Goodbye." in out


def test_invalid_menu_choice_is_handled(app):
    out = run(app, "99", "abc", "0")
    assert out.count("Invalid choice") == 2


def test_invalid_input_is_reasked_and_blank_cancels(app):
    # search by member: bad number, then a valid one; then filter cancelled by blank
    out = run(app, "3", "1", "x", "-4", "1", "n", "0")
    assert "Please enter a whole number" in out and "2 matching basket lines" in out


def test_filter_and_export(app):
    keys = ["4", "", "soda", "", "", "2015", "", "", "", "", "y", "0"]
    out = run(app, *keys)
    assert "in 2 baskets match" in out
    assert len(list(app.config.exports_dir.glob("filtered_baskets_*.csv"))) == 1


def test_crud_updates_analytics(app):
    run(app, "0")
    before = app.analytics.overview()["baskets"]
    run(app, "9", "1", "4", "2015-03-01", "coffee", "", "0")          # add basket
    assert app.analytics.overview()["baskets"] == before + 1           # analytics refreshed
    run(app, "9", "5", "4_20150301", "y", "0")                         # delete it again
    assert app.analytics.overview()["baskets"] == before


def test_unknown_item_gets_suggestions(app):
    out = run(app, "6", "milk", "whole milk", "1", "0")
    assert "Did you mean: whole milk" in out and "Ranked by lift" in out


def test_sql_errors_do_not_crash(app):
    out = run(app, "10", "DROP TABLE items", "10", "SELECT COUNT(*) AS n FROM items", "0")
    assert "Only SELECT queries are allowed" in out and "Goodbye." in out


def test_activity_is_logged_to_this_apps_file(app):
    """Regression test for B9: each app must log to its own configured file."""
    run(app, "99", "5", "0")
    log = app.config.log_file.read_text()
    assert "Menu: Summary statistics" in log and "Session ended" in log


def test_export_report(app):
    run(app, "12", "0")
    assert len(list(app.config.exports_dir.glob("basket_report_*.xlsx"))) == 1


def test_crud_item_must_be_in_that_basket(app):
    # basket 1_20150101 has whole milk + yogurt; 'soda' exists in the shop but not in this basket
    out = run(app, "9", "4", "1_20150101", "soda", "yogurt", "0")
    assert "Unknown item 'soda'" in out and "Removed yogurt from 1_20150101" in out


def test_crud_unknown_basket(app):
    out = run(app, "9", "2", "999_20150101", "0")
    assert "Basket 999_20150101 not found" in out
