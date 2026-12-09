"""Export filtered data and analytical reports to CSV / Excel."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

import pandas as pd


class ReportExporter:
    def __init__(self, exports_dir: Path | str) -> None:
        self.exports_dir = Path(exports_dir)
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, name: str, suffix: str) -> Path:
        safe = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_") or "export"
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        return self.exports_dir / f"{safe}_{stamp}{suffix}"

    def to_csv(self, df: pd.DataFrame, name: str) -> Path:
        if df.empty:
            raise ValueError("Nothing to export: the result is empty")
        path = self._path(name, ".csv")
        df.to_csv(path, index=not isinstance(df.index, pd.RangeIndex))
        return path

    def to_excel(self, sheets: dict[str, pd.DataFrame], name: str) -> Path:
        """One workbook, one sheet per report section."""
        if not sheets:
            raise ValueError("No sheets to export")
        path = self._path(name, ".xlsx")
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for sheet, df in sheets.items():
                keep_index = not isinstance(df.index, pd.RangeIndex)
                df.to_excel(writer, sheet_name=sheet[:31], index=keep_index)  # Excel limit: 31 chars
        return path
