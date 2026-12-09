"""Write docs/schema.sql and docs/sql_examples.md from the live database.

    python docs/sql_examples.py

Every query below is the one used by BasketRepository (or an equivalent
illustration), run against data/processed/basket.db, with its real output and
SQLite query plan.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from basket_system.basket_repository import BasketRepository  # noqa: E402
from basket_system.config import AppConfig  # noqa: E402
from basket_system.database_manager import DatabaseManager  # noqa: E402

EXAMPLES = [
    ("Summary counts", "Totals used on the overview page.",
     """SELECT
  (SELECT COUNT(*) FROM basket_items)              AS basket_lines,
  (SELECT SUM(quantity) FROM basket_items)         AS total_units,
  (SELECT COUNT(DISTINCT member_id) FROM transactions) AS members,
  (SELECT COUNT(*) FROM items)                     AS items,
  (SELECT COUNT(*) FROM transactions)              AS baskets""", ()),
    ("Most frequently purchased items", "Join + GROUP BY; popularity counted in baskets, not rows.",
     """SELECT i.name AS item, COUNT(*) AS baskets, SUM(bi.quantity) AS units
FROM basket_items bi
JOIN items i ON i.item_id = bi.item_id
GROUP BY i.item_id
ORDER BY baskets DESC, item
LIMIT 10""", ()),
    ("Least frequently purchased items", "Same query, ascending.",
     """SELECT i.name AS item, COUNT(*) AS baskets
FROM basket_items bi
JOIN items i ON i.item_id = bi.item_id
GROUP BY i.item_id
ORDER BY baskets ASC, item
LIMIT 5""", ()),
    ("Most active members", "Baskets (shopping days) and units per member.",
     """SELECT t.member_id, COUNT(DISTINCT t.basket_id) AS baskets, SUM(bi.quantity) AS units
FROM transactions t
JOIN basket_items bi ON bi.basket_id = t.basket_id
GROUP BY t.member_id
ORDER BY baskets DESC, units DESC
LIMIT 5""", ()),
    ("Search by member (parameterised)", "BasketRepository.find_by_member(1808). The `?` placeholder "
     "prevents SQL injection.",
     """SELECT t.basket_id, t.date, i.name AS item, bi.quantity
FROM basket_items bi
JOIN transactions t ON t.basket_id = bi.basket_id
JOIN items i        ON i.item_id   = bi.item_id
WHERE t.member_id = ?
ORDER BY t.date, item""", (1808,)),
    ("Search by date range", "ISO date text makes BETWEEN a correct range filter; uses idx_transactions_date.",
     """SELECT t.date, COUNT(DISTINCT t.basket_id) AS baskets, COUNT(*) AS lines
FROM transactions t
JOIN basket_items bi ON bi.basket_id = t.basket_id
WHERE t.date BETWEEN ? AND ?
GROUP BY t.date
ORDER BY t.date""", ("2015-01-01", "2015-01-07")),
    ("Search by item", "Uses idx_basket_items_item.",
     """SELECT substr(t.date, 1, 4) AS year, COUNT(*) AS baskets_with_item
FROM basket_items bi
JOIN transactions t ON t.basket_id = bi.basket_id
WHERE bi.item_id = (SELECT item_id FROM items WHERE name = ?)
GROUP BY year""", ("whole milk",)),
    ("Monthly basket activity", "",
     """SELECT substr(date, 1, 7) AS month, COUNT(*) AS baskets
FROM transactions
GROUP BY month
ORDER BY month
LIMIT 6""", ()),
    ("Basket size distribution", "Subquery: items per basket, then count baskets per size.",
     """SELECT size, COUNT(*) AS baskets
FROM (SELECT basket_id, COUNT(*) AS size FROM basket_items GROUP BY basket_id)
GROUP BY size
ORDER BY size""", ()),
    ("Item pairs bought together (self-join)", "Raw co-occurrence counts in SQL; the Python graph adds lift.",
     """SELECT a.name AS item_a, b.name AS item_b, COUNT(*) AS baskets
FROM basket_items x
JOIN basket_items y ON y.basket_id = x.basket_id AND y.item_id > x.item_id
JOIN items a ON a.item_id = x.item_id
JOIN items b ON b.item_id = y.item_id
GROUP BY x.item_id, y.item_id
ORDER BY baskets DESC
LIMIT 5""", ()),
]

CRUD = """-- Create (BasketRepository.add_basket_item) - one transaction
INSERT OR IGNORE INTO members(member_id) VALUES (?);
INSERT OR IGNORE INTO items(name) VALUES (?);
INSERT OR IGNORE INTO transactions(basket_id, member_id, date) VALUES (?, ?, ?);
INSERT INTO basket_items(basket_id, item_id, quantity)
VALUES (?, (SELECT item_id FROM items WHERE name = ?), ?)
ON CONFLICT(basket_id, item_id) DO UPDATE SET quantity = quantity + excluded.quantity;

-- Update (update_quantity)
UPDATE basket_items SET quantity = ?
WHERE basket_id = ? AND item_id = (SELECT item_id FROM items WHERE name = ?);

-- Delete one line, then remove the basket if it is now empty (delete_basket_item)
DELETE FROM basket_items
WHERE basket_id = ? AND item_id = (SELECT item_id FROM items WHERE name = ?);
DELETE FROM transactions WHERE basket_id = ?
AND NOT EXISTS (SELECT 1 FROM basket_items WHERE basket_id = ?);

-- Delete a whole basket (delete_basket): basket_items rows go by ON DELETE CASCADE
DELETE FROM transactions WHERE basket_id = ?;"""


def md_table(df) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join("---" for _ in cols) + "|"]
    for row in df.itertuples(index=False):
        lines.append("| " + " | ".join(f"{v:,}" if isinstance(v, int) else str(v) for v in row) + " |")
    return "\n".join(lines)


def main() -> None:
    config = AppConfig.from_file()
    db = DatabaseManager(config.database)
    repo = BasketRepository(db)

    with db.session(read_only=True) as conn:
        ddl = [r[0] + ";" for r in conn.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%' "
            "ORDER BY CASE type WHEN 'table' THEN 0 ELSE 1 END, rowid")]
    (ROOT / "docs" / "schema.sql").write_text(
        "-- Schema of data/processed/basket.db (exported from sqlite_master)\n"
        "PRAGMA foreign_keys = ON;\n\n" + "\n\n".join(ddl) + "\n")

    out = ["# SQL examples and outputs",
           "",
           "Generated by `python docs/sql_examples.py` against `data/processed/basket.db`. "
           "Schema: `docs/schema.sql`, ER diagram: `docs/diagrams/er_diagram.png`.",
           ""]
    for i, (title, note, sql, params) in enumerate(EXAMPLES, 1):
        df = repo.run_select(sql, params)
        n = len(df)
        if n > 12:
            df = df.head(12)
        plan = repo.explain(sql, params)
        out += [f"## {i}. {title}", ""]
        if note:
            out += [note, ""]
        out += ["```sql", sql + (f"\n-- params: {params}" if params else ""), "```", "",
                md_table(df) + (f"\n\n*… {n} rows in total*" if n > 12 else ""), "",
                "Query plan: `" + " | ".join(plan) + "`", ""]
    out += ["## CRUD statements (used by BasketRepository)", "", "```sql", CRUD, "```", ""]
    path = ROOT / "docs" / "sql_examples.md"
    path.write_text("\n".join(out))
    print(path)
    print(ROOT / "docs" / "schema.sql")


if __name__ == "__main__":
    main()
