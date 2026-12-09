# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for Artificial Intelligence: individual assignment.

A Python application that loads, cleans, stores (SQLite), queries, analyses and visualises supermarket basket data (38,765 rows; 3,898 members; 167 items; 14,963 baskets; 2014–2015). It includes an item co-occurrence graph for "customers who bought X also bought…" recommendations, and a permutation test that checks whether those associations are stronger than chance.

## Requirements

- Python 3.11 or later (developed with 3.13)
- Packages in `requirements.txt`: pandas, numpy, matplotlib, networkx, openpyxl, pytest, streamlit, altair

## Installation

```bash
cd basket_analytics
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Running

```bash
streamlit run dashboard.py                      # web dashboard, then open http://localhost:8501
python main.py                                  # command-line menu (same features)
python evidence.py > docs/evidence_output.txt   # regenerate all report evidence and the 8 charts
python -m pytest -q                             # 52 unit, end-to-end and dashboard tests
```

### Web dashboard

Tabs: **Overview** (metrics and interactive charts, driven by the sidebar filters), **Records & search** (filtered table, CSV download, SQL search), **Recommendations** (count vs lift), **Item graph** (BFS, hubs, strongest pairs, network), **Chance test** (permutation test), **Manage records** (CRUD), **SQL** (read-only queries, query plan), **Export** (Excel report).

### Command-line menu options

| # | Option | Assignment requirement |
|---|---|---|
| 1 | Load / rebuild database from CSV | Load, clean, store |
| 2 | View records | View cleaned records |
| 3 | Search via SQL (member / item / date range) | SQL retrieval and search |
| 4 | Filter baskets on up to 9 criteria, export to CSV | Filtering (at least 3 criteria), export |
| 5 | Summary statistics | Totals, top and bottom items, active members, basket sizes, monthly activity, common pairs |
| 6 | "Customers who bought X also bought…" | Recommendations (raw count vs lift) |
| 7 | Co-occurrence graph: hubs, BFS, strongest pairs | Data structure and algorithm |
| 8 | Permutation test | Checks whether associations beat chance |
| 9 | Add / update / delete basket records | CRUD |
| 10 | Read-only SQL query | Run SQL queries |
| 11 | Generate charts | Visualisation |
| 12 | Export full report to Excel | Report export |

Leave a prompt empty to cancel. Invalid input is asked again.

## Configuration (`config.ini`)

- **File paths**: raw CSV, database, cleaned CSV, charts, exports, log.
- **`date_format`**: the date format of the raw CSV.
- **`duplicate_strategy`**: `quantity` (merge repeated rows into one row with a count) or `drop` (keep one copy).
- **`top_k`**: how many results to show in rankings.

## Project structure

```
dashboard.py                    Streamlit web dashboard (presentation layer 2)
main.py                         command-line menu (presentation layer 1)
evidence.py                     reproduces every number and chart used in the report
config.ini                      configuration
src/basket_system/
  app.py                        BasketApp: connects the components; the database is the source of truth
  config.py                     AppConfig: reads config.ini
  activity_logger.py            ActivityLogger: user-activity log (outputs/logs/activity.log)
  data_loader.py                DataLoader: reads the CSV and validates its columns
  data_cleaner.py               DataCleaner: cleaning, duplicate handling, basket ids
  database_manager.py           DatabaseManager: SQLite schema (3NF, FKs, indexes), bulk load
  basket_repository.py          BasketRepository: parameterised SQL search, CRUD, summaries
  basket_analytics.py           BasketAnalytics: statistics and multi-criteria filters
  algorithm_service.py          CoOccurrenceGraph: lift, heap top-k, BFS, permutation test
  visualisation_service.py      VisualisationService: 8 charts (matplotlib)
  report_exporter.py            ReportExporter: CSV and Excel export
  user_interface.py             UserInterface: CLI menu with input validation
tests/                          pytest: cleaning, database, analytics/graph, menu end-to-end
data/raw/                       original dataset
data/processed/                 cleaned CSV and SQLite database (basket.db)
outputs/charts/                 generated charts
outputs/exports/                CSV and Excel exports
docs/dev_log.md                 bugs found, design decisions and evidence
docs/schema.sql                 database schema (exported from SQLite)
docs/sql_examples.md            10 example queries with real outputs and query plans, plus CRUD SQL
docs/diagrams/                  ER, architecture, UML class and data-structure diagrams
docs/diagrams.py                regenerates the diagrams
docs/sql_examples.py            regenerates schema.sql and sql_examples.md
docs/evidence_output.txt        output of evidence.py
```

## Database schema

```
members(member_id PK)
items(item_id PK, name UNIQUE)
transactions(basket_id PK, member_id FK -> members, date, UNIQUE(member_id, date))
basket_items(basket_id FK -> transactions, item_id FK -> items, quantity > 0,
             PK(basket_id, item_id))
indexes: transactions(date), basket_items(item_id)
```

## Key data decisions

All decisions are explained in `docs/dev_log.md`.

- **Basket**: all items bought by one member on one date (`basket_id = <member>_<YYYYMMDD>`).
- **Repeated member/date/item rows (759)**: merged into one row with a `quantity` count. The top-10 item ranking is the same whether repeats are merged or dropped.
- **Item names**: only trimmed, lower-cased and given single spaces. Similar but different categories are kept separate.
- **Recommendations**: ranked by lift with at least 10 shared baskets, because raw counts are dominated by popular items.
