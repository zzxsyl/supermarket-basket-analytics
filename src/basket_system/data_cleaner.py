"""Cleaning, validation and basket preparation.

Design decision on duplicates (see config.ini `duplicate_strategy`):
the dataset has no quantity column, so a repeated (member, date, item) row is
ambiguous - it may be a data-entry duplicate or the same item bought twice.
  * "quantity": collapse repeats into one row and record quantity = count.
                Nothing is lost; set-based analyses (co-occurrence) ignore quantity,
                count-based analyses (item frequency) can use it.
  * "drop":     keep one row per (member, date, item), quantity = 1.
Both are implemented so their effect on the results can be compared.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd


@dataclass
class CleaningReport:
    rows_in: int = 0
    missing_values: dict[str, int] = field(default_factory=dict)
    rows_dropped_missing: int = 0
    invalid_dates: int = 0
    invalid_member_numbers: int = 0
    item_names_changed: int = 0
    exact_duplicate_rows: int = 0
    duplicate_strategy: str = ""
    rows_out: int = 0
    baskets: int = 0

    def as_lines(self) -> list[str]:
        return [
            f"Rows read:                     {self.rows_in}",
            f"Missing values per column:     {self.missing_values}",
            f"Rows dropped (missing):        {self.rows_dropped_missing}",
            f"Rows dropped (invalid date):   {self.invalid_dates}",
            f"Rows dropped (invalid member): {self.invalid_member_numbers}",
            f"Item names standardised:       {self.item_names_changed}",
            f"Exact duplicate rows found:    {self.exact_duplicate_rows}",
            f"Duplicate strategy:            {self.duplicate_strategy}",
            f"Rows after cleaning:           {self.rows_out}",
            f"Baskets (member + date):       {self.baskets}",
        ]


class DataCleaner:
    def __init__(self, date_format: str = "%d-%m-%Y", duplicate_strategy: str = "quantity") -> None:
        if duplicate_strategy not in {"quantity", "drop"}:
            raise ValueError("duplicate_strategy must be 'quantity' or 'drop'")
        self.date_format = date_format
        self.duplicate_strategy = duplicate_strategy
        self.report = CleaningReport()

    # ---- public API -------------------------------------------------------
    def clean(self, raw: pd.DataFrame) -> pd.DataFrame:
        self.report = CleaningReport(rows_in=len(raw), duplicate_strategy=self.duplicate_strategy)
        df = raw.copy()
        df = self._drop_missing(df)
        df = self._standardise_items(df)
        df = self._parse_members(df)
        df = self._parse_dates(df)
        df = self._handle_duplicates(df)
        df = self._add_basket_id(df)
        df = df.sort_values(["date", "member_number", "item"]).reset_index(drop=True)
        self.report.rows_out = len(df)
        self.report.baskets = df["basket_id"].nunique()
        return df[["basket_id", "member_number", "date", "item", "quantity"]]

    @staticmethod
    def build_baskets(clean: pd.DataFrame) -> dict[str, frozenset[str]]:
        """Group items bought by the same member on the same date into a basket."""
        return {bid: frozenset(items) for bid, items in clean.groupby("basket_id")["item"]}

    # ---- steps ------------------------------------------------------------
    def _drop_missing(self, df: pd.DataFrame) -> pd.DataFrame:
        for col in ("Member_number", "Date", "itemDescription"):
            df[col] = df[col].astype("string").str.strip().replace("", pd.NA)
        self.report.missing_values = df.isna().sum().to_dict()
        before = len(df)
        df = df.dropna(subset=["Member_number", "Date", "itemDescription"])
        self.report.rows_dropped_missing = before - len(df)
        return df

    def _standardise_items(self, df: pd.DataFrame) -> pd.DataFrame:
        original = df["itemDescription"]
        # Only safe, mechanical normalisation: trim, collapse inner spaces, lower-case.
        # Semantically similar but distinct categories (e.g. 'bags' vs 'shopping bags')
        # are deliberately NOT merged - that would alter the original product taxonomy.
        cleaned = original.str.strip().str.replace(r"\s+", " ", regex=True).str.lower()
        self.report.item_names_changed = int((cleaned != original).sum())
        return df.assign(item=cleaned).drop(columns="itemDescription")

    def _parse_members(self, df: pd.DataFrame) -> pd.DataFrame:
        member = pd.to_numeric(df["Member_number"], errors="coerce")
        bad = member.isna() | (member <= 0) | (member % 1 != 0)
        self.report.invalid_member_numbers = int(bad.sum())
        df = df.loc[~bad].assign(member_number=member[~bad].astype(int))
        return df.drop(columns="Member_number")

    def _parse_dates(self, df: pd.DataFrame) -> pd.DataFrame:
        parsed = pd.to_datetime(df["Date"], format=self.date_format, errors="coerce")
        bad = parsed.isna()
        self.report.invalid_dates = int(bad.sum())
        df = df.loc[~bad].assign(date=parsed[~bad].dt.date)
        return df.drop(columns="Date")

    def _handle_duplicates(self, df: pd.DataFrame) -> pd.DataFrame:
        keys = ["member_number", "date", "item"]
        self.report.exact_duplicate_rows = int(df.duplicated(subset=keys).sum())
        grouped = df.groupby(keys, as_index=False).size().rename(columns={"size": "quantity"})
        if self.duplicate_strategy == "drop":
            grouped["quantity"] = 1
        return grouped

    @staticmethod
    def _add_basket_id(df: pd.DataFrame) -> pd.DataFrame:
        date_str = pd.to_datetime(df["date"]).dt.strftime("%Y%m%d")
        return df.assign(basket_id=df["member_number"].astype(str) + "_" + date_str)
