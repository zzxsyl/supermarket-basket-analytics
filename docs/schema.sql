-- Schema of data/processed/basket.db (exported from sqlite_master)
PRAGMA foreign_keys = ON;

CREATE TABLE members (
    member_id    INTEGER PRIMARY KEY
);

CREATE TABLE items (
    item_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE
);

CREATE TABLE transactions (
    basket_id    TEXT PRIMARY KEY,
    member_id    INTEGER NOT NULL REFERENCES members(member_id) ON DELETE CASCADE,
    date         TEXT NOT NULL CHECK (date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    UNIQUE (member_id, date)
);

CREATE TABLE basket_items (
    basket_id    TEXT NOT NULL REFERENCES transactions(basket_id) ON DELETE CASCADE,
    item_id      INTEGER NOT NULL REFERENCES items(item_id) ON DELETE RESTRICT,
    quantity     INTEGER NOT NULL DEFAULT 1 CHECK (quantity > 0),
    PRIMARY KEY (basket_id, item_id)
);

CREATE INDEX idx_transactions_date ON transactions(date);

CREATE INDEX idx_basket_items_item ON basket_items(item_id);
