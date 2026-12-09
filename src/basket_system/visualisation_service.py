"""Charts saved to outputs/charts (matplotlib)."""
from __future__ import annotations


class VisualisationService:
    def __init__(self, charts_dir) -> None:
        self.charts_dir = charts_dir

    def top_items_bar(self, freq): raise NotImplementedError
    def monthly_baskets_line(self, monthly): raise NotImplementedError
    def basket_size_histogram(self, sizes): raise NotImplementedError
