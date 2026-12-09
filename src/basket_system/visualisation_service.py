"""Static charts for the report and the CLI, saved as PNG to outputs/charts.

Style rules: single-series charts use one hue and no legend; when there are two
series, each gets a fixed colour and is also labelled directly. Grid and axes are
kept light; values are labelled selectively, never every point; there is never a
second y-axis (two measures are shown as two panels instead).
"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # file output only; no display needed
import matplotlib.pyplot as plt  # noqa: E402
import networkx as nx  # noqa: E402
import pandas as pd  # noqa: E402

BLUE, ORANGE = "#257de0", "#f47230"
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "figure.dpi": 150, "savefig.bbox": "tight", "font.size": 9,
    "axes.edgecolor": GRID, "axes.labelcolor": MUTED, "axes.titlecolor": TEXT,
    "axes.titlesize": 11, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6,
    "xtick.color": MUTED, "ytick.color": MUTED, "text.color": TEXT,
})


class VisualisationService:
    def __init__(self, charts_dir: Path | str) -> None:
        self.charts_dir = Path(charts_dir)
        self.charts_dir.mkdir(parents=True, exist_ok=True)

    def _save(self, fig: plt.Figure, name: str) -> Path:
        path = self.charts_dir / f"{name}.png"
        fig.savefig(path)
        plt.close(fig)
        return path

    @staticmethod
    def _hbar(ax, labels, values, color=BLUE, fmt="{:,.0f}") -> None:
        y = range(len(labels))
        ax.barh(y, values, color=color, height=0.7)
        ax.set_yticks(list(y), labels)
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        for yi, v in zip(y, values):
            ax.text(v, yi, " " + fmt.format(v), va="center", fontsize=8, color=MUTED)
        ax.margins(x=0.12)

    # ------------------------------------------------------------- 1. top items
    def top_items_bar(self, freq: pd.DataFrame, k: int = 15) -> Path:
        top = freq.head(k)
        fig, ax = plt.subplots(figsize=(7, 5))
        self._hbar(ax, top.index, top["basket_share_%"], fmt="{:.1f}%")
        ax.set_xlabel("% of baskets containing the item")
        ax.set_title(f"Top {k} items by share of baskets")
        return self._save(fig, "01_top_items")

    # -------------------------------------------------------- 2. monthly trend
    def monthly_baskets_line(self, monthly: pd.DataFrame) -> Path:
        fig, ax = plt.subplots(figsize=(8, 3.6))
        ax.plot(monthly.index, monthly["baskets"], color=BLUE, linewidth=2, marker="o", markersize=4)
        ax.set_ylim(0, monthly["baskets"].max() * 1.15)  # zero baseline: shows how flat activity is
        ax.set_ylabel("Baskets")
        ax.set_title("Baskets per month (2014-2015)")
        peak = monthly["baskets"].idxmax()
        ax.annotate(f"peak {monthly.loc[peak, 'baskets']}", (peak, monthly.loc[peak, "baskets"]),
                    textcoords="offset points", xytext=(0, 8), ha="center", fontsize=8, color=MUTED)
        return self._save(fig, "02_monthly_baskets")

    # ----------------------------------------------------- 3. basket sizes
    def basket_size_bar(self, dist: pd.DataFrame) -> Path:
        fig, ax = plt.subplots(figsize=(7, 3.6))
        ax.bar(dist.index, dist["baskets"], color=BLUE, width=0.75)
        ax.set_xticks(dist.index)
        ax.set_xlabel("Distinct items in basket")
        ax.set_ylabel("Baskets")
        ax.grid(axis="x", visible=False)
        for x, (n, share) in dist[["baskets", "share_%"]].iterrows():
            if share >= 2:
                ax.text(x, n, f"{share:.0f}%", ha="center", va="bottom", fontsize=8, color=MUTED)
        ax.set_title("Basket size distribution")
        return self._save(fig, "03_basket_sizes")

    # ------------------------------------------------- 4. active members
    def active_members_bar(self, members: pd.DataFrame, k: int = 15) -> Path:
        top = members.head(k)
        fig, ax = plt.subplots(figsize=(7, 5))
        self._hbar(ax, [f"Member {m}" for m in top.index], top["baskets"])
        ax.set_xlabel("Baskets (shopping days)")
        ax.set_title(f"Top {k} most active members")
        return self._save(fig, "04_active_members")

    # ------------------------------------------------------- 5. weekday
    def weekday_bar(self, weekday: pd.Series) -> Path:
        fig, ax = plt.subplots(figsize=(7, 3.4))
        ax.bar(weekday.index.str[:3], weekday.values, color=BLUE, width=0.7)
        ax.grid(axis="x", visible=False)
        ax.set_ylabel("Baskets")
        ax.set_title("Baskets by day of week: no weekend peak")
        return self._save(fig, "05_weekday")

    # --------------------------------------- 6. count vs lift recommendations
    def recommendation_comparison(self, item: str, by_count: list, by_lift: list) -> Path:
        """Two panels, not a dual axis: raw count ranking vs lift ranking."""
        fig, (left, right) = plt.subplots(1, 2, figsize=(10, 3.8))
        self._hbar(left, [r.related for r in by_count], [r.count for r in by_count], color=ORANGE)
        left.set_title("Ranked by raw count")
        left.set_xlabel("Baskets bought together")
        for i, r in enumerate(by_count):
            left.text(0, i, f" lift {r.lift:.2f}", va="center", fontsize=7.5, color="white")
        self._hbar(right, [r.related for r in by_lift], [r.lift for r in by_lift], fmt="{:.2f}")
        right.axvline(1, color=MUTED, linewidth=1, linestyle="--")
        right.set_title("Ranked by lift (pairs seen in >= 10 baskets)")
        right.set_xlabel("Lift (1 = chance level)")
        fig.suptitle(f"'Customers who bought {item} also bought...'", x=0.01, ha="left",
                     fontweight="bold", fontsize=12)
        fig.tight_layout()
        return self._save(fig, f"06_recommendations_{item.replace(' ', '_')}")

    # ----------------------------------------------------- 7. graph drawing
    def cooccurrence_network(self, graph, min_lift: float = 1.3, min_count: int = 10) -> Path:
        """Only 'strong' edges are drawn; the full graph (density 0.45) is unreadable."""
        g = nx.Graph()
        for a, nbrs in graph.adjacency.items():
            for b, n in nbrs.items():
                if a < b and n >= min_count:
                    lift = graph.relation(a, b).lift
                    if lift >= min_lift:
                        g.add_edge(a, b, lift=lift, count=n)
        fig, ax = plt.subplots(figsize=(13, 10))
        ax.axis("off")
        if g.number_of_edges() == 0:
            ax.text(0.5, 0.5, "No edges pass the thresholds", ha="center")
            return self._save(fig, "07_cooccurrence_network")
        pos = self._grid_component_layout(g)
        widths = [0.8 + 3 * (d["lift"] - min_lift) for _, _, d in g.edges(data=True)]
        sizes = [40 + graph.item_count[n] / 4 for n in g.nodes]
        nx.draw_networkx_edges(g, pos, ax=ax, width=widths, edge_color="#9cbfe8")
        nx.draw_networkx_nodes(g, pos, ax=ax, node_size=sizes, node_color=BLUE,
                               edgecolors="white", linewidths=1.5)
        label_pos = {n: (x, y + 0.09) for n, (x, y) in pos.items()}
        nx.draw_networkx_labels(g, label_pos, ax=ax, font_size=8, font_color=TEXT,
                                verticalalignment="bottom",
                                bbox={"boxstyle": "round,pad=0.15", "fc": "white", "ec": "none", "alpha": 0.8})
        ax.set_title(f"Item co-occurrence network: edges with lift >= {min_lift} and >= {min_count} "
                     f"shared baskets ({g.number_of_nodes()} items, {g.number_of_edges()} edges)\n"
                     "node size = item popularity, edge width = lift", fontsize=10)
        return self._save(fig, "07_cooccurrence_network")

    @staticmethod
    def _grid_component_layout(g: "nx.Graph", cols: int = 4) -> dict:
        """The strong-edge graph splits into many small clusters; a single spring
        layout pushes them apart and squashes each one. Instead, lay out each
        connected component separately in its own grid cell (largest first).
        A component with more than 8 nodes gets a double-width cell."""
        comps = sorted(nx.connected_components(g), key=len, reverse=True)
        pos, slot = {}, 0
        for comp in comps:
            wide = len(comp) > 8 and slot % cols < cols - 1
            cx, cy = (slot % cols + (0.5 if wide else 0)) * 3.0, -(slot // cols) * 2.6
            slot += 2 if wide else 1
            sub = g.subgraph(comp)
            if len(comp) > 2:
                # spring layout, not kamada_kawai: the latter needs scipy (see dev log B8)
                local = nx.spring_layout(sub, seed=7, k=1.5 / len(comp) ** 0.5, iterations=500)
            else:
                local = {n: (j * 1.0 - 0.5, 0) for j, n in enumerate(sorted(comp))}
            sx = 2.6 if wide else 1.2
            for n, (x, y) in local.items():
                pos[n] = (cx + x * sx, cy + y * (1.0 if wide else 0.85))
        return pos

    # ----------------------------------------------------- 8. chance test
    def permutation_test_chart(self, real: dict, null: list[dict], p_value: float) -> Path:
        fig, ax = plt.subplots(figsize=(7, 3.4))
        values = [r["pairs_above_threshold"] for r in null]
        observed = real["pairs_above_threshold"]
        bins = [b - 0.5 for b in range(min(values + [observed]) - 1, max(values + [observed]) + 3)]
        ax.hist(values, bins=bins, color="#b9b9b9", rwidth=0.85)
        ax.axvline(observed, color=BLUE, linewidth=2)
        ax.text(observed, ax.get_ylim()[1] * 0.95, f"  real data: {observed}\n  p = {p_value:.3f}",
                color=TEXT, fontsize=8.5, va="top")
        ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
        ax.set_xlabel("Item pairs with lift > 1.5 (pairs seen in >= 10 baskets)")
        ax.set_ylabel("Shuffled datasets")
        ax.grid(axis="x", visible=False)
        ax.set_title(f"Strong item pairs: real data vs {len(null)} random shuffles (grey)")
        return self._save(fig, "08_permutation_test")
