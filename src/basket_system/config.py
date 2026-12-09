"""Application configuration loaded from config.ini."""
from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AppConfig:
    raw_csv: Path
    database: Path
    cleaned_csv: Path
    charts_dir: Path
    exports_dir: Path
    log_file: Path
    date_format: str
    duplicate_strategy: str
    top_k: int

    @classmethod
    def from_file(cls, path: Path | str = PROJECT_ROOT / "config.ini") -> "AppConfig":
        parser = configparser.ConfigParser()
        if not parser.read(path):
            raise FileNotFoundError(f"Config file not found: {path}")

        def p(key: str) -> Path:
            return PROJECT_ROOT / parser["paths"][key]

        strategy = parser["cleaning"].get("duplicate_strategy", "quantity")
        if strategy not in {"quantity", "drop"}:
            raise ValueError(f"duplicate_strategy must be 'quantity' or 'drop', got {strategy!r}")

        return cls(
            raw_csv=p("raw_csv"),
            database=p("database"),
            cleaned_csv=p("cleaned_csv"),
            charts_dir=p("charts_dir"),
            exports_dir=p("exports_dir"),
            log_file=p("log_file"),
            date_format=parser["cleaning"]["date_format"],
            duplicate_strategy=strategy,
            top_k=parser["analytics"].getint("top_k", 10),
        )
