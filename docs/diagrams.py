"""Generate the report diagrams (ER, architecture, class diagram, data structure).

    python docs/diagrams.py      ->  docs/diagrams/*.png

Drawn with matplotlib only, so no extra tools (Graphviz, PlantUML) are needed.
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "diagrams"
OUT.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT / "src"))

TEXT, MUTED, LINE = "#191919", "#666666", "#8a8a8a"
BLUE, BLUE_BG, BLUE_HEAD = "#257de0", "#eef5fd", "#257de0"
LAYER_BG = ["#f6f8fb", "#f3f9f6", "#fbf7f2", "#f7f5fb", "#f5f5f5"]
plt.rcParams.update({"font.size": 9, "font.family": "DejaVu Sans"})


def canvas(w: float, h: float):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(0, w)
    ax.set_ylim(0, h)
    ax.axis("off")
    return fig, ax


def save(fig, name: str) -> Path:
    path = OUT / f"{name}.png"
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return path


def table_box(ax, x, y, w, title, rows, row_h=0.32, head_h=0.42, note=None, head=BLUE_HEAD, fs=8.6, title_fs=10.5):
    """Entity / class box. (x, y) = top-left. rows: list of (left, right, bold)."""
    h = head_h + row_h * len(rows) + 0.12
    ax.add_patch(FancyBboxPatch((x, y - h), w, h, boxstyle="round,pad=0,rounding_size=0.08",
                                fc="white", ec=head, lw=1.4))
    ax.add_patch(FancyBboxPatch((x, y - head_h), w, head_h, boxstyle="round,pad=0,rounding_size=0.08",
                                fc=head, ec=head, lw=1.4))
    ax.add_patch(Rectangle((x, y - head_h), w, head_h / 2, fc=head, ec=head))
    ax.text(x + w / 2, y - head_h / 2, title, ha="center", va="center", color="white",
            fontsize=title_fs, fontweight="bold")
    for i, (left, right, bold) in enumerate(rows):
        ry = y - head_h - 0.06 - row_h * (i + 0.5)
        if left == "---":
            ax.plot([x + 0.1, x + w - 0.1], [ry, ry], color="#c8c8c8", lw=0.8)
            continue
        ax.text(x + 0.12, ry, left, ha="left", va="center", color=TEXT, fontsize=fs,
                fontweight="bold" if bold else "normal", family="DejaVu Sans Mono")
        if right:
            ax.text(x + w - 0.12, ry, right, ha="right", va="center", color=MUTED, fontsize=8)
    if note:
        ax.text(x + w / 2, y - h - 0.18, note, ha="center", va="top", color=MUTED, fontsize=8, style="italic")
    return h


def arrow(ax, p1, p2, text=None, style="-|>", color=LINE, ls="-", rad=0.0, text_offset=(0, 0.12), lw=1.2):
    ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle=style, mutation_scale=12, color=color, lw=lw,
                                 linestyle=ls, connectionstyle=f"arc3,rad={rad}", shrinkA=2, shrinkB=2))
    if text:
        mx, my = (p1[0] + p2[0]) / 2 + text_offset[0], (p1[1] + p2[1]) / 2 + text_offset[1]
        ax.text(mx, my, text, ha="center", va="bottom", fontsize=8, color=MUTED,
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none"))


# ======================================================================= ER
def crow(ax, x, y, direction):
    """Crow's foot 'many' end at (x, y); direction = +1 if the line comes from the left."""
    d = 0.22 * direction
    for dy in (-0.13, 0, 0.13):
        ax.plot([x - d, x], [y, y + dy], color=TEXT, lw=1.2)
    ax.plot([x - d * 1.6, x - d * 1.6], [y - 0.12, y + 0.12], color=TEXT, lw=1.2)  # mandatory bar


def one(ax, x, y, direction):
    """'Exactly one' end (two bars) at (x, y)."""
    for k in (0.12, 0.22):
        xx = x + k * direction
        ax.plot([xx, xx], [y - 0.12, y + 0.12], color=TEXT, lw=1.2)


def relation(ax, x1, x2, y, label, sub, many_left=False):
    """Line between two entities; 'one' end and crow's-foot 'many' end.
    Labels go above the line (name + cardinality) and below it (delete rule),
    kept short so they fit in the gap between the boxes."""
    ax.plot([x1, x2], [y, y], color=TEXT, lw=1.2)
    if many_left:
        crow(ax, x1, y, -1)
        one(ax, x2, y, -1)
    else:
        one(ax, x1, y, +1)
        crow(ax, x2, y, +1)
    ax.text((x1 + x2) / 2, y + 0.17, label, ha="center", va="bottom", fontsize=8.5, color=TEXT)
    ax.text((x1 + x2) / 2, y - 0.17, sub, ha="center", va="top", fontsize=7.6, color=MUTED, style="italic")


def er_diagram() -> Path:
    fig, ax = canvas(16, 4.6)
    ax.text(0.1, 4.45, "Entity-relationship diagram: basket.db (SQLite, 3NF)", fontsize=12.5,
            fontweight="bold", color=TEXT, va="top")
    top = 3.6
    boxes = [(0.2, 2.6), (4.3, 3.0), (8.8, 3.1), (13.4, 2.5)]   # (x, width)
    table_box(ax, boxes[0][0], top, boxes[0][1], "members", [("PK member_id", "INTEGER", True)], note="3,898 rows")
    table_box(ax, boxes[1][0], top, boxes[1][1], "transactions", [
        ("PK basket_id", "TEXT", True), ("FK member_id", "INTEGER", False), ("   date", "TEXT (ISO)", False),
        ("UNIQUE(member_id, date)", "", False)], note="14,963 rows · one basket per member per day")
    table_box(ax, boxes[2][0], top, boxes[2][1], "basket_items", [
        ("PK,FK basket_id", "TEXT", True), ("PK,FK item_id", "INTEGER", True),
        ("   quantity", "INTEGER > 0", False)], note="38,006 rows · composite primary key")
    table_box(ax, boxes[3][0], top, boxes[3][1], "items", [("PK item_id", "INTEGER", True), ("   name", "TEXT UNIQUE", False)],
              note="167 rows")

    row1 = top - 0.42 - 0.06 - 0.32 * 0.5
    right = [x + w for x, w in boxes]
    relation(ax, right[0], boxes[1][0], row1, "makes  1 : N", "CASCADE")
    relation(ax, right[1], boxes[2][0], row1, "contains  1 : N", "CASCADE")
    relation(ax, right[2], boxes[3][0], row1 - 0.32, "appears in  N : 1", "RESTRICT", many_left=True)

    ax.text(0.2, 0.95, "Delete rules:  CASCADE = deleting a member/basket also deletes its rows;  "
            "RESTRICT = an item that is still in a basket cannot be deleted.", fontsize=8.5, color=TEXT)
    ax.text(0.2, 0.62, "Indexes:  idx_transactions_date (date)  ·  idx_basket_items_item (item_id)  ·  "
            "the automatic UNIQUE(member_id, date) index also serves member searches.", fontsize=8.5, color=TEXT)
    ax.text(0.2, 0.28, "Notation:  ‖ = exactly one,  crow's foot = many (with bar: at least one).   "
            "basket_id = <member>_<YYYYMMDD>.   PRAGMA foreign_keys = ON on every connection.",
            fontsize=8.5, color=MUTED)
    return save(fig, "er_diagram")


# =========================================================== architecture
def box(ax, x, y, w, h, title, sub=None, fc="white", ec=BLUE, bold=True, fs=9.5):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.1", fc=fc, ec=ec, lw=1.3))
    ty = y + h / 2 + (0.13 if sub else 0)
    ax.text(x + w / 2, ty, title, ha="center", va="center", fontsize=fs, color=TEXT,
            fontweight="bold" if bold else "normal")
    if sub:
        ax.text(x + w / 2, y + h / 2 - 0.17, sub, ha="center", va="center", fontsize=7.6, color=MUTED)


def architecture() -> Path:
    """Three vertical columns (ingest | analyse | output) crossing five layers, so
    every data-flow arrow runs inside its own column and never crosses a box."""
    fig, ax = canvas(15, 10)
    ax.text(0.1, 9.9, "System architecture: layers and data flow", fontsize=12.5, fontweight="bold",
            color=TEXT, va="top")
    layers = [("Presentation", 8.0, 1.2, "UI only: no data, SQL or\nalgorithm code"),
              ("Application", 6.55, 1.15, "wires components;\nDB = single source of truth"),
              ("Domain services", 4.2, 2.0, "cleaning, analytics,\nalgorithms, output"),
              ("Data access", 2.35, 1.5, "parameterised SQL,\ntransactions, schema"),
              ("Storage", 0.6, 1.4, "files on disk")]
    for (name, y, h, desc), bg in zip(layers, LAYER_BG):
        ax.add_patch(Rectangle((0.1, y), 14.8, h, fc=bg, ec="none"))
        ax.text(0.25, y + h - 0.18, name, fontsize=10, fontweight="bold", color=TEXT, va="top")
        ax.text(0.25, y + h - 0.5, desc, fontsize=7.8, color=MUTED, va="top", linespacing=1.4)

    # column headers
    cols = {"A": 3.9, "B": 8.4, "C": 12.6}          # column centres
    for key, label in (("A", "① ingest"), ("B", "② analyse"), ("C", "③ output")):
        ax.text(cols[key], 0.2, label, ha="center", fontsize=9, color="#f47230", fontweight="bold")

    # presentation + application
    box(ax, 4.6, 8.2, 3.3, 0.8, "dashboard.py", "Streamlit web dashboard")
    box(ax, 9.0, 8.2, 3.3, 0.8, "UserInterface", "command-line menu")
    box(ax, 5.6, 6.75, 5.7, 0.75, "BasketApp", "composition root · lazy analytics & graph · invalidate() after CRUD")
    box(ax, 11.8, 6.85, 1.45, 0.55, "AppConfig", fs=8.3, ec="#9cbfe8")
    box(ax, 13.35, 6.85, 1.45, 0.55, "ActivityLogger", fs=8.0, ec="#9cbfe8")

    # domain (row at 4.45..5.25)
    box(ax, 2.55, 4.45, 1.3, 0.8, "DataLoader", "CSV + columns", fs=8.6)
    box(ax, 3.95, 4.45, 1.6, 0.8, "DataCleaner", "clean · basket id", fs=8.6)
    box(ax, 6.55, 4.45, 1.75, 0.8, "BasketAnalytics", "stats · filters", fs=8.6)
    box(ax, 8.45, 4.45, 2.0, 0.8, "CoOccurrenceGraph", "lift · heap · BFS", fs=8.6)
    box(ax, 11.3, 4.9, 2.6, 0.5, "VisualisationService", fs=8.6)
    box(ax, 11.3, 4.3, 2.6, 0.5, "ReportExporter", fs=8.6)

    # data access + storage
    box(ax, 3.75, 2.6, 2.3, 0.8, "DatabaseManager", "schema · bulk load")
    box(ax, 7.1, 2.6, 2.7, 0.8, "BasketRepository", "search · CRUD · SQL")
    box(ax, 2.55, 0.85, 1.75, 0.75, "dataset CSV", "38,765 rows", ec=LINE, fs=9)
    box(ax, 5.25, 0.85, 2.3, 0.75, "basket.db", "SQLite · 4 tables", ec=LINE)
    box(ax, 11.3, 0.85, 2.6, 0.75, "outputs/", "charts · CSV/Excel · log", ec=LINE)

    # calls (blue)
    arrow(ax, (6.25, 8.2), (7.4, 7.5), color=BLUE)
    arrow(ax, (10.65, 8.2), (9.5, 7.5), color=BLUE)
    arrow(ax, (11.3, 7.12), (11.8, 7.12), color=BLUE, lw=1.0)
    for x_to in (4.75, 8.4, 12.6):
        arrow(ax, (8.45, 6.75), (x_to, 5.42), color=BLUE, lw=1.1)

    # data flow (orange)
    o = "#f47230"
    arrow(ax, (3.4, 1.6), (3.2, 4.45), "read", color=o, lw=1.7, text_offset=(-0.45, -0.1))
    arrow(ax, (3.85, 4.85), (3.95, 4.85), color=o, lw=1.7)
    arrow(ax, (4.75, 4.45), (4.75, 3.4), "clean df", color=o, lw=1.7, text_offset=(0.55, -0.15))
    arrow(ax, (5.1, 2.6), (5.9, 1.6), "INSERT", color=o, lw=1.7, text_offset=(-0.2, -0.15))
    arrow(ax, (7.0, 1.6), (7.9, 2.6), "SELECT", color=o, lw=1.7, text_offset=(0.3, -0.15))
    arrow(ax, (7.7, 3.4), (7.4, 4.45), "all_lines()", color=o, lw=1.7, text_offset=(-0.75, -0.15))
    arrow(ax, (8.3, 4.85), (8.45, 4.85), color=o, lw=1.7)
    arrow(ax, (12.6, 4.3), (12.6, 1.6), "PNG · CSV · XLSX", color=o, lw=1.7, text_offset=(0.0, -0.2))
    arrow(ax, (9.3, 3.4), (12.0, 4.3), "results", color=o, lw=1.2, ls="--", text_offset=(0.0, -0.05))

    ax.plot([13.2, 13.65], [0.25, 0.25], color=BLUE, lw=1.4)
    ax.text(13.75, 0.25, "calls", va="center", fontsize=8, color=MUTED)
    ax.plot([13.2, 13.65], [0.5, 0.5], color=o, lw=1.7)
    ax.text(13.75, 0.5, "data flow", va="center", fontsize=8, color=MUTED)
    return save(fig, "architecture")


# ========================================================== class diagram
def class_diagram() -> Path:
    fig, ax = canvas(18, 11.4)
    ax.text(0.1, 11.3, "UML class diagram (main classes, key attributes and methods)", fontsize=12.5,
            fontweight="bold", color=TEXT, va="top")

    def cls(x, y, w, name, attrs, methods, fs=8.0):
        sep = [("---", "", False)] if attrs and methods else []
        rows = [(a, "", False) for a in attrs] + sep + [(m, "", False) for m in methods]
        h = table_box(ax, x, y, w, name, rows, row_h=0.26, head_h=0.38, fs=fs, title_fs=9.6)
        return {"x": x, "y": y, "w": w, "h": h, "cx": x + w / 2, "bottom": y - h}

    # ---- row 1: presentation + application
    ui = cls(0.2, 10.7, 3.7, "UserInterface", ["- app: BasketApp", "- menu: list[(label, action)]"],
             ["+ run()", "+ ask_int() / ask_date() / ask_item()", "- _safe(action)   # error boundary"])
    dash = cls(4.3, 10.7, 3.6, "«module» dashboard.py", ["- app = get_app()   # cached"],
               ["8 tabs: overview, search,", "recommend, graph, chance test,", "CRUD, SQL, export"])
    app = cls(8.6, 10.7, 4.6, "BasketApp", ["+ config, log, db, repo, viz, exporter", "- _analytics, _graph  # lazy"],
              ["+ rebuild_from_csv(): CleaningReport", "+ invalidate()", "+ analytics, graph   «property»",
               "+ export_report(): Path"])
    cfg = cls(13.7, 10.7, 4.1, "AppConfig «dataclass»", ["+ paths, date_format", "+ duplicate_strategy, top_k"],
              ["+ from_file(path)  «classmethod»"])
    arrow(ax, (dash["x"] + dash["w"], 10.0), (app["x"], 10.0), "uses", color=BLUE)
    ax.add_patch(FancyArrowPatch((ui["cx"], ui["bottom"]), (app["x"] + 0.4, app["bottom"]), arrowstyle="-|>",
                                 mutation_scale=12, color=BLUE, lw=1.2, connectionstyle="arc3,rad=0.18"))
    ax.text(5.9, ui["bottom"] - 0.42, "uses", fontsize=8, color=MUTED, ha="center")
    arrow(ax, (app["x"] + app["w"], 10.0), (cfg["x"], 10.0), color=LINE)

    # ---- row 2: components owned by BasketApp (composition bus)
    y2, w2, gap = 7.05, 2.42, 0.13
    xs = [0.2 + i * (w2 + gap) for i in range(7)]
    comps = [
        cls(xs[0], y2, w2, "DatabaseManager", ["+ db_path"],
            ["+ session(read_only)", "  «contextmanager»", "+ create_schema(reset)", "+ load_cleaned_data(df)",
             "+ table_counts()"]),
        cls(xs[1], y2, w2, "BasketRepository", ["- db: DatabaseManager"],
            ["+ find_by_member()", "+ find_by_item()", "+ find_by_date_range()", "+ add_basket_item()",
             "+ update_quantity/item()", "+ delete_basket(_item)()", "+ summary_counts()", "+ run_select(sql)",
             "+ all_lines(): DataFrame"]),
        cls(xs[2], y2, w2, "BasketAnalytics", ["+ df: DataFrame"],
            ["+ overview()", "+ item_frequency()", "+ member_activity()", "+ activity_over_time()",
             "+ basket_size_", "    distribution()", "+ common_pairs(k)", "+ filter(**criteria)", "+ baskets()"]),
        cls(xs[3], y2, w2, "CoOccurrenceGraph", ["+ adjacency: dict[str,", "      dict[str, int]]",
                                                 "+ item_count, n_baskets"],
            ["+ build()        O(Σk²)", "+ relation(a, b)", "+ recommend()   O(d log k)", "+ most_connected()",
             "                 O(V log k)", "+ bfs()          O(V+E)"]),
        cls(xs[4], y2, w2, "VisualisationService", ["+ charts_dir"],
            ["+ top_items_bar()", "+ monthly_baskets_line()", "+ basket_size_bar()", "+ recommendation_",
             "    comparison()", "+ cooccurrence_network()", "+ permutation_test_chart()"]),
        cls(xs[5], y2, w2, "ReportExporter", ["+ exports_dir"], ["+ to_csv(df, name)", "+ to_excel(sheets, name)"]),
        cls(xs[6], y2, w2, "ActivityLogger", ["- _logger  # one per file"], ["+ info()", "+ warning()", "+ error()"]),
    ]
    bus_y = y2 + 0.42
    ax.plot([comps[0]["cx"], comps[-1]["cx"]], [bus_y, bus_y], color=BLUE, lw=1.1)
    ax.plot([app["cx"], app["cx"]], [app["bottom"], bus_y], color=BLUE, lw=1.1)
    ax.plot(app["cx"], app["bottom"] - 0.08, marker="D", color=BLUE, markersize=8)
    for c in comps:
        ax.plot([c["cx"], c["cx"]], [bus_y, y2], color=BLUE, lw=1.1)
    ax.text(app["cx"] + 0.15, bus_y + 0.12, "owns (composition)", fontsize=8, color=MUTED)

    # dependencies inside row 2 (adjacent boxes)
    db, repo, an, graph = comps[0], comps[1], comps[2], comps[3]
    arrow(ax, (repo["x"], 6.35), (db["x"] + db["w"], 6.35), color=LINE)
    arrow(ax, (an["x"] + an["w"], 6.35), (graph["x"], 6.35), color=LINE)

    # ---- row 3: helper classes created by others
    y3 = 2.75
    loader = cls(0.2, y3, 3.0, "DataLoader", ["+ required_columns"], ["+ load(path): DataFrame",
                                                                       "+ validate_columns(df)"])
    cleaner = cls(3.6, y3, 3.9, "DataCleaner", ["+ date_format, duplicate_strategy"],
                  ["+ clean(raw): DataFrame", "+ build_baskets(df)  «static»", "- _handle_duplicates() …"])
    report = cls(7.9, y3, 3.1, "CleaningReport «dataclass»", ["+ rows_in, rows_out", "+ exact_duplicate_rows",
                                                             "+ baskets …"], [])
    rel = cls(11.4, y3, 3.0, "Relation «dataclass»", ["+ item, related, count", "+ support, confidence, lift"], [])
    arrow(ax, (loader["x"] + loader["w"], 2.2), (cleaner["x"], 2.2), "raw df", color=LINE)
    arrow(ax, (cleaner["x"] + cleaner["w"], 2.2), (report["x"], 2.2), "creates", color=LINE)
    arrow(ax, (graph["cx"], graph["bottom"]), (rel["cx"], y3), "returns", color=LINE, text_offset=(0.5, 0))
    ax.text(0.2, 3.1, "Used by BasketApp.rebuild_from_csv():  DataLoader → DataCleaner → "
            "DatabaseManager.load_cleaned_data()", fontsize=8.5, color=TEXT)

    ax.text(14.8, 2.75, "Module functions\n(algorithm_service):", fontsize=8.5, color=TEXT, va="top",
            fontweight="bold")
    ax.text(14.8, 2.25, "strong_pair_stats()\npermutation_baseline()\nempirical_p_value()", fontsize=8.3,
            color=TEXT, va="top", family="DejaVu Sans Mono", linespacing=1.5)
    ax.text(0.2, 0.25, "◆ composition: BasketApp creates and owns the component     → dependency / uses     "
            "+ public   - private     O(·) = time complexity", fontsize=8.3, color=MUTED)
    return save(fig, "class_diagram")


# ============================================== data structure illustration
def data_structure() -> Path:
    from basket_system.algorithm_service import CoOccurrenceGraph

    baskets = [["milk", "bread"], ["milk", "bread", "jam"], ["milk", "soda"], ["jam", "tea"]]
    g = CoOccurrenceGraph().build(baskets)

    fig, ax = canvas(15, 5.6)
    ax.text(0.1, 5.5, "Co-occurrence graph: from baskets to weighted adjacency map (toy example, 4 baskets)",
            fontsize=12.5, fontweight="bold", color=TEXT, va="top")
    # 1. baskets
    ax.text(0.3, 4.7, "① Baskets (sets of items)", fontsize=10, fontweight="bold", color=TEXT)
    for i, b in enumerate(baskets):
        ax.text(0.4, 4.2 - i * 0.5, f"B{i + 1} = {{{', '.join(b)}}}", fontsize=9.5, family="DejaVu Sans Mono")
    ax.text(0.4, 1.95, "every pair inside a basket\nadds 1 to that edge's weight\n"
            "cost: k(k−1)/2 pair updates\nper basket of size k → O(Σk²)", fontsize=8.5, color=MUTED, va="top")

    # 2. graph
    ax.text(4.6, 4.7, "② Weighted undirected graph", fontsize=10, fontweight="bold", color=TEXT)
    pos = {"milk": (5.6, 3.6), "bread": (7.6, 3.9), "jam": (7.4, 2.2), "soda": (5.2, 1.7), "tea": (8.9, 1.2)}
    for a, nbrs in g.adjacency.items():
        for b, wgt in nbrs.items():
            if a < b:
                (x1, y1), (x2, y2) = pos[a], pos[b]
                ax.plot([x1, x2], [y1, y2], color="#9cbfe8", lw=1.5 + 2 * (wgt - 1))
                ax.text((x1 + x2) / 2, (y1 + y2) / 2, str(wgt), fontsize=9, color=TEXT, ha="center", va="center",
                        bbox=dict(boxstyle="circle,pad=0.2", fc="white", ec="#9cbfe8"))
    for n, (x, y) in pos.items():
        ax.add_patch(plt.Circle((x, y), 0.08 + 0.07 * g.item_count[n], color=BLUE, zorder=3))
        ax.text(x, y + 0.42, f"{n} ({g.item_count[n]})", ha="center", fontsize=9, color=TEXT, zorder=4)
    ax.text(4.6, 0.55, "node = item (baskets containing it)   edge label = baskets with both items",
            fontsize=8.3, color=MUTED)

    # 3. adjacency map + lift
    ax.text(10.0, 4.7, "③ Stored as adjacency map (dict of dicts)", fontsize=10, fontweight="bold", color=TEXT)
    lines = ["adjacency = {"]
    for a in sorted(g.adjacency):
        inner = ", ".join(f"'{b}': {w}" for b, w in sorted(g.adjacency[a].items()))
        lines.append(f"  '{a}': {{{inner}}},")
    lines.append("}")
    ax.text(10.1, 4.35, "\n".join(lines), fontsize=8.3, family="DejaVu Sans Mono", va="top", color=TEXT,
            bbox=dict(boxstyle="round,pad=0.4", fc=BLUE_BG, ec="none"))
    r = g.relation("milk", "bread")
    ax.text(10.1, 1.75,
            "neighbours(item): O(degree)    stored both directions\n\n"
            f"lift(milk, bread) = P(milk ∧ bread) / (P(milk)·P(bread))\n"
            f"                  = (2/4) / ((3/4)·(2/4)) = {r.lift:.2f}\n"
            "lift > 1 → bought together more often than chance",
            fontsize=8.5, family="DejaVu Sans Mono", va="top", color=TEXT)
    return save(fig, "data_structure")


if __name__ == "__main__":
    for fn in (er_diagram, architecture, class_diagram, data_structure):
        print(fn())
