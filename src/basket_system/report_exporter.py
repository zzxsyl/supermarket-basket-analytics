"""Export filtered data / reports to CSV and Excel."""
from __future__ import annotations


class ReportExporter:
    def __init__(self, exports_dir) -> None:
        self.exports_dir = exports_dir

    def to_csv(self, df, name: str): raise NotImplementedError
    def to_excel(self, sheets: dict, name: str): raise NotImplementedError
