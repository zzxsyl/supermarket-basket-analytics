"""Advanced data structure: weighted, undirected item co-occurrence graph.

Representation (adjacency map):
    adjacency[a][b] = number of baskets containing both a and b   (edge weight)
    item_count[a]   = number of baskets containing a              (node weight)
    n_baskets       = total number of baskets
Stored symmetrically (adjacency[a][b] == adjacency[b][a]) so the neighbours of an
item can be read in O(degree) time.

Algorithms and complexity (V items, E edges, B baskets, k_b = size of basket b,
d = degree of the queried item, k = number of results):
    build              O(sum over b of k_b^2)   time,  O(V + E) space
    recommend          O(d log k)               heap-based top-k over neighbours
    most_connected     O(V log k)
    top_pairs          O(E log k)
    bfs                O(V + E)

Why lift and not raw counts: a raw co-occurrence count is dominated by popular
items (whole milk is in about 16% of baskets, so it is "bought with" almost
everything). Lift = P(a and b) / (P(a) P(b)) compares the co-occurrence with what
independence would predict; lift > 1 means the items appear together more often
than chance. Lift is unstable for rare items (one shared basket can give a huge
lift), so recommendations require a minimum pair count.
"""
from __future__ import annotations

import heapq
import random
from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import combinations
from typing import Iterable

RANKINGS = ("count", "confidence", "lift")


@dataclass(frozen=True)
class Relation:
    item: str
    related: str
    count: int          # baskets containing both
    support: float      # count / n_baskets
    confidence: float   # P(related | item)
    lift: float

    def as_row(self) -> dict:
        return {
            "item": self.item, "related": self.related, "count": self.count,
            "support_%": round(self.support * 100, 3),
            "confidence_%": round(self.confidence * 100, 2), "lift": round(self.lift, 3),
        }


class CoOccurrenceGraph:
    def __init__(self) -> None:
        self.adjacency: dict[str, dict[str, int]] = defaultdict(dict)
        self.item_count: dict[str, int] = defaultdict(int)
        self.n_baskets = 0

    # ------------------------------------------------------------------ build
    def build(self, baskets: Iterable[Iterable[str]]) -> "CoOccurrenceGraph":
        for basket in baskets:
            items = sorted(set(basket))          # set semantics: repeats ignored
            if not items:
                continue
            self.n_baskets += 1
            for it in items:
                self.item_count[it] += 1
            for a, b in combinations(items, 2):  # k_b(k_b-1)/2 pairs
                self.adjacency[a][b] = self.adjacency[a].get(b, 0) + 1
                self.adjacency[b][a] = self.adjacency[b].get(a, 0) + 1
        return self

    # ----------------------------------------------------------------- basics
    @property
    def n_nodes(self) -> int:
        return len(self.item_count)

    @property
    def n_edges(self) -> int:
        return sum(len(nbrs) for nbrs in self.adjacency.values()) // 2

    def density(self) -> float:
        v = self.n_nodes
        return self.n_edges / (v * (v - 1) / 2) if v > 1 else 0.0

    def _require(self, item: str) -> str:
        name = " ".join(item.split()).lower()
        if name not in self.item_count:
            raise KeyError(f"Unknown item: {item!r}")
        return name

    def relation(self, a: str, b: str) -> Relation:
        a, b = self._require(a), self._require(b)
        n_ab = self.adjacency[a].get(b, 0)
        p_a, p_b = self.item_count[a] / self.n_baskets, self.item_count[b] / self.n_baskets
        support = n_ab / self.n_baskets
        confidence = n_ab / self.item_count[a]
        return Relation(a, b, n_ab, support, confidence, support / (p_a * p_b))

    # ---------------------------------------------------- algorithm 1: recommend
    def recommend(self, item: str, k: int = 5, by: str = "lift", min_count: int = 5) -> list[Relation]:
        """'Customers who bought <item> also bought ...' ranked by the chosen measure.
        Uses a size-k heap (heapq.nlargest): O(d log k) instead of sorting all d neighbours."""
        if by not in RANKINGS:
            raise ValueError(f"by must be one of {RANKINGS}")
        item = self._require(item)
        candidates = (
            self.relation(item, other)
            for other, n in self.adjacency[item].items() if n >= min_count
        )
        return heapq.nlargest(k, candidates, key=lambda r: (getattr(r, by), r.count))

    # --------------------------------------------- algorithm 2: centrality
    def most_connected(self, k: int = 10, weighted: bool = True) -> list[tuple[str, int]]:
        """Items with the highest (weighted) degree: 'hub' products. O(V log k)."""
        score = (lambda it: sum(self.adjacency[it].values())) if weighted else (lambda it: len(self.adjacency[it]))
        return heapq.nlargest(k, ((it, score(it)) for it in self.item_count), key=lambda x: x[1])

    def top_pairs(self, k: int = 10, by: str = "count", min_count: int = 5) -> list[Relation]:
        """Strongest edges in the whole graph. Each undirected edge is visited once (a < b)."""
        if by not in RANKINGS:
            raise ValueError(f"by must be one of {RANKINGS}")
        edges = (
            self.relation(a, b)
            for a, nbrs in self.adjacency.items() for b, n in nbrs.items()
            if a < b and n >= min_count
        )
        return heapq.nlargest(k, edges, key=lambda r: (getattr(r, by), r.count))

    # ---------------------------------------------------- algorithm 3: BFS
    def bfs(self, start: str, max_depth: int = 2, min_lift: float = 1.0, min_count: int = 5) -> dict[str, int]:
        """Breadth-first search over 'strong' edges only (lift >= min_lift and
        count >= min_count). Returns {item: hop distance}. O(V + E).

        Without the edge filter the graph is so dense that almost every item is one
        hop away from every popular item, and BFS tells us nothing."""
        start = self._require(start)
        depth = {start: 0}
        queue = deque([start])
        while queue:
            current = queue.popleft()
            if depth[current] == max_depth:
                continue
            for nbr, n in self.adjacency[current].items():
                if nbr in depth or n < min_count:
                    continue
                if self.relation(current, nbr).lift < min_lift:
                    continue
                depth[nbr] = depth[current] + 1
                queue.append(nbr)
        return depth


# ------------------------------------------------- validation: null model
def strong_pair_stats(graph: CoOccurrenceGraph, min_count: int = 10, lift_threshold: float = 1.5) -> dict:
    lifts = [graph.relation(a, b).lift
             for a, nbrs in graph.adjacency.items() for b, n in nbrs.items() if a < b and n >= min_count]
    return {
        "eligible_pairs": len(lifts),
        "max_lift": max(lifts, default=0.0),
        "pairs_above_threshold": sum(lift > lift_threshold for lift in lifts),
    }


def permutation_baseline(baskets: Iterable[Iterable[str]], runs: int = 200, min_count: int = 10,
                         lift_threshold: float = 1.5, seed: int = 0) -> list[dict]:
    """Null model: shuffle all item occurrences across baskets, keeping every basket's
    size and every item's total frequency, so any association is pure chance.
    If the real data's strong pairs are no stronger than these, the 'insights'
    should not be trusted. Caveat: a shuffle can put the same item twice in a
    basket (then counted once), which slightly shrinks the null baskets."""
    rng = random.Random(seed)
    # sorted(): iteration order of a set of strings changes between Python processes
    # (hash randomisation), which made results irreproducible despite the fixed seed.
    baskets = [sorted(b) for b in baskets]
    pool = [it for b in baskets for it in b]
    sizes = [len(b) for b in baskets]
    results = []
    for _ in range(runs):
        rng.shuffle(pool)
        it = iter(pool)
        shuffled = [[next(it) for _ in range(s)] for s in sizes]
        results.append(strong_pair_stats(CoOccurrenceGraph().build(shuffled), min_count, lift_threshold))
    return results


def empirical_p_value(real_value: float, null_values: list[float]) -> float:
    """Share of shuffles at least as extreme as the real data, with the +1
    correction so that p is never reported as exactly 0."""
    return (1 + sum(v >= real_value for v in null_values)) / (1 + len(null_values))
