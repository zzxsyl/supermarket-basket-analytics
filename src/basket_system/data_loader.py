"""Loading the raw basket CSV and validating its structure."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REQUIRED_COLUMNS = ("Member_number", "Date", "itemDescription")


class DataValidationError(Exception):
    """Raised when the input file does not have the expected structure."""


class DataLoader:
    """Reads the raw CSV. Does not modify values; cleaning is DataCleaner's job."""

    def __init__(self, required_columns: tuple[str, ...] = REQUIRED_COLUMNS) -> None:
        self.required_columns = required_columns

    def load(self, path: Path | str) -> pd.DataFrame:
        path = Path(path)
        if not path.exists():
            raise FileNotFoundError(f"Dataset not found: {path}")
        # Read everything as string so that cleaning decides how to parse each field.
        df = pd.read_csv(path, dtype=str, keep_default_na=False, na_values=[""])
        if df.empty:
            raise DataValidationError(f"Dataset is empty: {path}")
        self.validate_columns(df)
        return df

    def validate_columns(self, df: pd.DataFrame) -> None:
        df.columns = [c.strip() for c in df.columns]
        missing = [c for c in self.required_columns if c not in df.columns]
        if missing:
            raise DataValidationError(f"Missing required column(s): {missing}")
