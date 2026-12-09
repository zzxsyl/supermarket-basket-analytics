"""Reproduces every piece of evidence used in the report, in one run:
cleaning report, duplicate-strategy comparison, database load, SQL examples,
index benchmark, analytics, graph results, permutation test and all charts.

    python evidence.py > docs/evidence_output.txt
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from basket_system.activity_logger import ActivityLogger  # noqa: E402
from basket_system.algorithm_service import (  # noqa: E402
    CoOccurrenceGraph, empirical_p_value, permutation_baseline, strong_pair_stats,
)
from basket_system.basket_analytics import BasketAnalytics  # noqa: E402
from basket_system.basket_repository import BasketRepository  # noqa: E402
from basket_system.database_manager import DatabaseManager  # noqa: E402
from basket_system.config import AppConfig  # noqa: E402
from basket_system.data_cleaner import DataCleaner  # noqa: E402
from basket_system.data_loader import DataLoader  # noqa: E402
from basket_system.visualisation_service import VisualisationService  # noqa: E402


def compare_duplicate_strategies(raw, date_format: str, top_k: int) -> None:
    """Evidence for the duplicate-handling decision: does it change the results?"""
    results = {}
    for strategy in ("quantity", "drop"):
        clean = DataCleaner(date_format, strategy).clean(raw)
        results[strategy] = clean.groupby("item")["quantity"].sum().sort_values(ascending=False)

    q, d = results["quantity"], results["drop"]
    print(f"\nTop-{top_k} items: quantity-weighted vs. duplicates dropped")
    print(f"{'rank':<5}{'quantity strategy':<28}{'drop strategy':<28}")
    for i in range(top_k):
        print(f"{i + 1:<5}{f'{q.index[i]} ({q.iloc[i]})':<28}{f'{d.index[i]} ({d.iloc[i]})':<28}")
    same = list(q.index[:top_k]) == list(d.index[:top_k])
    print(f"Top-{top_k} ranking identical: {same}")


def main() -> None:
    config = AppConfig.from_file()
    log = ActivityLogger(config.log_file)

    raw = DataLoader().load(config.raw_csv)
    log.info(f"Loaded {len(raw)} rows from {config.raw_csv.name}")

    cleaner = DataCleaner(config.date_format, config.duplicate_strategy)
    clean = cleaner.clean(raw)
    log.info(f"Cleaned data: {cleaner.report.rows_out} rows, {cleaner.report.baskets} baskets")

    print("=== Cleaning report ===")
    print("\n".join(cleaner.report.as_lines()))

    config.cleaned_csv.parent.mkdir(parents=True, exist_ok=True)
    clean.to_csv(config.cleaned_csv, index=False)
    print(f"\nCleaned data written to {config.cleaned_csv.relative_to(Path.cwd()) if config.cleaned_csv.is_relative_to(Path.cwd()) else config.cleaned_csv}")

    compare_duplicate_strategies(raw, config.date_format, config.top_k)

    # ---- database stage ----
    db = DatabaseManager(config.database)
    db.create_schema(reset=True)
    t0 = time.perf_counter()
    counts = db.load_cleaned_data(clean)
    log.info(f"Database rebuilt: {counts}")
    print(f"\n=== Database ({config.database.name}) loaded in {time.perf_counter() - t0:.2f}s ===")
    for table, n in counts.items():
        print(f"  {table:<14}{n:>7}")

    repo = BasketRepository(db)
    print("\nSummary:", repo.summary_counts())
    print("\nMost frequent items:\n", repo.item_frequency(5).to_string(index=False))
    print("\nLeast frequent items:\n", repo.item_frequency(5, ascending=True).to_string(index=False))
    print("\nMost active members:\n", repo.member_activity(5).to_string(index=False))
    print("\nMember 1808's basket lines:\n", repo.find_by_member(1808).head(6).to_string(index=False))

    index_evidence(db)

    analytics_and_graph(clean, config)


def analytics_and_graph(clean, config: AppConfig) -> None:
    analytics = BasketAnalytics(clean)
    print("\n=== Analytics overview ===")
    for key, value in analytics.overview().items():
        print(f"  {key:<24}{value}")
    print("\nBasket size distribution:\n", analytics.basket_size_distribution().T.to_string())
    print("\nBaskets per weekday:", analytics.weekday_profile().to_dict())
    monthly = analytics.activity_over_time("MS")["baskets"]
    print(f"Baskets per month: min {monthly.min()}, max {monthly.max()}, mean {monthly.mean():.0f}")
    print("\nMost common pairs (raw count):\n", analytics.common_pairs(5).to_string(index=False))

    baskets = list(analytics.baskets().values())
    t0 = time.perf_counter()
    graph = CoOccurrenceGraph().build(baskets)
    pair_ops = sum(len(b) * (len(b) - 1) // 2 for b in baskets)
    print(f"\n=== Co-occurrence graph built in {(time.perf_counter() - t0) * 1000:.1f} ms ===")
    print(f"  nodes {graph.n_nodes}, edges {graph.n_edges}, density {graph.density():.3f}, "
          f"pair updates (sum k^2/2) {pair_ops}")
    print("  hub items (weighted degree):", graph.most_connected(5))

    for item in ("yogurt", "sausage"):
        print(f"\n'Customers who bought {item} also bought...'")
        for by, min_count in (("count", 5), ("lift", 1), ("lift", 10)):
            recs = graph.recommend(item, k=5, by=by, min_count=min_count)
            print(f"  by {by:<6} min_count={min_count:<3}",
                  [(r.related, r.count, round(r.lift, 2)) for r in recs])

    milk = graph.adjacency["whole milk"]
    above = sum(graph.relation("whole milk", other).lift > 1 for other in milk)
    print(f"\nwhole milk: lift > 1 with only {above} of its {len(milk)} neighbours")

    print("\nBFS from 'yogurt' (depth 2, count >= 10) for different lift thresholds:")
    for min_lift in (0.0, 1.0, 1.2, 1.5):
        reached = graph.bfs("yogurt", max_depth=2, min_lift=min_lift, min_count=10)
        hop1 = sum(d == 1 for d in reached.values())
        print(f"  min_lift {min_lift}: {len(reached) - 1} items reached ({hop1} at 1 hop)")

    real = strong_pair_stats(graph)
    null = permutation_baseline(baskets, runs=200)
    print("\n=== Are the associations stronger than chance? (200 random shuffles) ===")
    p_values = {}
    for key, label in (("pairs_above_threshold", "pairs with lift > 1.5"), ("max_lift", "strongest pair lift")):
        values = [r[key] for r in null]
        p_values[key] = empirical_p_value(real[key], values)
        print(f"  {label:<22} real {real[key]:6.2f}   shuffled {min(values):.2f}-{max(values):.2f}"
              f" (mean {sum(values) / len(values):.2f})   p = {p_values[key]:.3f}")

    # ---- charts ----
    viz = VisualisationService(config.charts_dir)
    paths = [
        viz.top_items_bar(analytics.item_frequency()),
        viz.monthly_baskets_line(analytics.activity_over_time("MS")),
        viz.basket_size_bar(analytics.basket_size_distribution()),
        viz.active_members_bar(analytics.member_activity()),
        viz.weekday_bar(analytics.weekday_profile()),
        viz.recommendation_comparison("yogurt", graph.recommend("yogurt", 8, "count", 5),
                                      graph.recommend("yogurt", 8, "lift", 10)),
        viz.cooccurrence_network(graph, min_lift=1.4),
        viz.permutation_test_chart(real, null, p_values["pairs_above_threshold"]),
    ]
    print(f"\n=== {len(paths)} charts saved to {config.charts_dir} ===")


def index_evidence(db: DatabaseManager, runs: int = 200) -> None:
    """Show that the item index changes the query plan and the run time."""
    sql = ("SELECT t.basket_id, t.date FROM basket_items bi "
           "JOIN transactions t ON t.basket_id = bi.basket_id WHERE bi.item_id = ?")
    print("\n=== Index evidence: search baskets by item ===")
    # A fresh connection per phase: sqlite3 caches prepared statements, and a cached
    # statement can keep its old plan after DROP INDEX (found while debugging).
    for label in ("with index", "without index"):
        with db.session() as conn:
            item_id = conn.execute("SELECT item_id FROM items WHERE name = 'whole milk'").fetchone()[0]
            plan = [r[-1] for r in conn.execute("EXPLAIN QUERY PLAN " + sql, (item_id,))]
            t0 = time.perf_counter()
            for _ in range(runs):
                conn.execute(sql, (item_id,)).fetchall()
            ms = (time.perf_counter() - t0) / runs * 1000
            print(f"  {label:<14} {ms:6.2f} ms/query   plan: {' | '.join(plan)}")
            if label == "with index":
                conn.execute("DROP INDEX idx_basket_items_item")
    with db.session() as conn:
        conn.execute("CREATE INDEX idx_basket_items_item ON basket_items(item_id)")  # restore


if __name__ == "__main__":
    main()
