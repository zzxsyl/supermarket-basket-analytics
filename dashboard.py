"""Streamlit dashboard: a second presentation layer on the same BasketApp.

    streamlit run dashboard.py

No data, SQL or algorithm code lives here; this file only lays out widgets and
calls the same classes the CLI menu uses (see docs/dev_log.md, D14/D15).
"""
from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from basket_system.algorithm_service import (  # noqa: E402
    empirical_p_value, permutation_baseline, strong_pair_stats,
)
from basket_system.app import BasketApp  # noqa: E402
from basket_system.basket_analytics import BasketAnalytics  # noqa: E402
from basket_system.basket_repository import RecordNotFoundError  # noqa: E402
from basket_system.visualisation_service import VisualisationService  # noqa: E402

BLUE, GREY, MUTED = "#257de0", "#b9b9b9", "#666666"
USER_ERRORS = (ValueError, KeyError, RecordNotFoundError)

st.set_page_config(page_title="Supermarket Basket Analytics", layout="wide")


# =================================================================== setup
@st.cache_resource
def get_app() -> BasketApp:
    app = BasketApp()
    if not app.database_ready():
        app.rebuild_from_csv()
    app.log.info("Dashboard started")
    return app


app = get_app()


def flash(message: str) -> None:
    """Show a message after the next rerun (st.rerun clears the page)."""
    st.session_state["flash"] = message


if msg := st.session_state.pop("flash", None):
    st.success(msg)


# ============================================================ chart helpers
def hbar(df: pd.DataFrame, x: str, y: str, x_title: str, tooltip: list, fmt: str = ",.0f",
         color: alt.Color | str = BLUE, height: int | None = None,
         rule_at: float | None = None) -> alt.Chart:
    # Explicit category order: sort="-x" is silently dropped when layers differ
    # (e.g. a colour encoding on the bars only), which fell back to A-Z order (B12).
    order = df.sort_values(x, ascending=False)[y].tolist()
    base = alt.Chart(df).encode(
        x=alt.X(x, title=x_title, axis=alt.Axis(format=fmt)),
        y=alt.Y(y, sort=order, title=None, axis=alt.Axis(labelOverlap=False)),
        tooltip=tooltip,
    )
    if isinstance(color, str):
        bars = base.mark_bar(cornerRadiusEnd=4, color=color)
    else:
        bars = base.mark_bar(cornerRadiusEnd=4).encode(color=color)
    labels = base.mark_text(align="left", dx=4, color=MUTED, fontSize=11).encode(text=alt.Text(x, format=fmt))
    layers = [bars, labels]
    if rule_at is not None:
        layers.append(alt.Chart(pd.DataFrame({"x": [rule_at]}))
                      .mark_rule(color=MUTED, strokeDash=[4, 3]).encode(x="x:Q"))
    # Height is set on the outermost chart; a height inside a nested layer was ignored (B12).
    return alt.layer(*layers).properties(height=height or max(180, 28 * len(df)))


def show_table(df: pd.DataFrame, height: int | None = None) -> None:
    st.dataframe(df, width="stretch", hide_index=isinstance(df.index, pd.RangeIndex),
                 height=height or "auto")


# ================================================================ sidebar
with st.sidebar:
    st.header("🛒 Basket Analytics")
    counts = app.db.table_counts()
    st.caption(f"Database: {counts['transactions']:,} baskets · {counts['basket_items']:,} lines · "
               f"{counts['members']:,} members · {counts['items']} items")

    st.subheader("Filters")
    st.caption("Apply to the **Overview** and **Records** tabs.")
    all_items = app.repo.list_items()
    full = app.analytics.df
    d_min, d_max = full["date"].min().date(), full["date"].max().date()
    date_range = st.date_input("Date range", (d_min, d_max), min_value=d_min, max_value=d_max)
    item_filter = st.selectbox("Baskets containing item", [None] + all_items,
                               format_func=lambda x: "— any —" if x is None else x)
    member_filter = st.number_input("Member number", min_value=0, value=0, step=1,
                                    help="0 = all members")
    month_filter = st.selectbox("Month", [None] + list(range(1, 13)),
                                format_func=lambda m: "— any —" if m is None else dt.date(2000, m, 1).strftime("%B"))
    size_range = st.slider("Basket size (distinct items)", 1, 10, (1, 10))
    min_freq = st.number_input("Only items in at least N baskets", min_value=0, value=0, step=10,
                               help="0 = no limit")

    st.divider()
    if st.button("Rebuild database from CSV", help="Re-runs cleaning and reloads the database. "
                                                    "Discards any manual edits."):
        report = app.rebuild_from_csv()
        flash(f"Database rebuilt: {report.rows_out:,} lines, {report.baskets:,} baskets.")
        st.rerun()


def current_filter() -> dict:
    criteria: dict = {}
    if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
        if date_range != (d_min, d_max):
            criteria["start"], criteria["end"] = date_range
    if item_filter:
        criteria["item"] = item_filter
    if member_filter:
        criteria["member"] = int(member_filter)
    if month_filter:
        criteria["month"] = month_filter
    if size_range != (1, 10):
        criteria["min_basket_size"], criteria["max_basket_size"] = size_range
    if min_freq:
        criteria["min_item_frequency"] = int(min_freq)
    return criteria


criteria = current_filter()
filtered = app.analytics.filter(**criteria)


# =================================================================== tabs
st.title("Supermarket Basket Data Management and AI-Ready Analytics")
tabs = st.tabs(["📊 Overview", "🔎 Records & search", "🤝 Recommendations", "🕸️ Item graph",
                "🎲 Chance test", "✏️ Manage records", "🧮 SQL", "📥 Export"])

# ------------------------------------------------------------- overview
with tabs[0]:
    if criteria:
        st.info(f"Filtered view: {criteria}")
    if filtered.empty:
        st.warning("No basket lines match the current filters.")
    else:
        a = BasketAnalytics(filtered)
        o = a.overview()
        cols = st.columns(5)
        cols[0].metric("Baskets", f"{o['baskets']:,}")
        cols[1].metric("Basket lines", f"{o['records (basket lines)']:,}")
        cols[2].metric("Members", f"{o['unique members']:,}")
        cols[3].metric("Items", o["unique items"])
        cols[4].metric("Mean basket size", o["mean basket size"])

        left, right = st.columns(2)
        with left:
            st.subheader("Top 15 items")
            freq = a.item_frequency().head(15).reset_index()
            st.altair_chart(hbar(freq, "basket_share_%", "item", "% of baskets containing the item",
                                 ["item", "baskets", "units", "basket_share_%"], fmt=".1f"), width="stretch")
        with right:
            st.subheader("Baskets per month")
            monthly = a.activity_over_time("MS").reset_index()
            line = alt.Chart(monthly).mark_line(point=alt.OverlayMarkDef(size=40), color=BLUE, strokeWidth=2).encode(
                x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %Y")),
                y=alt.Y("baskets:Q", title="Baskets", scale=alt.Scale(zero=True)),
                tooltip=[alt.Tooltip("date:T", format="%B %Y"), "baskets", "active_members", "units"],
            ).properties(height=300)
            st.altair_chart(line, width="stretch")
            st.caption("The y-axis starts at zero, so the chart shows how flat activity really is.")

        left, right = st.columns(2)
        with left:
            st.subheader("Basket size distribution")
            sizes = a.basket_size_distribution().reset_index().rename(columns={"item": "size"})
            st.altair_chart(alt.Chart(sizes).mark_bar(color=BLUE, cornerRadiusEnd=4).encode(
                x=alt.X("size:O", title="Distinct items in basket", axis=alt.Axis(labelAngle=0)),
                y=alt.Y("baskets:Q", title="Baskets"),
                tooltip=["size", "baskets", "share_%"],
            ).properties(height=280), width="stretch")
        with right:
            st.subheader("Baskets by day of week")
            wd = a.weekday_profile().rename("baskets").rename_axis("day").reset_index()
            st.altair_chart(alt.Chart(wd).mark_bar(color=BLUE, cornerRadiusEnd=4).encode(
                x=alt.X("day:N", sort=None, title=None, axis=alt.Axis(labelAngle=0)),
                y=alt.Y("baskets:Q", title="Baskets"),
                tooltip=["day", "baskets"],
            ).properties(height=280), width="stretch")

        left, right = st.columns(2)
        with left:
            st.subheader("Most active members")
            members = a.member_activity().head(15).reset_index()
            members["member"] = "Member " + members["member_number"].astype(str)
            st.altair_chart(hbar(members, "baskets", "member", "Baskets (shopping days)",
                                 ["member", "baskets", "units", "distinct_items"]), width="stretch")
        with right:
            st.subheader("Least frequent items")
            show_table(a.bottom_items(10), height=390)

# ------------------------------------------------------- records & search
with tabs[1]:
    st.subheader("Filtered basket lines")
    st.caption(f"{len(filtered):,} lines in {filtered['basket_id'].nunique():,} baskets"
               + (f" · filters: {criteria}" if criteria else " · no filters (use the sidebar)"))
    view = filtered.assign(date=filtered["date"].dt.date)
    show_table(view.head(1000), height=350)
    st.download_button("Download filtered data (CSV)", view.to_csv(index=False).encode(),
                       "filtered_baskets.csv", "text/csv",
                       on_click=lambda: app.log.info(f"Dashboard export filtered CSV {criteria}"))

    st.divider()
    st.subheader("SQL search")
    mode = st.segmented_control("Search by", ["Member", "Item", "Date range"], default="Member")
    try:
        if mode == "Member":
            m = st.number_input("Member number", min_value=1, value=1808, step=1, key="sql_member")
            result = app.repo.find_by_member(int(m))
        elif mode == "Item":
            q = st.text_input("Item name (partial match)", "milk")
            result = app.repo.find_by_item(q, partial=True) if q.strip() else pd.DataFrame()
        else:
            c1, c2 = st.columns(2)
            s = c1.date_input("From", dt.date(2015, 1, 1), min_value=d_min, max_value=d_max, key="sql_from")
            e = c2.date_input("To", dt.date(2015, 1, 7), min_value=d_min, max_value=d_max, key="sql_to")
            result = app.repo.find_by_date_range(s, e)
        st.caption(f"{len(result):,} matching basket lines")
        show_table(result.head(1000), height=300)
    except USER_ERRORS as exc:
        st.error(str(exc))

# -------------------------------------------------------- recommendations
with tabs[2]:
    st.subheader("“Customers who bought X also bought…”")
    c1, c2, c3 = st.columns([2, 1, 1])
    item = c1.selectbox("Item", all_items, index=all_items.index("yogurt") if "yogurt" in all_items else 0)
    min_count = c2.slider("Minimum shared baskets", 1, 30, 10,
                          help="Pairs seen in fewer baskets are ignored: lift is unreliable for rare pairs.")
    k = c3.slider("Results", 5, 20, 10)
    g = app.graph
    by_count = pd.DataFrame([r.as_row() for r in g.recommend(item, k, "count", min_count)])
    by_lift = pd.DataFrame([r.as_row() for r in g.recommend(item, k, "lift", min_count)])

    if by_count.empty:
        st.warning("No related items reach this minimum. Lower the threshold.")
    else:
        by_count["vs chance"] = by_count["lift"].map(lambda v: "above chance (lift > 1)" if v > 1 else "at or below chance")
        left, right = st.columns(2)
        with left:
            st.markdown("**Ranked by raw count**")
            color = alt.Color("vs chance:N", title=None, legend=alt.Legend(orient="top"),
                              scale=alt.Scale(domain=["above chance (lift > 1)", "at or below chance"],
                                              range=[BLUE, GREY]))
            st.altair_chart(hbar(by_count, "count", "related", "Baskets bought together",
                                 ["related", "count", "confidence_%", "lift"], color=color), width="stretch")
            below = (by_count["lift"] <= 1).sum()
            st.caption(f"{below} of these {len(by_count)} are bought with {item} **no more often than chance**. "
                       "They rank high only because they are popular overall.")
        with right:
            st.markdown("**Ranked by lift**")
            st.altair_chart(hbar(by_lift, "lift", "related", "Lift (1 = chance level)",
                                 ["related", "count", "confidence_%", "lift"], fmt=".2f", rule_at=1),
                            width="stretch")
            st.caption("Lift > 1: bought together more often than if the two items were independent. "
                       "See the **Chance test** tab for how much to trust this.")
        with st.expander("Details (support, confidence, lift)"):
            show_table(by_lift)

# ------------------------------------------------------------- item graph
with tabs[3]:
    g = app.graph
    c = st.columns(4)
    c[0].metric("Items (nodes)", g.n_nodes)
    c[1].metric("Pairs seen together (edges)", f"{g.n_edges:,}")
    c[2].metric("Density", f"{g.density():.3f}")
    c[3].metric("Baskets", f"{g.n_baskets:,}")
    st.caption("Density 0.45 means almost half of all possible item pairs occur together at least once, "
               "so the raw graph has to be filtered to strong edges to show anything useful.")

    left, right = st.columns(2)
    with left:
        st.subheader("Breadth-first search over strong edges")
        start = st.selectbox("Start item", all_items, index=all_items.index("yogurt") if "yogurt" in all_items else 0,
                             key="bfs_item")
        b1, b2 = st.columns(2)
        depth = b1.slider("Max hops", 1, 4, 2)
        min_lift = b2.slider("Min lift per edge", 0.0, 2.0, 1.2, 0.1)
        reached = g.bfs(start, max_depth=depth, min_lift=min_lift, min_count=10)
        bfs_df = pd.DataFrame(sorted(reached.items(), key=lambda x: (x[1], x[0])), columns=["item", "hops"])
        st.caption(f"{len(bfs_df) - 1} items reachable (edges need lift ≥ {min_lift} and ≥ 10 shared baskets)")
        show_table(bfs_df, height=300)
    with right:
        st.subheader("Hub items and strongest pairs")
        hubs = pd.DataFrame(g.most_connected(10), columns=["item", "weighted degree"])
        st.altair_chart(hbar(hubs, "weighted degree", "item", "Weighted degree (sum of co-occurrences)",
                             ["item", "weighted degree"]), width="stretch")
        rank_by = st.segmented_control("Strongest pairs by", ["lift", "count"], default="lift")
        show_table(pd.DataFrame([r.as_row() for r in g.top_pairs(10, by=rank_by or "lift", min_count=10)]))

    st.subheader("Network of strong associations")
    net_lift = st.slider("Draw edges with lift ≥", 1.2, 2.0, 1.4, 0.1)

    @st.cache_data(show_spinner="Drawing network…")
    def network_png(min_lift: float, version: int) -> bytes:
        viz = VisualisationService(app.config.charts_dir / "dashboard")
        return viz.cooccurrence_network(app.graph, min_lift=min_lift).read_bytes()

    st.image(network_png(net_lift, g.n_baskets + g.n_edges), width="stretch")

# ------------------------------------------------------------ chance test
with tabs[4]:
    st.subheader("Are these associations stronger than chance?")
    st.markdown(
        "Items are randomly shuffled between baskets, keeping every basket's size and every item's total "
        "popularity. Any 'association' in the shuffled data is pure chance. If the real data is no stronger "
        "than the shuffles, its recommendations should not be trusted.")
    runs = st.select_slider("Number of shuffles", [50, 100, 200, 500], value=200)
    if st.button("Run permutation test", type="primary"):
        with st.spinner(f"Running {runs} shuffles…"):
            real = strong_pair_stats(app.graph)
            null = permutation_baseline(app.analytics.baskets().values(), runs=runs)
        app.log.info(f"Dashboard permutation test, {runs} runs")
        st.session_state["chance"] = (real, null)
    if "chance" in st.session_state:
        real, null = st.session_state["chance"]
        rows = []
        for key, label in (("pairs_above_threshold", "Pairs with lift > 1.5"), ("max_lift", "Strongest pair's lift")):
            values = [r[key] for r in null]
            rows.append({"measure": label, "real data": round(real[key], 2),
                         "shuffled mean": round(sum(values) / len(values), 2),
                         "shuffled range": f"{min(values):.2f} – {max(values):.2f}",
                         "p-value": round(empirical_p_value(real[key], values), 3)})
        show_table(pd.DataFrame(rows))
        hist = pd.DataFrame({"pairs": [r["pairs_above_threshold"] for r in null]})
        bars = alt.Chart(hist).mark_bar(color=GREY).encode(
            x=alt.X("pairs:Q", bin=alt.Bin(step=1), title="Pairs with lift > 1.5 (≥ 10 shared baskets)"),
            y=alt.Y("count():Q", title="Shuffled datasets"), tooltip=["count()"])
        rule = alt.Chart(pd.DataFrame({"x": [real["pairs_above_threshold"]], "label": ["real data"]})).mark_rule(
            color=BLUE, strokeWidth=3).encode(x="x:Q", tooltip=["label", "x"])
        st.altair_chart((bars + rule).properties(height=280), width="stretch")
        st.caption("Grey: shuffled datasets. Blue: real data. A small p-value for the *number* of strong pairs "
                   "means some real structure exists; a large p-value for the *strongest* pair means no single "
                   "pair stands out from chance.")

# --------------------------------------------------------- manage records
with tabs[5]:
    st.subheader("Add an item to a basket")
    with st.form("add", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns([1, 1, 2, 1])
        m = c1.number_input("Member", min_value=1, value=1000, step=1)
        d = c2.date_input("Date", dt.date(2015, 6, 1))
        name = c3.selectbox("Item", all_items, index=None, accept_new_options=True,
                            placeholder="Choose or type a new item")
        q = c4.number_input("Quantity", min_value=1, max_value=100, value=1)
        if st.form_submit_button("Add", type="primary"):
            try:
                if not name:
                    raise ValueError("Choose an item")
                basket = app.repo.add_basket_item(int(m), d, name, int(q))
                app.invalidate()
                app.log.info(f"Dashboard CRUD: added {q} x {name} to {basket}")
                flash(f"Added {q} × {name} to basket {basket}.")
                st.rerun()
            except USER_ERRORS as exc:
                st.error(str(exc))

    st.divider()
    st.subheader("Edit or delete")
    member = st.number_input("Find baskets of member", min_value=1, value=1000, step=1, key="edit_member")
    lines = app.repo.find_by_member(int(member))
    if lines.empty:
        st.info("This member has no baskets.")
    else:
        basket = st.selectbox("Basket", lines["basket_id"].unique().tolist()[::-1],
                              format_func=lambda b: f"{b}  ({lines.loc[lines.basket_id == b, 'date'].iloc[0]})")
        contents = app.repo.get_basket(basket)
        show_table(contents[["item", "quantity"]])
        op = st.segmented_control("Action", ["Change quantity", "Correct item name", "Delete item", "Delete basket"],
                                  default="Change quantity")
        try:
            if op == "Delete basket":
                if st.button(f"Delete basket {basket} ({len(contents)} items)", type="primary"):
                    app.repo.delete_basket(basket)
                    msg = f"Deleted basket {basket}."
                else:
                    msg = None
            else:
                target = st.selectbox("Item in this basket", contents["item"].tolist())
                msg = None
                if op == "Change quantity":
                    new_q = st.number_input("New quantity", 1, 100,
                                            int(contents.set_index("item").loc[target, "quantity"]))
                    if st.button("Save quantity", type="primary"):
                        app.repo.update_quantity(basket, target, int(new_q))
                        msg = f"{target}: quantity set to {new_q} in {basket}."
                elif op == "Correct item name":
                    new_name = st.selectbox("Correct item", [i for i in all_items if i != target])
                    if st.button("Save correction", type="primary"):
                        app.repo.update_item(basket, target, new_name)
                        msg = f"Changed {target} → {new_name} in {basket}."
                elif op == "Delete item":
                    if st.button(f"Delete {target}", type="primary"):
                        app.repo.delete_basket_item(basket, target)
                        msg = f"Removed {target} from {basket}."
            if msg:
                app.invalidate()
                app.log.info(f"Dashboard CRUD: {msg}")
                flash(msg)
                st.rerun()
        except USER_ERRORS as exc:
            st.error(str(exc))

# ------------------------------------------------------------------- SQL
with tabs[6]:
    st.subheader("Read-only SQL")
    with st.expander("Schema"):
        st.code("members(member_id PK)\nitems(item_id PK, name UNIQUE)\n"
                "transactions(basket_id PK, member_id FK, date, UNIQUE(member_id, date))\n"
                "basket_items(basket_id FK, item_id FK, quantity, PK(basket_id, item_id))", language="sql")
    examples = {
        "Top items": "SELECT i.name, COUNT(*) AS baskets, SUM(bi.quantity) AS units\nFROM basket_items bi\n"
                     "JOIN items i ON i.item_id = bi.item_id\nGROUP BY i.name\nORDER BY baskets DESC\nLIMIT 10",
        "Baskets per month": "SELECT substr(date, 1, 7) AS month, COUNT(*) AS baskets\nFROM transactions\n"
                             "GROUP BY month\nORDER BY month",
        "Largest baskets": "SELECT t.basket_id, t.member_id, t.date, COUNT(*) AS items\nFROM transactions t\n"
                           "JOIN basket_items bi ON bi.basket_id = t.basket_id\nGROUP BY t.basket_id\n"
                           "ORDER BY items DESC\nLIMIT 10",
    }
    example = st.segmented_control("Examples", list(examples), default="Top items")
    sql = st.text_area("SQL (SELECT only)", examples.get(example or "Top items"), height=180)
    show_plan = st.checkbox("Show query plan (EXPLAIN QUERY PLAN)")
    if st.button("Run query", type="primary"):
        try:
            result = app.repo.run_select(sql)
            app.log.info(f"Dashboard SQL: {sql.splitlines()[0][:80]}")
            st.caption(f"{len(result):,} rows")
            show_table(result.head(1000))
            if show_plan:
                st.code("\n".join(app.repo.explain(sql)))
        except Exception as exc:  # any SQL error is shown, never crashes the page
            st.error(f"{type(exc).__name__}: {exc}")

# ---------------------------------------------------------------- export
with tabs[7]:
    st.subheader("Export")
    st.markdown("A full Excel report: overview, item frequency, member activity, monthly activity, "
                "basket sizes, and top pairs by count and by lift.")
    if st.button("Build Excel report", type="primary"):
        path = app.export_report()
        st.session_state["report"] = path
    if path := st.session_state.get("report"):
        st.success(f"Saved to {path}")
        st.download_button("Download report", Path(path).read_bytes(), Path(path).name,
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
