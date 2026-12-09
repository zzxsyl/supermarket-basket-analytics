# Development Log: Bugs, Decisions and Evidence

This log keeps material for the reflective report: §4 (data preparation), §5 (algorithms), §7 (testing and debugging), §8 (AI use) and §9 (critical reflection).
Each entry records **what happened, how it was found, how it was fixed, and what it taught**.

> AI-use note: the project skeleton and first drafts of the modules were written with an AI assistant (AI Collaboration level). The bugs below include problems in that AI-generated code. They were found by running tests and checking the output. Use this as evidence for §8 that AI output was checked, not trusted blindly.

---

## Part A: Bugs and errors

### B1. Python environment: pandas could not be imported
- **Symptom**: `import pandas` failed with `ModuleNotFoundError: No module named 'dateutil'` in the system Python 3.13.
- **Cause**: pandas was installed in the system Python without its required dependency `python-dateutil`.
- **Fix**: made a separate virtual environment (`.venv`) and pinned the versions in `requirements.txt`.
- **Lesson**: reproducibility. Without pinned versions, a marker might not be able to run the code. This supports the README and the non-functional "reliability" requirement.

### B2. Index benchmark loop dropped the same index twice
- **Symptom (found by reviewing the code before running it)**: the first version of `index_evidence()` ran `DROP INDEX` at the end of *every* loop iteration, so the second iteration would fail with "no such index".
- **Fix**: drop the index only after the "with index" phase.
- **Lesson**: AI-generated code that looks fine can still have control-flow errors. Read it before running it.

### B3. Assumed DDL rollback would restore the index
- **Symptom**: the first draft called `conn.rollback()` to "undo" the `DROP INDEX`, assuming DDL is transactional.
- **Cause**: SQLite *does* support transactional DDL. However, Python's `sqlite3` module (legacy transaction mode) only opens a transaction automatically before INSERT/UPDATE/DELETE/REPLACE. `DROP INDEX` was therefore auto-committed, and the rollback did nothing.
- **Fix**: run `CREATE INDEX` explicitly afterwards, and check with `sqlite_master` that the index exists after the program runs.
- **Lesson**: a database engine's behaviour and a driver's behaviour can differ. Verify state, don't assume it.

### B4. Stale query plan after DROP INDEX (statement cache)
- **Symptom**: after the index was dropped, `EXPLAIN QUERY PLAN` *still* reported `SEARCH ... USING INDEX idx_basket_items_item`, and the "without index" timing was therefore wrong.
- **How found**: the output contradicted what was expected. A small separate reproduction showed that the same connection kept the old plan, while a new connection with `cached_statements=0` showed `SCAN bi`.
- **Cause**: Python's `sqlite3` keeps a cache of prepared statements per connection, and the cached `EXPLAIN` statement was reused.
- **Fix**: use a new connection for each benchmark phase.
- **Corrected result**: with index 1.20 ms/query (SEARCH) vs. without 1.59 ms/query (SCAN).
- **Lesson**: performance evidence must itself be checked. A benchmark that measures the wrong thing is worse than no benchmark.

### B5. numpy scalar types leaking into output
- **Symptom**: `overview()` printed `np.float64(2.54)` instead of `2.54` (pandas 3 / numpy 2 show the type in the repr).
- **Fix**: convert to a Python `float` before returning.
- **Lesson**: a minor issue, but the values are shown to users and exported, so the types returned by an interface matter.

### B6. Lift-ranked recommendations dominated by one-off pairs (logic error, not a crash)
- **Symptom**: ranking "bought with yogurt" by lift with no threshold gave `bags` (2 shared baskets, lift 5.8), `frozen chicken` (1 basket) and similar. Across the whole graph the top "pair" had lift 311.7 from a *single* basket.
- **Cause**: lift divides by P(a)·P(b), so very rare items get large lifts from one or two shared baskets.
- **Fix**: a `min_count` threshold on pair count (default 5; the report uses 10).
- **Lesson**: a correct formula can still give useless results. The code passed all tests; only inspecting the output on real data showed the problem.

### B7. Permutation test not reproducible despite a fixed random seed (most important bug)
- **Symptom**: the same `permutation_baseline(seed=0)` gave a null range of 10–26 strong pairs in one run and included 27 and 28 in another run. This changed the conclusion of D10.
- **How found**: the histogram produced while making the charts did not match the numbers printed earlier. A test run under two different `PYTHONHASHSEED` values confirmed it.
- **Cause**: baskets are `frozenset`s of strings. Python randomises string hashing per process, so the iteration order of a set changes between runs. The pool of items given to the seeded shuffle therefore started in a different order each time, and the "seeded" result changed.
- **Fix**: sort each basket before building the pool. Now identical under different hash seeds. Regression test: `test_permutation_baseline_is_reproducible_regardless_of_item_order`. Runs increased from 20 to 200, and an empirical p-value is reported (about 2.7 s).
- **Lesson**: a fixed seed does not guarantee reproducibility when the input order is not fixed. The first conclusion (from 20 runs) was **withdrawn**, and D10 now records both versions. This is the clearest example in the project of checking a result before trusting it.

### B8. `kamada_kawai_layout` needs scipy
- **Symptom**: `ModuleNotFoundError: No module named 'scipy'` when trying a different graph layout for the network chart.
- **Decision**: do not add a large dependency for one chart layout. Use spring layout per component instead (see D13).

### B9. Activity log written to the wrong file (silent bug)
- **Symptom**: none visible. Checking the logger in isolation showed that a second `ActivityLogger` with a different file wrote its messages into the *first* logger's file, and its own file was never created.
- **How found**: while writing the UI tests, the logger design (a fixed name + "add a handler only once") looked suspicious, so a two-line experiment was run to check it.
- **Cause**: `logging.getLogger(name)` returns a process-wide singleton. The handler from the first file was reused for every later instance.
- **Impact**: in normal use (one app per process) it did not show. In the test suite, every test app logged into one shared file. No test checked the log contents, so 46 tests passed anyway.
- **Fix**: one logger per resolved file path, `propagate = False`. Regression test: `test_activity_is_logged_to_this_apps_file`.
- **Lesson**: passing tests only prove what they check. A feature without an assertion about its output (here: logging) is untested, even when the code runs.

### B10. CRUD prompt accepted items that were not in the basket
- **Symptom**: when changing or deleting an item, the prompt checked against *all* 167 shop items, and suggested e.g. "cat food" for a basket that did not contain it. The repository would then reject it with "not found", so it was a confusing two-step error rather than data corruption.
- **How found**: running the real menu with piped input.
- **Fix**: validate against the items of that basket only; an unknown basket id is reported immediately. Tests: `test_crud_item_must_be_in_that_basket`, `test_crud_unknown_basket`.

### B11. Dashboard never started on a fresh machine (found by the user)
- **Symptom**: `streamlit run dashboard.py` printed "Welcome to Streamlit! … enter your email address" and waited. The server never started, so http://localhost:8501 could not be reached.
- **Cause**: Streamlit asks for an e-mail address on its very first run. Every automated check missed this: `AppTest` does not start a server, and the developer test server was started with `--server.headless true`, which skips the prompt.
- **Fix**: a project-level `.streamlit/config.toml` with `headless = true`. The prompt is gone for anyone who runs the project, including a marker. The browser is no longer opened automatically, so the README now gives the URL.
- **Lesson**: automated tests ran in a different environment from a real first-time user. Testing on a clean set-up (or by another person) finds problems that tests cannot.

### B12. Recommendation charts were unsorted and hid half their labels (found from screenshots)
- **Symptom**: on the Recommendations tab, the "ranked by raw count" chart listed items A–Z instead of by count (whole milk, the top item, was at the bottom). Both charts showed a label for only every second bar.
- **How found**: taking screenshots for the report with a headless browser (Playwright, waiting for the page to finish loading). It was the first time the rendered page was inspected. D15 had recorded that the layout was never checked visually.
- **Cause**: two Altair layering problems. (1) `sort="-x"` is dropped when the layers of a chart have different encodings (colour on the bars, none on the text labels), so the order fell back to alphabetical. (2) The height was set on an inner layer; once the lift chart was layered again with the reference line, the outer chart used the default height, so labels overlapped and Vega-Lite hid every other one.
- **Fix**: `hbar()` now passes an explicit category order, disables label culling, adds the reference line itself and sets the height on the outermost chart. Re-checked by a new screenshot.
- **Lesson**: `AppTest` checks that a chart is *created*, not that it is *readable*. A chart that misorders the very ranking it exists to show passed all 52 tests. Visual output needs a visual check.

---

## Part B: Design decisions (alternatives → choice → evidence → limitation)

### D1. Repeated member/date/item rows (759 rows)
- **Alternatives**: (a) drop them as data-entry duplicates; (b) keep them as multiple purchases with a `quantity` count.
- **Choice**: (b), with (a) available through `config.ini`.
- **Evidence**: the top-10 item ranking is *identical* under both strategies; absolute counts differ by about 2–6% (whole milk 2502 vs 2363).
  205 baskets contain only one distinct item, all caused by repeated rows. This suggests the original export had at least two rows per basket.
- **Limitation**: the true meaning of a repeated row cannot be known without a quantity or till-receipt field.

### D2. Item-name standardisation
- Only mechanical fixes: trim spaces, collapse inner spaces, lower-case (383 rows changed, e.g. `'cream cheese '`, `'Instant food products'`).
- **Not merged**: `bags` / `shopping bags` / `cling film/bags`; `liquor` / `liquor (appetizer)`. Merging them would change the shop's product categories on the basis of a guess.

### D3. Basket definition
- Basket = member + date. Limitation: two visits on one day are merged into one basket; one visit cannot be split. There is no transaction ID, so this error cannot be measured.

### D4. Database schema
- 3NF: members, items, transactions, basket_items. ISO date text so that `BETWEEN` works.
- No separate index on `transactions(member_id)`: the index created automatically for `UNIQUE(member_id, date)` already starts with member_id.
- `ON DELETE CASCADE` from transactions to basket_items; `ON DELETE RESTRICT` on items, so purchase history is never removed silently.
- `PRAGMA foreign_keys = ON` is required because SQLite does not enforce foreign keys by default (checked by `test_foreign_key_enforced`).
- **Evidence for the index decision** (`docs/sql_examples.md`, query 5): the member search plan is `SEARCH t USING INDEX sqlite_autoindex_transactions_2 (member_id=?)`. The automatic UNIQUE index really is used, so a separate member index would only add write cost.
- **Cross-check**: the SQL self-join for item pairs (query 10) gives 222 / 209 / 174 / 167 / 158 for the top five pairs, exactly the same as `BasketAnalytics.common_pairs()` in pandas. Two independent implementations agree.

### D5. CRUD behaviour choices
- `update_item` **refuses** if the new item is already in the basket, instead of merging two lines silently.
- Deleting the last item of a basket also deletes the empty transaction, so no orphan baskets are left.
- The user-SQL option runs with `PRAGMA query_only = ON`. A keyword check alone is not enough, because a `WITH ... DELETE` statement passes it; the test confirms the database still rejects it.

### D6. How much the index helps (honest result)
- The index on item gives only about 25% speed-up for "whole milk". That item matches 2,363 baskets, so most of the time is spent fetching results. At about 38k rows a full scan is already cheap. The benefit grows with data size and with how selective the query is.

### D7. Data structure choice: co-occurrence graph (Option A) over heap or tree
- **Why a graph**: the main business question ("customers who bought X also bought…") is a question about *relationships between items*. A weighted adjacency map answers "neighbours of X" in O(degree).
- **Heap is still used**, inside the graph algorithms (`heapq.nlargest` for top-k). With only 167 items, O(d log k) against O(d log d) for a full sort makes no practical difference. The heap is used because it is the right tool and scales, *not* because it speeds up this dataset. `test_heap_topk_equals_full_sort` checks that it gives the same answers as a full sort.
- **Representation**: dict-of-dicts, stored in both directions. NetworkX was considered. It was not used for the core structure because the assignment asks for the data structure to be implemented and explained, and a hand-built adjacency map makes the Big-O analysis transparent. NetworkX could be used to draw the graph.
- **Measured cost**: build = 37,686 pair updates (sum k(k-1)/2) in about 8 ms. Baskets are small (median 2), so the O(sum k²) worst case behaves almost linearly here. It would grow fast with supermarket-scale baskets of 30+ items.

### D8. Ranking by raw count gives misleading recommendations
- By raw count, "bought with yogurt" = whole milk, other vegetables, rolls/buns, soda. Their lifts are **0.82, 0.77, 0.83, 0.70**, all **below 1**. These items appear with yogurt *less* often than chance would predict; they are simply popular.
- Whole milk has lift > 1 with only **27 of its 155** neighbours.
- Ranking by lift (min_count = 10) gives soft cheese 1.47, detergent 1.44, chewing gum 1.36 for yogurt.
- **Threshold sensitivity**: min_count 5 and min_count 10 give different lists, so the choice of threshold is a judgement call and should be stated in the report.

### D9. BFS needs edge filtering to mean anything
- Graph density is **0.452**: almost half of all possible item pairs occur at least once.
- Unfiltered BFS from yogurt reaches 96 items within 2 hops (67 directly), which says nothing useful.
- Thresholds (count ≥ 10): lift ≥ 1.0 → 46 items (13 at 1 hop); lift ≥ 1.2 → 13 (7); lift ≥ 1.5 → 0.

### D10. Are the associations real? Permutation test (key critical finding)
- **Method**: shuffle all item occurrences across baskets, keeping every basket's size and every item's total frequency, so any association left is pure chance. Compare the real data with the shuffles (pairs with count ≥ 10) and report an empirical p-value = (1 + #shuffles ≥ real) / (1 + #shuffles).
- **First version (withdrawn)**: 20 shuffles gave a range of 10–26 strong pairs, against 27 in the real data, and the log concluded "more than any shuffle". That run could not be reproduced (see B7), and with only 20 shuffles a single extra run can change the conclusion. **Corrected, reproducible result with 200 shuffles**:
  | | pairs with lift > 1.5 | strongest pair lift |
  |---|---|---|
  | real data | **27** of 962 | **2.39** |
  | 200 shuffles: range (mean) | 7 – 31 (16.6) | 1.76 – 4.40 (2.39) |
  | empirical p-value | **0.010** | **0.353** |
- **Interpretation**:
  - *Overall*: there are significantly more moderately strong pairs than chance would give (p = 0.01), so the data does contain *some* real association structure.
  - *Individually*: the strongest real pair is exactly as strong as the strongest pair in a typical shuffle (p = 0.35). About 16.6 of the 27 "strong" pairs would be expected by chance alone, so **roughly 60% of them may be false positives, and the method cannot tell which**. No single recommendation should be presented as a proven relationship.
- **Chart**: `outputs/charts/08_permutation_test.png` (null distribution in grey, real value in blue).
- **Other signs**: baskets per weekday are almost flat (2,067–2,188, no weekend peak) and baskets per month range only 539–711. Real supermarket data usually shows strong weekly patterns. This *may* mean the dataset is sampled, anonymised or partly synthetic. This cannot be proven, but it is a reason to present insights carefully.
- **Implication for the report**: the system is technically correct, but its business conclusions should be presented as hypotheses for further testing. Possible next steps: a significance test per pair (e.g. Fisher's exact test with multiple-comparison correction) and validation on another period of data.
- **Test**: `test_permutation_baseline_detects_real_association` plants a real association and checks that it beats the shuffled baseline, so the method can detect a true signal.

### D11. "Basket" vs "row" counting
- Item popularity is counted as *number of baskets containing the item*, not rows, so repeated rows do not inflate co-occurrence. `units` (sum of quantity) is reported separately.
- Checked: the raw data has **no basket with only one row** (minimum 2 rows per member/date). This confirms that the 205 single-item baskets after cleaning all come from repeated rows (see D1).

### D12. The database is the single source of truth for analytics
- **Problem with the first design**: analytics were computed from the cleaned CSV DataFrame. After a user added or deleted a basket through the menu, the statistics, graph and charts would still show the old data.
- **Choice**: `BasketApp` builds analytics and the graph *from the database* (`BasketRepository.all_lines()`), lazily, and marks them stale after every CRUD operation.
- **Evidence**: `test_crud_updates_analytics` adds a basket through the menu, checks that the basket count rises by one, then deletes it and checks that the count returns.
- **Trade-off**: rebuilding the graph after each change costs about 10 ms here. With millions of rows, incremental updates (adjusting only the edges of the changed basket, O(k²)) would be needed instead.

### D13. Visual design choices
- **Monthly line chart starts at zero**. A truncated y-axis would make a 539–711 range look like large swings. With a zero baseline the chart shows honestly how flat activity is. (A downward step from about 650 in 2014 to about 580 in 2015 is still visible.)
- **Recommendation chart uses two panels, not a dual axis**: raw count on the left, lift on the right with a reference line at lift = 1. The lifts are printed inside the count bars, so the reader can see that the top count-ranked items are *below* chance.
- **Network chart**: the full graph (6,260 edges) cannot be read, so only strong edges are drawn (lift ≥ 1.4, ≥ 10 shared baskets: 48 items, 37 edges). A single spring layout squashed the clusters together and labels overlapped. Each connected component is now laid out in its own grid cell.
  **Finding**: the strong edges form **many small, separate clusters, not one hub-centred network**. Whole milk, the most connected item by raw weight, has only three strong links (brandy, softener, housekeeping products).
- One colour for single-series charts, no legends where there is one series, light grid; labels only on selected values.

### D14. Presentation layer
- CLI menu chosen over Streamlit: no extra dependencies, works in any terminal, and can be fully tested. `UserInterface` accepts injectable `input_fn` / `output_fn`, so 11 end-to-end tests drive the real menu with scripted key presses.
- Input validation: every prompt asks again on bad input; an empty answer cancels; unknown items get "did you mean" suggestions. Each action runs inside an error boundary that reports and logs the error without crashing.
- `UserInterface` talks only to `BasketApp`, so a Streamlit front end could reuse every other class unchanged.

### D15. Second presentation layer: Streamlit dashboard
- **Why added**: the CLI satisfies the brief, but it is hard to explore 38k rows and read charts in a terminal. The dashboard adds interactive filters (sidebar), charts with hover tooltips, and forms for CRUD.
- **Evidence for the OOP design (D14)**: `dashboard.py` contains *no* data, SQL or algorithm code. It only calls `BasketApp`, the same object the CLI uses. Adding a second front end required **no changes** to loader, cleaner, database, repository, analytics or graph classes. One refactor was made: the Excel export logic was duplicated in both front ends, so it was moved into `BasketApp.export_report()`.
- **Charts**: Altair (Vega-Lite) for interactive tooltips. The recommendation chart colours count-ranked items by whether lift > 1, which shows directly that most "popular" companions are at or below chance.
- **Testing**: `tests/test_dashboard.py` uses Streamlit's `AppTest` to run the page without a browser. It checks that all 8 tabs render without exceptions, the metrics are correct, a sidebar filter changes the overview (soda → 1,453 baskets), and SQL writes are rejected.
- **Limitation**: AppTest checks logic and widgets, not the visual layout. Headless-browser screenshots of the page failed (Streamlit loads over a websocket, and the headless capture fired before the content arrived), so the layout has to be checked by hand in a browser. *Update*: Playwright, which waits for the page to finish loading, later produced working screenshots (`docs/screenshots/`), and the first visual check found B12.
- **Trade-off**: adds two dependencies (streamlit, altair). The CLI remains for environments without a browser.
