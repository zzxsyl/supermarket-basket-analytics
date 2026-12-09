"""SQL search, CRUD and summary queries on basket data.

Every query is parameterised (no string formatting of user input), which
prevents SQL injection and lets SQLite reuse query plans.
"""
from __future__ import annotations

import datetime as dt
import sqlite3

import pandas as pd

from .database_manager import DatabaseManager

# Base query returning one row per basket line, in human-readable form.
_LINES_SQL = """
SELECT t.basket_id, t.member_id, t.date, i.name AS item, bi.quantity
FROM basket_items bi
JOIN transactions t ON t.basket_id = bi.basket_id
JOIN items i        ON i.item_id   = bi.item_id
"""


class RecordNotFoundError(LookupError):
    pass


class BasketRepository:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    # ------------------------------------------------------------------ read
    def _read(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        with self.db.session(read_only=True) as conn:
            return pd.read_sql_query(sql, conn, params=params)

    def find_by_member(self, member_id: int) -> pd.DataFrame:
        return self._read(_LINES_SQL + "WHERE t.member_id = ? ORDER BY t.date, item", (int(member_id),))

    def find_by_item(self, item_name: str, partial: bool = False) -> pd.DataFrame:
        name = item_name.strip().lower()
        if partial:
            return self._read(_LINES_SQL + "WHERE i.name LIKE ? ORDER BY t.date", (f"%{name}%",))
        return self._read(_LINES_SQL + "WHERE i.name = ? ORDER BY t.date", (name,))

    def find_by_date_range(self, start: dt.date | str, end: dt.date | str) -> pd.DataFrame:
        s, e = _iso(start), _iso(end)
        if s > e:
            raise ValueError(f"Start date {s} is after end date {e}")
        return self._read(_LINES_SQL + "WHERE t.date BETWEEN ? AND ? ORDER BY t.date, t.member_id", (s, e))

    def get_basket(self, basket_id: str) -> pd.DataFrame:
        return self._read(_LINES_SQL + "WHERE t.basket_id = ? ORDER BY item", (basket_id,))

    def all_lines(self) -> pd.DataFrame:
        """Every basket line in the same column layout as DataCleaner output, so the
        analytics layer always works on the current database state (after CRUD)."""
        df = self._read(_LINES_SQL + "ORDER BY t.date, t.member_id, item")
        return df.rename(columns={"member_id": "member_number"})[
            ["basket_id", "member_number", "date", "item", "quantity"]]

    def list_items(self) -> list[str]:
        return self._read("SELECT name FROM items ORDER BY name")["name"].tolist()

    # ---------------------------------------------------------------- create
    def add_basket_item(self, member_id: int, date: dt.date | str, item_name: str, quantity: int = 1) -> str:
        """Add an item to a member's basket on a date. Creates the member, item and
        basket if they do not exist; if the item is already in the basket its
        quantity is increased. Returns the basket_id."""
        member_id, iso, name = int(member_id), _iso(date), _clean_item(item_name)
        if member_id <= 0:
            raise ValueError("Member number must be a positive integer")
        if quantity < 1:
            raise ValueError("Quantity must be at least 1")
        basket_id = f"{member_id}_{iso.replace('-', '')}"

        with self.db.session() as conn:
            conn.execute("INSERT OR IGNORE INTO members(member_id) VALUES (?)", (member_id,))
            conn.execute("INSERT OR IGNORE INTO items(name) VALUES (?)", (name,))
            conn.execute(
                "INSERT OR IGNORE INTO transactions(basket_id, member_id, date) VALUES (?, ?, ?)",
                (basket_id, member_id, iso),
            )
            conn.execute(
                "INSERT INTO basket_items(basket_id, item_id, quantity) "
                "VALUES (?, (SELECT item_id FROM items WHERE name = ?), ?) "
                "ON CONFLICT(basket_id, item_id) DO UPDATE SET quantity = quantity + excluded.quantity",
                (basket_id, name, quantity),
            )
        return basket_id

    # ---------------------------------------------------------------- update
    def update_quantity(self, basket_id: str, item_name: str, quantity: int) -> None:
        if quantity < 1:
            raise ValueError("Quantity must be at least 1 (use delete to remove an item)")
        with self.db.session() as conn:
            cur = conn.execute(
                "UPDATE basket_items SET quantity = ? "
                "WHERE basket_id = ? AND item_id = (SELECT item_id FROM items WHERE name = ?)",
                (quantity, basket_id, _clean_item(item_name)),
            )
            _require_row(cur, f"{item_name!r} not found in basket {basket_id}")

    def update_item(self, basket_id: str, old_item: str, new_item: str) -> None:
        """Correct a mis-recorded item. Refuses if the new item is already in the
        basket, rather than silently merging two lines."""
        old, new = _clean_item(old_item), _clean_item(new_item)
        with self.db.session() as conn:
            conn.execute("INSERT OR IGNORE INTO items(name) VALUES (?)", (new,))
            try:
                cur = conn.execute(
                    "UPDATE basket_items SET item_id = (SELECT item_id FROM items WHERE name = ?) "
                    "WHERE basket_id = ? AND item_id = (SELECT item_id FROM items WHERE name = ?)",
                    (new, basket_id, old),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"{new!r} is already in basket {basket_id}; update its quantity instead") from exc
            _require_row(cur, f"{old_item!r} not found in basket {basket_id}")

    # ---------------------------------------------------------------- delete
    def delete_basket_item(self, basket_id: str, item_name: str) -> None:
        """Remove one item line. If the basket becomes empty, the basket itself is
        removed so no empty transactions are left behind."""
        with self.db.session() as conn:
            cur = conn.execute(
                "DELETE FROM basket_items "
                "WHERE basket_id = ? AND item_id = (SELECT item_id FROM items WHERE name = ?)",
                (basket_id, _clean_item(item_name)),
            )
            _require_row(cur, f"{item_name!r} not found in basket {basket_id}")
            conn.execute(
                "DELETE FROM transactions WHERE basket_id = ? "
                "AND NOT EXISTS (SELECT 1 FROM basket_items WHERE basket_id = ?)",
                (basket_id, basket_id),
            )

    def delete_basket(self, basket_id: str) -> None:
        with self.db.session() as conn:
            cur = conn.execute("DELETE FROM transactions WHERE basket_id = ?", (basket_id,))
            _require_row(cur, f"Basket {basket_id} not found")  # basket_items removed by CASCADE

    # --------------------------------------------------------------- summary
    def summary_counts(self) -> dict[str, int]:
        sql = """
        SELECT
            (SELECT COUNT(*)              FROM basket_items)  AS basket_lines,
            (SELECT SUM(quantity)         FROM basket_items)  AS total_units,
            (SELECT COUNT(DISTINCT member_id) FROM transactions) AS active_members,
            (SELECT COUNT(DISTINCT item_id)   FROM basket_items) AS items_sold,
            (SELECT COUNT(*)              FROM transactions)  AS baskets
        """
        return {k: int(v) for k, v in self._read(sql).iloc[0].items()}

    def item_frequency(self, limit: int = 10, ascending: bool = False) -> pd.DataFrame:
        order = "ASC" if ascending else "DESC"
        return self._read(
            f"""SELECT i.name AS item, COUNT(*) AS baskets, SUM(bi.quantity) AS units
                FROM basket_items bi JOIN items i ON i.item_id = bi.item_id
                GROUP BY i.item_id ORDER BY baskets {order}, item LIMIT ?""",
            (limit,),
        )

    def member_activity(self, limit: int = 10) -> pd.DataFrame:
        return self._read(
            """SELECT t.member_id, COUNT(DISTINCT t.basket_id) AS baskets, SUM(bi.quantity) AS units
               FROM transactions t JOIN basket_items bi ON bi.basket_id = t.basket_id
               GROUP BY t.member_id ORDER BY baskets DESC, units DESC LIMIT ?""",
            (limit,),
        )

    def monthly_baskets(self) -> pd.DataFrame:
        return self._read(
            "SELECT substr(date, 1, 7) AS month, COUNT(*) AS baskets "
            "FROM transactions GROUP BY month ORDER BY month"
        )

    # ------------------------------------------------------------- ad-hoc SQL
    def run_select(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        """Run a user-supplied read-only query (for the 'run SQL' menu option).
        The connection is opened with query_only, so writes are rejected by SQLite."""
        if not sql.lstrip().lower().startswith(("select", "with")):
            raise ValueError("Only SELECT queries are allowed here")
        return self._read(sql, params)

    def explain(self, sql: str, params: tuple = ()) -> list[str]:
        with self.db.session(read_only=True) as conn:
            return [row[-1] for row in conn.execute("EXPLAIN QUERY PLAN " + sql, params)]


# ------------------------------------------------------------------ helpers
def _iso(value: dt.date | str) -> str:
    if isinstance(value, dt.date):
        return value.isoformat()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y"):
        try:
            return dt.datetime.strptime(str(value).strip(), fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Invalid date {value!r}; use YYYY-MM-DD or DD-MM-YYYY")


def _clean_item(name: str) -> str:
    cleaned = " ".join(str(name).split()).lower()
    if not cleaned:
        raise ValueError("Item name cannot be empty")
    return cleaned


def _require_row(cursor: sqlite3.Cursor, message: str) -> None:
    if cursor.rowcount == 0:
        raise RecordNotFoundError(message)
