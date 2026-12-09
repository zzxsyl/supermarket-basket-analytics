"""Application service: wires the components together (composition root).

The UI talks only to this class, so the presentation layer could be swapped
(CLI -> Streamlit/notebook) without touching data, SQL or algorithm code.
The database is the single source of truth: analytics and the graph are rebuilt
from it lazily, and marked stale after every CRUD change.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .activity_logger import ActivityLogger
from .algorithm_service import CoOccurrenceGraph
from .basket_analytics import BasketAnalytics
from .basket_repository import BasketRepository
from .config import AppConfig
from .data_cleaner import CleaningReport, DataCleaner
from .data_loader import DataLoader
from .database_manager import DatabaseManager
from .report_exporter import ReportExporter
from .visualisation_service import VisualisationService


class BasketApp:
    def __init__(self, config: AppConfig | None = None) -> None:
        self.config = config or AppConfig.from_file()
        self.log = ActivityLogger(self.config.log_file)
        self.db = DatabaseManager(self.config.database)
        self.repo = BasketRepository(self.db)
        self.viz = VisualisationService(self.config.charts_dir)
        self.exporter = ReportExporter(self.config.exports_dir)
        self._analytics: BasketAnalytics | None = None
        self._graph: CoOccurrenceGraph | None = None

    # ------------------------------------------------------------ data
    def database_ready(self) -> bool:
        try:
            return self.db.table_counts()["basket_items"] > 0
        except Exception:
            return False

    def rebuild_from_csv(self) -> CleaningReport:
        raw = DataLoader().load(self.config.raw_csv)
        cleaner = DataCleaner(self.config.date_format, self.config.duplicate_strategy)
        clean = cleaner.clean(raw)
        clean.to_csv(self.config.cleaned_csv, index=False)
        self.db.create_schema(reset=True)
        self.db.load_cleaned_data(clean)
        self.invalidate()
        self.log.info(f"Rebuilt database from {self.config.raw_csv.name}: "
                      f"{cleaner.report.rows_out} lines, {cleaner.report.baskets} baskets")
        return cleaner.report

    def invalidate(self) -> None:
        """Call after any change to the database."""
        self._analytics = None
        self._graph = None

    def export_report(self) -> Path:
        """Full Excel report; shared by the CLI menu and the dashboard."""
        a, g = self.analytics, self.graph
        path = self.exporter.to_excel({
            "overview": pd.DataFrame(list(a.overview().items()), columns=["metric", "value"]),
            "item_frequency": a.item_frequency(),
            "member_activity": a.member_activity(),
            "monthly_activity": a.activity_over_time("MS"),
            "basket_sizes": a.basket_size_distribution(),
            "top_pairs_count": a.common_pairs(50),
            "top_pairs_lift": pd.DataFrame([r.as_row() for r in g.top_pairs(50, by="lift", min_count=10)]),
        }, "basket_report")
        self.log.info(f"Exported report {path.name}")
        return path

    # ----------------------------------------------------- lazy services
    @property
    def analytics(self) -> BasketAnalytics:
        if self._analytics is None:
            self._analytics = BasketAnalytics(self.repo.all_lines())
        return self._analytics

    @property
    def graph(self) -> CoOccurrenceGraph:
        if self._graph is None:
            self._graph = CoOccurrenceGraph().build(self.analytics.baskets().values())
        return self._graph
