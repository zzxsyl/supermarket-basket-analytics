import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from basket_system.data_cleaner import DataCleaner  # noqa: E402
from basket_system.data_loader import DataLoader, DataValidationError  # noqa: E402


def raw(rows):
    return pd.DataFrame(rows, columns=["Member_number", "Date", "itemDescription"], dtype=str)


def test_loader_rejects_missing_column(tmp_path):
    f = tmp_path / "bad.csv"
    f.write_text("Member_number,Date\n1,01-01-2015\n")
    with pytest.raises(DataValidationError):
        DataLoader().load(f)


def test_loader_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        DataLoader().load(tmp_path / "nope.csv")


def test_item_names_are_standardised():
    df = DataCleaner().clean(raw([["1", "01-01-2015", " Cream  Cheese "], ["1", "01-01-2015", "milk"]]))
    assert set(df["item"]) == {"cream cheese", "milk"}


def test_invalid_dates_and_members_are_dropped():
    cleaner = DataCleaner()
    df = cleaner.clean(raw([
        ["1", "31-02-2015", "milk"],   # impossible date
        ["x", "01-01-2015", "milk"],   # non-numeric member
        ["2", "01-01-2015", "milk"],
    ]))
    assert len(df) == 1
    assert cleaner.report.invalid_dates == 1
    assert cleaner.report.invalid_member_numbers == 1


def test_duplicates_become_quantity():
    rows = [["1", "01-01-2015", "milk"]] * 3 + [["1", "01-01-2015", "bread"]]
    df = DataCleaner(duplicate_strategy="quantity").clean(raw(rows))
    assert df.set_index("item").loc["milk", "quantity"] == 3
    assert len(df) == 2


def test_duplicates_dropped():
    rows = [["1", "01-01-2015", "milk"]] * 3
    df = DataCleaner(duplicate_strategy="drop").clean(raw(rows))
    assert len(df) == 1 and df["quantity"].iloc[0] == 1


def test_basket_id_groups_member_and_date():
    df = DataCleaner().clean(raw([
        ["1", "01-01-2015", "milk"], ["1", "01-01-2015", "bread"], ["1", "02-01-2015", "milk"],
    ]))
    baskets = DataCleaner.build_baskets(df)
    assert baskets["1_20150101"] == frozenset({"milk", "bread"})
    assert len(baskets) == 2
