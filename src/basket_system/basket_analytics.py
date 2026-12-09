"""Descriptive basket analytics and filtering (pandas, on the cleaned DataFrame).

Counting convention used throughout:
  * "baskets"  = number of distinct baskets an item appears in (set semantics;
                 used for popularity and co-occurrence, so a repeated row in a
                 basket is not counted twice);
  * "units"    = sum of quantity (includes repeated rows).
"""
from __future__ import annotations

import datetime as dt
from collections import Counter
from itertools import combinations

import pandas as pd


class BasketAnalytics:
    def __init__(self, clean: pd.DataFrame) -> None:
        required = {"basket_id", "member_number", "date", "item", "quantity"}
        if missing := required - set(clean.columns):
            raise ValueError(f"Missing columns: {sorted(missing)}")
        self.df = clean.assign(date=pd.to_datetime(clean["date"]))

    # ---------------------------------------------------------------- overview
    def overview(self) -> dict[str, float]:
        sizes = self._basket_sizes(self.df)
        return {
            "records (basket lines)": len(self.df),
            "units (incl. repeats)": int(self.df["quantity"].sum()),
            "unique members": self.df["member_number"].nunique(),
            "unique items": self.df["item"].nunique(),
            "baskets": len(sizes),
            "mean basket size": round(float(sizes.mean()), 2),
            "median basket size": float(sizes.median()),
            "first date": self.df["date"].min().date().isoformat(),
            "last date": self.df["date"].max().date().isoformat(),
        }

    # ------------------------------------------------------------ frequencies
    def item_frequency(self, df: pd.DataFrame | None = None) -> pd.DataFrame:
        df = self.df if df is None else df
        out = df.groupby("item").agg(baskets=("basket_id", "nunique"), units=("quantity", "sum"))
        out["basket_share_%"] = (out["baskets"] / df["basket_id"].nunique() * 100).round(2)
        return out.sort_values(["baskets", "units"], ascending=False)

    def top_items(self, k: int = 10) -> pd.DataFrame:
        return self.item_frequency().head(k)

    def bottom_items(self, k: int = 10) -> pd.DataFrame:
        return self.item_frequency().sort_values(["baskets", "units"]).head(k)

    def member_activity(self, df: pd.DataFrame | None = None) -> pd.DataFrame:
        df = self.df if df is None else df
        out = df.groupby("member_number").agg(
            baskets=("basket_id", "nunique"),
            units=("quantity", "sum"),
            distinct_items=("item", "nunique"),
            first_visit=("date", "min"),
            last_visit=("date", "max"),
        )
        return out.sort_values(["baskets", "units"], ascending=False)

    # --------------------------------------------------------------- temporal
    def activity_over_time(self, freq: str = "MS") -> pd.DataFrame:
        """Baskets, active members and units per period ('D' daily, 'W' weekly, 'MS' monthly)."""
        g = self.df.set_index("date").groupby(pd.Grouper(freq=freq))
        return pd.DataFrame({
            "baskets": g["basket_id"].nunique(),
            "active_members": g["member_number"].nunique(),
            "units": g["quantity"].sum(),
        })

    def weekday_profile(self) -> pd.Series:
        baskets = self.df.drop_duplicates("basket_id")
        order = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
        return baskets["date"].dt.day_name().value_counts().reindex(order)

    # ------------------------------------------------------------ basket size
    @staticmethod
    def _basket_sizes(df: pd.DataFrame) -> pd.Series:
        return df.groupby("basket_id")["item"].nunique()

    def basket_sizes(self) -> pd.Series:
        return self._basket_sizes(self.df)

    def basket_size_distribution(self) -> pd.DataFrame:
        s = self.basket_sizes().value_counts().sort_index()
        return pd.DataFrame({"baskets": s, "share_%": (s / s.sum() * 100).round(2)})

    # ------------------------------------------------------- item combinations
    def baskets(self) -> dict[str, frozenset[str]]:
        return {b: frozenset(items) for b, items in self.df.groupby("basket_id")["item"]}

    def common_pairs(self, k: int = 10) -> pd.DataFrame:
        """Most frequent item pairs (raw co-occurrence count). See CoOccurrenceGraph
        for lift-adjusted relationships."""
        counter: Counter[tuple[str, str]] = Counter()
        for items in self.baskets().values():
            counter.update(combinations(sorted(items), 2))
        rows = [(a, b, n) for (a, b), n in counter.most_common(k)]
        return pd.DataFrame(rows, columns=["item_a", "item_b", "baskets"])

    # --------------------------------------------------------------- filters
    def filter(
        self,
        member: int | None = None,
        item: str | None = None,
        start: dt.date | str | None = None,
        end: dt.date | str | None = None,
        year: int | None = None,
        month: int | None = None,
        min_basket_size: int | None = None,
        max_basket_size: int | None = None,
        min_item_frequency: int | None = None,
    ) -> pd.DataFrame:
        """Return basket lines matching every given criterion (all optional, AND-combined).

        `item` keeps the *whole basket* of any basket containing that item, so the
        result can be used to see what else was bought with it."""
        df = self.df
        if member is not None:
            df = df[df["member_number"] == int(member)]
        if start is not None or end is not None:
            s = pd.Timestamp(start) if start is not None else df["date"].min()
            e = pd.Timestamp(end) if end is not None else df["date"].max()
            if s > e:
                raise ValueError("start date is after end date")
            df = df[df["date"].between(s, e)]
        if year is not None:
            df = df[df["date"].dt.year == int(year)]
        if month is not None:
            if not 1 <= int(month) <= 12:
                raise ValueError("month must be 1-12")
            df = df[df["date"].dt.month == int(month)]
        if item is not None:
            name = " ".join(item.split()).lower()
            df = df[df["basket_id"].isin(df.loc[df["item"] == name, "basket_id"])]
        if min_basket_size is not None or max_basket_size is not None:
            sizes = self._basket_sizes(self.df)  # size of the *original* basket
            lo = min_basket_size or 0
            hi = max_basket_size or sizes.max()
            keep = sizes[(sizes >= lo) & (sizes <= hi)].index
            df = df[df["basket_id"].isin(keep)]
        if min_item_frequency is not None:
            freq = self.df.groupby("item")["basket_id"].nunique()
            df = df[df["item"].isin(freq[freq >= min_item_frequency].index)]
        return df.sort_values(["date", "member_number", "item"])
