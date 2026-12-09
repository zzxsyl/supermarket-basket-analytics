# Supermarket Basket Data Management and AI-Ready Analytics System

WM9QF-15 Programming for Artificial Intelligence: individual assignment.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python main.py          # run the pipeline
python -m pytest -q     # run the unit tests
```

Settings (file paths, date format, duplicate strategy, top-k) are in `config.ini`.

## Project structure

```
main.py                      entry point
config.ini                   configuration
src/basket_system/
  config.py                  AppConfig: reads config.ini
  activity_logger.py         ActivityLogger: logs user activity to a file
  data_loader.py             DataLoader: reads the CSV and checks its columns
  data_cleaner.py            DataCleaner: cleans the data and builds baskets
  database_manager.py        DatabaseManager: SQLite schema and data loading
  basket_repository.py       BasketRepository: SQL search and CRUD
  basket_analytics.py        BasketAnalytics: statistics and filters
  algorithm_service.py       CoOccurrenceGraph: recommendations, BFS and chance test
  visualisation_service.py   VisualisationService: charts                    (TODO)
  report_exporter.py         ReportExporter: CSV and Excel export            (TODO)
  user_interface.py          UserInterface: command-line menu                (TODO)
tests/                       pytest unit tests
data/raw/                    original dataset
data/processed/              cleaned CSV and SQLite database
outputs/                     charts, exports, logs
```

## Key data decisions

- **Basket** = all items bought by one member on one date (`basket_id = <member>_<YYYYMMDD>`).
- **Repeated member/date/item rows**: the dataset has no quantity column. By default these rows are merged into one row with a `quantity` count. `main.py` compares this with dropping the repeats to show how much the choice affects the results.
- **Item names**: only trimmed, lower-cased and given single spaces. Similar but different categories (for example `bags` and `shopping bags`) are kept separate on purpose.
