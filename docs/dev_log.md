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
- **Method**: shuffle all item occurrences across baskets, keeping every basket's size and every item's total frequency, so any association left is pure chance. Repeat 20 times and compare with the real data (pairs with count ≥ 10).
- **Result**:
  | | max lift | pairs with lift > 1.5 |
  |---|---|---|
  | real data | 2.39 | 27 of 962 |
  | 20 shuffles | 1.94 – 4.02 | 10 – 26 |
- **Interpretation**: the real data has slightly *more* moderately strong pairs than any shuffle (27 vs at most 26), so there is a weak signal overall. However, the single strongest real pair is no stronger than what chance produces. **No individual recommendation can be trusted as a real relationship on this evidence.**
- **Other signs**: baskets per weekday are almost flat (2,067–2,188, no weekend peak) and baskets per month range only 539–711. Real supermarket data usually shows strong weekly patterns. This *may* mean the dataset is sampled, anonymised or partly synthetic. This cannot be proven, but it is a reason to present insights carefully.
- **Implication for the report**: the system is technically correct, but its business conclusions should be presented as hypotheses for further testing. Possible next steps: a significance test per pair (e.g. Fisher's exact test with multiple-comparison correction) and validation on another period of data.
- **Test**: `test_permutation_baseline_detects_real_association` plants a real association and checks that it beats the shuffled baseline, so the method can detect a true signal.

### D11. "Basket" vs "row" counting
- Item popularity is counted as *number of baskets containing the item*, not rows, so repeated rows do not inflate co-occurrence. `units` (sum of quantity) is reported separately.
- Checked: the raw data has **no basket with only one row** (minimum 2 rows per member/date). This confirms that the 205 single-item baskets after cleaning all come from repeated rows (see D1).
