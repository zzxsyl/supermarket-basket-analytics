import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from basket_system.basket_repository import BasketRepository, RecordNotFoundError  # noqa: E402
from basket_system.data_cleaner import DataCleaner  # noqa: E402
from basket_system.database_manager import DatabaseManager  # noqa: E402

ROWS = [
    ["1", "01-01-2015", "whole milk"],
    ["1", "01-01-2015", "whole milk"],      # duplicate -> quantity 2
    ["1", "01-01-2015", "rolls/buns"],
    ["2", "15-01-2015", "whole milk"],
    ["2", "15-01-2015", "soda"],
    ["1", "03-02-2015", "yogurt"],
    ["1", "03-02-2015", "soda"],
]


@pytest.fixture
def repo(tmp_path):
    raw = pd.DataFrame(ROWS, columns=["Member_number", "Date", "itemDescription"], dtype=str)
    clean = DataCleaner().clean(raw)
    db = DatabaseManager(tmp_path / "test.db")
    db.create_schema(reset=True)
    db.load_cleaned_data(clean)
    return BasketRepository(db)


def test_load_counts(repo):
    assert repo.db.table_counts() == {"members": 2, "items": 4, "transactions": 3, "basket_items": 6}
    s = repo.summary_counts()
    assert s["baskets"] == 3 and s["total_units"] == 7 and s["basket_lines"] == 6


def test_reload_does_not_double_count(repo, tmp_path):
    repo.db.create_schema(reset=True)
    raw = pd.DataFrame(ROWS, columns=["Member_number", "Date", "itemDescription"], dtype=str)
    repo.db.load_cleaned_data(DataCleaner().clean(raw))
    assert repo.summary_counts()["total_units"] == 7


def test_search(repo):
    assert len(repo.find_by_member(1)) == 4
    assert set(repo.find_by_item("Whole Milk")["member_id"]) == {1, 2}
    assert len(repo.find_by_item("milk", partial=True)) == 2
    assert len(repo.find_by_date_range("2015-01-01", "2015-01-31")) == 4
    assert len(repo.find_by_date_range("01-02-2015", "28-02-2015")) == 2   # DD-MM-YYYY accepted


def test_invalid_date_range(repo):
    with pytest.raises(ValueError):
        repo.find_by_date_range("2015-02-01", "2015-01-01")
    with pytest.raises(ValueError):
        repo.find_by_date_range("2015-13-01", "2015-12-31")


def test_add_creates_and_increments(repo):
    bid = repo.add_basket_item(3, "2015-03-01", "Coffee")
    assert bid == "3_20150301"
    repo.add_basket_item(3, "2015-03-01", "coffee", quantity=2)
    assert repo.get_basket(bid)["quantity"].tolist() == [3]


def test_add_rejects_bad_input(repo):
    with pytest.raises(ValueError):
        repo.add_basket_item(0, "2015-03-01", "coffee")
    with pytest.raises(ValueError):
        repo.add_basket_item(3, "2015-03-01", "   ")


def test_update_quantity_and_item(repo):
    repo.update_quantity("1_20150101", "rolls/buns", 5)
    repo.update_item("1_20150101", "rolls/buns", "white bread")
    basket = repo.get_basket("1_20150101").set_index("item")
    assert basket.loc["white bread", "quantity"] == 5
    assert "rolls/buns" not in basket.index


def test_update_item_refuses_merge(repo):
    with pytest.raises(ValueError):
        repo.update_item("1_20150101", "rolls/buns", "whole milk")


def test_update_missing_raises(repo):
    with pytest.raises(RecordNotFoundError):
        repo.update_quantity("1_20150101", "caviar", 1)


def test_delete_last_item_removes_empty_basket(repo):
    repo.delete_basket_item("2_20150115", "soda")
    repo.delete_basket_item("2_20150115", "whole milk")
    assert repo.get_basket("2_20150115").empty
    assert repo.summary_counts()["baskets"] == 2


def test_delete_basket_cascades(repo):
    repo.delete_basket("1_20150203")
    assert repo.db.table_counts()["basket_items"] == 4


def test_foreign_key_enforced(repo):
    with repo.db.session() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO basket_items(basket_id, item_id, quantity) VALUES ('nope', 1, 1)")


def test_run_select_is_read_only(repo):
    assert len(repo.run_select("SELECT * FROM items")) == 4
    with pytest.raises(ValueError):
        repo.run_select("DELETE FROM items")
    with pytest.raises(Exception):   # rejected by PRAGMA query_only even if disguised
        repo.run_select("WITH x AS (SELECT 1) DELETE FROM basket_items")


def test_item_search_uses_index(repo):
    plan = " ".join(repo.explain("SELECT * FROM basket_items WHERE item_id = ?", (1,)))
    assert "idx_basket_items_item" in plan
