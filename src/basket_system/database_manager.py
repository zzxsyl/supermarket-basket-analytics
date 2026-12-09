"""SQLite connection, schema creation and bulk loading.

Schema (3NF):
  members(member_id PK)
  items(item_id PK, name UNIQUE)
  transactions(basket_id PK, member_id FK -> members, date, UNIQUE(member_id, date))
  basket_items(basket_id FK -> transactions, item_id FK -> items, quantity,
               PK(basket_id, item_id))

Design notes:
  * Dates are stored as ISO-8601 text (YYYY-MM-DD) so that string order equals
    date order and BETWEEN works for range queries.
  * UNIQUE(member_id, date) enforces "one basket per member per day" and its
    automatic index already starts with member_id, so a separate index on
    transactions(member_id) would be redundant.
  * The basket_items PK starts with basket_id, so searching by item needs its
    own index on basket_items(item_id).
  * Deleting a transaction cascades to its basket_items; deleting an item that
    is still in a basket is refused (RESTRICT) so history is never lost silently.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import pandas as pd

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS members (
    member_id    INTEGER PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS items (
    item_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS transactions (
    basket_id    TEXT PRIMARY KEY,
    member_id    INTEGER NOT NULL REFERENCES members(member_id) ON DELETE CASCADE,
    date         TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    UNIQUE (member_id, date)
);

CREATE TABLE IF NOT EXISTS basket_items (
    basket_id    TEXT NOT NULL REFERENCES transactions(basket_id) ON DELETE CASCADE,
    item_id      INTEGER NOT NULL REFERENCES items(item_id) ON DELETE RESTRICT,
    quantity     INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    PRIMARY KEY (basket_id, item_id)
);

CREATE INDEX IF NOT EXISTS idx_transactions_date ON transactions(date);
CREATE INDEX IF NOT EXISTS idx_basket_items_item ON basket_items(item_id);
"""

TABLES = ("basket_items", "transactions", "items", "members")  # child tables first


class DatabaseManager:
    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def connect(self, read_only: bool = False) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA foreign_keys = ON")  # SQLite does not enforce FKs by default
        if read_only:
            conn.execute("PRAGMA query_only = ON")  # any write raises an error
        return conn

    @contextmanager
    def session(self, read_only: bool = False) -> Iterator[sqlite3.Connection]:
        """Open a connection; commit on success, roll back on error, always close."""
        conn = self.connect(read_only)
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def create_schema(self, reset: bool = False) -> None:
        with self.session() as conn:
            if reset:
                for table in TABLES:
                    conn.execute(f"DROP TABLE IF EXISTS {table}")
            conn.executescript(SCHEMA_SQL)

    def load_cleaned_data(self, clean: pd.DataFrame) -> dict[str, int]:
        """Bulk-insert a cleaned DataFrame (output of DataCleaner.clean) in one transaction."""
        required = {"basket_id", "member_number", "date", "item", "quantity"}
        if missing := required - set(clean.columns):
            raise ValueError(f"Cleaned data is missing columns: {sorted(missing)}")

        df = clean.assign(date=pd.to_datetime(clean["date"]).dt.strftime("%Y-%m-%d"))
        members = [(int(m),) for m in df["member_number"].unique()]
        items = [(name,) for name in sorted(df["item"].unique())]
        baskets = df[["basket_id", "member_number", "date"]].drop_duplicates()

        with self.session() as conn:
            conn.executemany("INSERT OR IGNORE INTO members(member_id) VALUES (?)", members)
            conn.executemany("INSERT OR IGNORE INTO items(name) VALUES (?)", items)
            conn.executemany(
                "INSERT OR IGNORE INTO transactions(basket_id, member_id, date) VALUES (?, ?, ?)",
                [(b, int(m), d) for b, m, d in baskets.itertuples(index=False)],
            )
            item_ids = dict(conn.execute("SELECT name, item_id FROM items"))
            conn.executemany(
                "INSERT INTO basket_items(basket_id, item_id, quantity) VALUES (?, ?, ?) "
                "ON CONFLICT(basket_id, item_id) DO UPDATE SET quantity = quantity + excluded.quantity",
                [(b, item_ids[i], int(q)) for b, i, q in df[["basket_id", "item", "quantity"]].itertuples(index=False)],
            )
        return self.table_counts()

    def table_counts(self) -> dict[str, int]:
        with self.session(read_only=True) as conn:
            return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in reversed(TABLES)}
