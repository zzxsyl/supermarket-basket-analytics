"""Command-line menu (presentation layer).

Input validation: every prompt re-asks on invalid input, and an empty answer
cancels the current action. Each action runs inside an error boundary, so a
failure is reported and logged without crashing the program.
`input_fn` / `output_fn` are injectable so the menu can be tested automatically.
"""
from __future__ import annotations

import datetime as dt
from typing import Callable

import pandas as pd

from .algorithm_service import empirical_p_value, permutation_baseline, strong_pair_stats
from .app import BasketApp
from .basket_repository import RecordNotFoundError


class Cancelled(Exception):
    """User left a prompt empty to cancel the current action."""


class UserInterface:
    def __init__(self, app: BasketApp, input_fn: Callable[[str], str] = input,
                 output_fn: Callable[[str], None] = print) -> None:
        self.app = app
        self._input = input_fn
        self.out = output_fn
        self.menu: list[tuple[str, Callable[[], None]]] = [
            ("Load / rebuild database from CSV", self.load_data),
            ("View records (latest lines or one basket)", self.view_records),
            ("Search via SQL (member / item / date range)", self.search),
            ("Filter baskets (multiple criteria) and export", self.filter_baskets),
            ("Summary statistics", self.statistics),
            ("'Customers who bought X also bought...'", self.recommend),
            ("Co-occurrence graph: hubs, BFS, strongest pairs", self.graph_tools),
            ("Is it more than chance? (permutation test)", self.chance_test),
            ("Add / update / delete basket records", self.crud),
            ("Run a read-only SQL query", self.custom_sql),
            ("Generate charts", self.charts),
            ("Export full report to Excel", self.export_report),
        ]

    # ================================================================ loop
    def run(self) -> None:
        pd.set_option("display.width", 120)
        pd.set_option("display.max_columns", 12)
        self.out("\n=== Supermarket Basket Data Management and AI-Ready Analytics System ===")
        if not self.app.database_ready():
            self.out("No database found - building it from the CSV first.")
            self._safe(self.load_data)
        while True:
            self.out("")
            for i, (label, _) in enumerate(self.menu, 1):
                self.out(f"{i:>3}. {label}")
            self.out("  0. Exit")
            choice = self._input("Choose an option: ").strip()
            if choice == "0":
                self.app.log.info("Session ended")
                self.out("Goodbye.")
                return
            if not choice.isdigit() or not 1 <= int(choice) <= len(self.menu):
                self.out(f"Invalid choice {choice!r}. Enter a number from 0 to {len(self.menu)}.")
                continue
            label, action = self.menu[int(choice) - 1]
            self.app.log.info(f"Menu: {label}")
            self._safe(action)

    def _safe(self, action: Callable[[], None]) -> None:
        try:
            action()
        except Cancelled:
            self.out("Cancelled.")
        except (ValueError, KeyError, RecordNotFoundError, FileNotFoundError) as exc:
            self.out(f"Error: {exc}")
            self.app.log.warning(f"{action.__name__}: {exc}")
        except Exception as exc:  # last-resort boundary: never crash the menu
            self.out(f"Unexpected error: {exc}")
            self.app.log.error(f"{action.__name__}: {exc!r}")

    # ======================================================= input helpers
    def ask(self, prompt: str, optional: bool = False) -> str | None:
        value = self._input(f"{prompt}: ").strip()
        if not value:
            if optional:
                return None
            raise Cancelled
        return value

    def ask_int(self, prompt: str, lo: int | None = None, hi: int | None = None,
                optional: bool = False) -> int | None:
        while True:
            raw = self.ask(prompt, optional)
            if raw is None:
                return None
            try:
                value = int(raw)
                if (lo is not None and value < lo) or (hi is not None and value > hi):
                    raise ValueError
                return value
            except ValueError:
                rng = f" between {lo} and {hi}" if lo is not None and hi is not None else ""
                self.out(f"  Please enter a whole number{rng}.")

    def ask_date(self, prompt: str, optional: bool = False) -> dt.date | None:
        while True:
            raw = self.ask(f"{prompt} (YYYY-MM-DD)", optional)
            if raw is None:
                return None
            try:
                return dt.date.fromisoformat(raw)
            except ValueError:
                self.out("  Invalid date, e.g. 2015-03-21.")

    def ask_item(self, prompt: str = "Item name", must_exist: bool = True,
                 choices: list[str] | None = None) -> str:
        known = set(choices) if choices is not None else set(self.app.repo.list_items())
        while True:
            name = " ".join(self.ask(prompt).split()).lower()
            if not must_exist or name in known:
                return name
            close = sorted(i for i in known if name in i)[:8]
            self.out(f"  Unknown item {name!r}." + (f" Did you mean: {', '.join(close)}?" if close else ""))

    def ask_choice(self, prompt: str, options: dict[str, str]) -> str:
        while True:
            for key, label in options.items():
                self.out(f"   {key}) {label}")
            choice = self.ask(prompt)
            if choice in options:
                return choice
            self.out("  Invalid option.")

    def show(self, df: pd.DataFrame, limit: int = 20, title: str = "") -> None:
        if title:
            self.out(f"\n{title}")
        if df.empty:
            self.out("  (no matching records)")
            return
        self.out(df.head(limit).to_string())
        if len(df) > limit:
            self.out(f"  ... showing {limit} of {len(df)} rows")

    def offer_export(self, df: pd.DataFrame, name: str) -> None:
        if not df.empty and self._input("Export these results to CSV? (y/N): ").strip().lower() == "y":
            path = self.app.exporter.to_csv(df, name)
            self.app.log.info(f"Exported {len(df)} rows to {path.name}")
            self.out(f"Saved to {path}")

    # ============================================================ actions
    def load_data(self) -> None:
        report = self.app.rebuild_from_csv()
        self.out("\n".join(report.as_lines()))

    def view_records(self) -> None:
        basket = self.ask("Basket id (e.g. 1808_20150721), or Enter for the latest records", optional=True)
        if basket:
            self.show(self.app.repo.get_basket(basket), title=f"Basket {basket}")
        else:
            self.show(self.app.repo.all_lines().tail(20), title="Latest 20 basket lines")

    def search(self) -> None:
        mode = self.ask_choice("Search by", {"1": "member", "2": "item", "3": "date range"})
        if mode == "1":
            member = self.ask_int("Member number", lo=1)
            result, name = self.app.repo.find_by_member(member), f"member_{member}"
        elif mode == "2":
            item = self.ask("Item name (partial match)")
            result, name = self.app.repo.find_by_item(item, partial=True), f"item_{item}"
        else:
            start, end = self.ask_date("Start date"), self.ask_date("End date")
            result, name = self.app.repo.find_by_date_range(start, end), f"dates_{start}_{end}"
        self.show(result, title=f"{len(result)} matching basket lines")
        self.offer_export(result, f"search_{name}")

    def filter_baskets(self) -> None:
        self.out("Enter any criteria; press Enter to skip one.")
        criteria = {
            "member": self.ask_int("Member number", lo=1, optional=True),
            "item": self.ask("Baskets containing item", optional=True),
            "start": self.ask_date("From date", optional=True),
            "end": self.ask_date("To date", optional=True),
            "year": self.ask_int("Year", lo=2000, hi=2100, optional=True),
            "month": self.ask_int("Month", lo=1, hi=12, optional=True),
            "min_basket_size": self.ask_int("Minimum basket size", lo=1, optional=True),
            "max_basket_size": self.ask_int("Maximum basket size", lo=1, optional=True),
            "min_item_frequency": self.ask_int("Only items in at least N baskets", lo=1, optional=True),
        }
        used = {k: v for k, v in criteria.items() if v is not None}
        result = self.app.analytics.filter(**used)
        self.app.log.info(f"Filter {used}: {len(result)} lines")
        self.show(result, title=f"{len(result)} lines in {result['basket_id'].nunique()} baskets match {used or 'no filter'}")
        self.offer_export(result, "filtered_baskets")

    def statistics(self) -> None:
        a, k = self.app.analytics, self.app.config.top_k
        self.out("\nOverview")
        for key, value in a.overview().items():
            self.out(f"  {key:<24}{value}")
        self.show(a.top_items(k), title=f"Top {k} items")
        self.show(a.bottom_items(k), title=f"Least frequent {k} items")
        self.show(a.member_activity().head(k), title=f"Top {k} members")
        self.show(a.basket_size_distribution(), title="Basket sizes")
        self.show(a.activity_over_time("MS"), limit=24, title="Monthly activity")
        self.show(a.common_pairs(k), title="Most common pairs (raw count)")

    def recommend(self) -> None:
        item = self.ask_item()
        min_count = self.ask_int("Minimum shared baskets (Enter = 10)", lo=1, optional=True) or 10
        g = self.app.graph
        for by in ("count", "lift"):
            recs = g.recommend(item, k=self.app.config.top_k, by=by, min_count=min_count)
            self.show(pd.DataFrame([r.as_row() for r in recs]), title=f"Ranked by {by}:")
        self.out("Note: lift > 1 means bought together more often than chance; raw counts "
                 "favour popular items.")

    def graph_tools(self) -> None:
        g = self.app.graph
        self.out(f"Graph: {g.n_nodes} items, {g.n_edges} edges, density {g.density():.3f}")
        mode = self.ask_choice("Choose", {"1": "hub items", "2": "BFS from an item", "3": "strongest pairs"})
        if mode == "1":
            self.show(pd.DataFrame(g.most_connected(self.app.config.top_k), columns=["item", "weighted_degree"]))
        elif mode == "2":
            item = self.ask_item("Start item")
            depth = self.ask_int("Max hops (Enter = 2)", lo=1, hi=5, optional=True) or 2
            min_lift = float(self.ask("Minimum lift per edge (Enter = 1.2)", optional=True) or 1.2)
            reached = g.bfs(item, max_depth=depth, min_lift=min_lift, min_count=10)
            df = pd.DataFrame(sorted(reached.items(), key=lambda x: (x[1], x[0])), columns=["item", "hops"])
            self.show(df, limit=50, title=f"{len(df) - 1} items reachable over strong edges")
        else:
            by = "lift" if self.ask_choice("Rank by", {"1": "count", "2": "lift"}) == "2" else "count"
            pairs = g.top_pairs(self.app.config.top_k, by=by, min_count=10)
            self.show(pd.DataFrame([r.as_row() for r in pairs]))

    def chance_test(self) -> None:
        runs = self.ask_int("Number of shuffles (Enter = 200)", lo=10, hi=2000, optional=True) or 200
        self.out(f"Running {runs} shuffles...")
        real = strong_pair_stats(self.app.graph)
        null = permutation_baseline(self.app.analytics.baskets().values(), runs=runs)
        for key, label in (("pairs_above_threshold", "pairs with lift > 1.5"), ("max_lift", "strongest pair lift")):
            values = [r[key] for r in null]
            p = empirical_p_value(real[key], values)
            self.out(f"  {label:<22} real {real[key]:>6.2f}   shuffled {min(values):.2f}-{max(values):.2f}   p = {p:.3f}")
        path = self.app.viz.permutation_test_chart(
            real, null, empirical_p_value(real["pairs_above_threshold"], [r["pairs_above_threshold"] for r in null]))
        self.out(f"Chart saved to {path}")

    def crud(self) -> None:
        repo = self.app.repo
        op = self.ask_choice("Operation", {"1": "add item to a basket", "2": "change quantity",
                                           "3": "correct an item name", "4": "delete an item from a basket",
                                           "5": "delete a whole basket"})
        if op == "1":
            member = self.ask_int("Member number", lo=1)
            date = self.ask_date("Date")
            item = self.ask_item(must_exist=False)
            qty = self.ask_int("Quantity (Enter = 1)", lo=1, hi=100, optional=True) or 1
            basket = repo.add_basket_item(member, date, item, qty)
            msg = f"Added {qty} x {item} to basket {basket}"
        else:
            basket = self.ask("Basket id")
            contents = repo.get_basket(basket)
            if contents.empty:
                raise ValueError(f"Basket {basket} not found (format: <member>_<YYYYMMDD>)")
            self.show(contents, title=f"Basket {basket}")
            if op == "5":
                if self._input("Delete the whole basket? (y/N): ").strip().lower() != "y":
                    raise Cancelled
                repo.delete_basket(basket)
                msg = f"Deleted basket {basket}"
            else:
                item = self.ask_item("Item in this basket", choices=contents["item"].tolist())
                if op == "2":
                    qty = self.ask_int("New quantity", lo=1, hi=100)
                    repo.update_quantity(basket, item, qty)
                    msg = f"Set {item} quantity to {qty} in {basket}"
                elif op == "3":
                    new = self.ask_item("Correct item name", must_exist=False)
                    repo.update_item(basket, item, new)
                    msg = f"Changed {item} -> {new} in {basket}"
                else:
                    repo.delete_basket_item(basket, item)
                    msg = f"Removed {item} from {basket}"
        self.app.invalidate()
        self.app.log.info(f"CRUD: {msg}")
        self.out(msg)

    def custom_sql(self) -> None:
        self.out("Tables: members, items, transactions, basket_items (read-only).")
        sql = self.ask("SQL")
        self.show(self.app.repo.run_select(sql), limit=50)

    def charts(self) -> None:
        a, g, v = self.app.analytics, self.app.graph, self.app.viz
        item = self.ask_item("Item for the recommendation chart (e.g. yogurt)")
        paths = [
            v.top_items_bar(a.item_frequency()),
            v.monthly_baskets_line(a.activity_over_time("MS")),
            v.basket_size_bar(a.basket_size_distribution()),
            v.active_members_bar(a.member_activity()),
            v.weekday_bar(a.weekday_profile()),
            v.recommendation_comparison(item, g.recommend(item, 8, "count", 5), g.recommend(item, 8, "lift", 10)),
            v.cooccurrence_network(g, min_lift=1.4),
        ]
        self.app.log.info(f"Generated {len(paths)} charts")
        self.out("Charts saved:\n" + "\n".join(f"  {p}" for p in paths))

    def export_report(self) -> None:
        path = self.app.export_report()
        self.out(f"Report saved to {path}")
