import random
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from basket_system.algorithm_service import (  # noqa: E402
    CoOccurrenceGraph, empirical_p_value, permutation_baseline, strong_pair_stats,
)
from basket_system.basket_analytics import BasketAnalytics  # noqa: E402
from basket_system.data_cleaner import DataCleaner  # noqa: E402

# 4 baskets: {milk, bread}, {milk, bread, jam}, {milk, soda}, {jam, tea}
ROWS = [
    ["1", "01-01-2015", "milk"], ["1", "01-01-2015", "bread"],
    ["1", "08-01-2015", "milk"], ["1", "08-01-2015", "bread"], ["1", "08-01-2015", "jam"],
    ["1", "08-01-2015", "jam"],                     # repeat -> quantity 2
    ["2", "01-02-2015", "milk"], ["2", "01-02-2015", "soda"],
    ["3", "15-02-2016", "jam"], ["3", "15-02-2016", "tea"],
]


@pytest.fixture
def analytics():
    raw = pd.DataFrame(ROWS, columns=["Member_number", "Date", "itemDescription"], dtype=str)
    return BasketAnalytics(DataCleaner().clean(raw))


@pytest.fixture
def graph(analytics):
    return CoOccurrenceGraph().build(analytics.baskets().values())


# ----------------------------------------------------------- analytics
def test_overview(analytics):
    o = analytics.overview()
    assert o["baskets"] == 4 and o["unique members"] == 3 and o["unique items"] == 5
    assert o["units (incl. repeats)"] == 10 and o["records (basket lines)"] == 9


def test_item_frequency_counts_baskets_not_rows(analytics):
    f = analytics.item_frequency()
    assert f.loc["jam", "baskets"] == 2 and f.loc["jam", "units"] == 3
    assert f.index[0] == "milk"


def test_basket_size_distribution(analytics):
    d = analytics.basket_size_distribution()
    assert d.loc[2, "baskets"] == 3 and d.loc[3, "baskets"] == 1


def test_common_pairs(analytics):
    top = analytics.common_pairs(1).iloc[0]
    assert (top["item_a"], top["item_b"], top["baskets"]) == ("bread", "milk", 2)


def test_filters(analytics):
    assert analytics.filter(member=1)["basket_id"].nunique() == 2
    assert analytics.filter(year=2016)["item"].tolist() == ["jam", "tea"]
    assert set(analytics.filter(item="Soda")["item"]) == {"milk", "soda"}   # whole basket kept
    assert analytics.filter(min_basket_size=3)["basket_id"].nunique() == 1
    assert analytics.filter(start="2015-01-05", end="2015-02-28")["basket_id"].nunique() == 2
    assert set(analytics.filter(min_item_frequency=3)["item"]) == {"milk"}
    assert analytics.filter(member=1, month=1, item="jam")["basket_id"].nunique() == 1


def test_filter_rejects_bad_input(analytics):
    with pytest.raises(ValueError):
        analytics.filter(month=13)
    with pytest.raises(ValueError):
        analytics.filter(start="2016-01-01", end="2015-01-01")


# --------------------------------------------------------------- graph
def test_graph_structure(graph):
    assert graph.n_baskets == 4 and graph.n_nodes == 5 and graph.n_edges == 5
    assert graph.adjacency["milk"]["bread"] == graph.adjacency["bread"]["milk"] == 2


def test_relation_matches_hand_calculation(graph):
    # P(milk)=3/4, P(bread)=2/4, P(milk & bread)=2/4  ->  lift = 0.5 / (0.75*0.5) = 1.333
    r = graph.relation("milk", "bread")
    assert r.support == pytest.approx(0.5)
    assert r.confidence == pytest.approx(2 / 3)
    assert r.lift == pytest.approx(4 / 3)


def test_recommend_by_count_vs_lift(graph):
    by_count = graph.recommend("jam", k=3, by="count", min_count=1)
    by_lift = graph.recommend("jam", k=3, by="lift", min_count=1)
    assert by_count[0].count >= by_count[-1].count
    assert by_lift[0].related == "tea"        # tea only ever appears with jam


def test_min_count_filters_rare_pairs(graph):
    assert graph.recommend("jam", by="lift", min_count=2) == []


def test_unknown_item(graph):
    with pytest.raises(KeyError):
        graph.recommend("caviar")


def test_bfs_depths(graph):
    d = graph.bfs("tea", max_depth=3, min_lift=0, min_count=1)
    assert d == {"tea": 0, "jam": 1, "milk": 2, "bread": 2, "soda": 3}
    assert graph.bfs("tea", max_depth=1, min_lift=0, min_count=1) == {"tea": 0, "jam": 1}


def test_permutation_baseline_detects_real_association():
    """A planted association (a+b always together) must beat the shuffled baseline."""
    rng = random.Random(1)
    fillers = [f"f{n}" for n in range(20)]
    baskets = [["a", "b", rng.choice(fillers)] if i % 5 == 0 else rng.sample(fillers, 2) for i in range(1000)]
    real = strong_pair_stats(CoOccurrenceGraph().build(baskets), min_count=10)
    null = permutation_baseline(baskets, runs=5, min_count=10)
    assert real["max_lift"] > max(r["max_lift"] for r in null)


def test_permutation_baseline_is_reproducible_regardless_of_item_order():
    """Regression test for B7: the result must not depend on set iteration order."""
    baskets = [["a", "b", "c"], ["c", "d"], ["a", "d", "e"], ["b", "e"]] * 30
    reordered = [list(reversed(b)) for b in baskets]
    assert permutation_baseline(baskets, runs=3, min_count=1) == \
        permutation_baseline(reordered, runs=3, min_count=1)


def test_empirical_p_value():
    assert empirical_p_value(10, [1, 2, 3]) == pytest.approx(0.25)
    assert empirical_p_value(2, [1, 2, 3]) == pytest.approx(0.75)


def test_heap_topk_equals_full_sort():
    """The heap-based top-k must return the same answer as sorting everything."""
    rng = random.Random(42)
    items = [f"i{n}" for n in range(30)]
    baskets = [rng.sample(items, rng.randint(1, 6)) for _ in range(500)]
    g = CoOccurrenceGraph().build(baskets)
    for item in items[:5]:
        for by in ("count", "confidence", "lift"):
            heap = g.recommend(item, k=5, by=by, min_count=1)
            full = sorted((g.relation(item, o) for o in g.adjacency[item]),
                          key=lambda r: (getattr(r, by), r.count), reverse=True)[:5]
            assert [r.related for r in heap] == [r.related for r in full]
