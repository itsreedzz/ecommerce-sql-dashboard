import contextlib
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

# ---------------------------------------------------------------------------
# Page Config & Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Olist E-Commerce SQL Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_PATH = Path(__file__).resolve().parent / "data" / "processed" / "ecommerce.db"

ACCENT = "#ff3b3b"
ACCENT_SOFT = "#ff6b6b"
EMERALD = "#10b981"
AMBER = "#f59e0b"
SKY = "#38bdf8"
SLATE = "#64748b"
GRID_COLOR = "rgba(148, 163, 184, 0.14)"
TEXT_MUTED = "#8b949e"

DELAY_ORDER = [
    "Early (>7 days)",
    "Early (1-7 days)",
    "On Time (0 days)",
    "Late 1-3 days",
    "Late 4-7 days",
    "Late 8-14 days",
    "Late 15+ days",
]

REPEAT_GAP_ORDER = [
    "0 days (Same-Day)",
    "1-30 days",
    "31-90 days",
    "91-180 days",
    "180+ days",
]

SEGMENT_ORDER = [
    "Champions",
    "Loyal Repeaters",
    "At-Risk Repeaters",
    "Recent High-Value (1x)",
    "Recent Standard (1x)",
    "Mid-Recency (1x)",
    "Dormant / Lost (1x)",
]

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
    }
    div[data-testid="stMetric"] {
        background-color: #161b22;
        border: 1px solid #30363d;
        border-radius: 12px;
        padding: 14px 16px;
    }
    div[data-testid="stMetricLabel"] {
        color: #8b949e;
        font-size: 0.85rem;
    }
    div[data-testid="stMetricValue"] {
        color: #e6edf3;
        font-weight: 700;
        font-size: 1.7rem;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 8px;
        border-bottom: 1px solid #30363d;
        padding-bottom: 4px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px 8px 0 0;
        padding: 8px 16px;
        font-weight: 600;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def style_fig(fig: go.Figure, height: int = 380, title: str | None = None) -> go.Figure:
    layout_kwargs: dict = dict(
        template="plotly_dark",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#e6edf3", size=12),
        margin=dict(l=20, r=28, t=88 if title else 36, b=36),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="left",
            x=0.0,
        ),
    )
    if title:
        layout_kwargs["title"] = dict(
            text=title,
            font=dict(size=15, color="#e6edf3"),
            x=0.0,
            xanchor="left",
            y=0.97,
            yanchor="top",
        )
    fig.update_layout(**layout_kwargs)
    fig.update_xaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
    fig.update_yaxes(gridcolor=GRID_COLOR, zerolinecolor=GRID_COLOR)
    return fig


def fmt_brl(value: float) -> str:
    if value >= 1_000_000:
        return f"R$ {value / 1_000_000:,.2f}M"
    return f"R$ {value:,.2f}"


# ---------------------------------------------------------------------------
# Database Helpers & Cached SQL Queries
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def get_schema_meta(db_path_str: str) -> dict:
    with contextlib.closing(sqlite3.connect(db_path_str)) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        ]
        cols_by_table = {
            tbl: [row[1] for row in conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()]
            for tbl in tables
        }

    cust_cols = cols_by_table.get("customers", [])
    item_cols = cols_by_table.get("order_items", [])

    # Detect products & optional English category translation table
    products_tbl = "products" if "products" in cols_by_table else None
    product_cols = cols_by_table.get(products_tbl, []) if products_tbl else []
    product_cat_col = next(
        (
            c
            for c in (
                "product_category_name_english",
                "category_english",
                "category_name_english",
                "product_category_name",
                "category",
            )
            if c in product_cols
        ),
        None,
    )

    trans_tbl = next(
        (
            t
            for t in ("product_category_name_translation", "category_translation")
            if t in cols_by_table
        ),
        None,
    )
    trans_cols = cols_by_table.get(trans_tbl, []) if trans_tbl else []
    trans_pt_col = "product_category_name" if "product_category_name" in trans_cols else None
    trans_en_col = (
        "product_category_name_english"
        if "product_category_name_english" in trans_cols
        else None
    )

    # Detect payments table
    pay_tbl = next(
        (t for t in ("order_payments", "payments") if t in cols_by_table),
        None,
    )
    pay_cols = cols_by_table.get(pay_tbl, []) if pay_tbl else []

    return {
        "unique_customer_col": (
            "customer_unique_id" if "customer_unique_id" in cust_cols else "customer_id"
        ),
        "has_unique_customer_id": "customer_unique_id" in cust_cols,
        "has_freight": "freight_value" in item_cols,
        "has_product_id": "product_id" in item_cols,
        "products_tbl": products_tbl,
        "product_cat_col": product_cat_col,
        "trans_tbl": trans_tbl,
        "trans_pt_col": trans_pt_col,
        "trans_en_col": trans_en_col,
        "pay_tbl": pay_tbl,
        "has_pay_type": "payment_type" in pay_cols,
        "has_pay_value": "payment_value" in pay_cols,
        "has_pay_installments": "payment_installments" in pay_cols,
    }


@st.cache_data(show_spinner="Loading order dataset from SQLite...")
def load_order_fact(
    db_path_str: str, unique_customer_col: str, has_freight: bool
) -> pd.DataFrame:
    freight_expr = "SUM(oi.freight_value)" if has_freight else "0.0"
    query = f"""
        WITH item_agg AS (
            SELECT
                oi.order_id,
                SUM(oi.price) AS item_revenue,
                {freight_expr} AS freight_revenue,
                COUNT(*) AS item_count,
                COUNT(DISTINCT oi.seller_id) AS seller_count
            FROM order_items oi
            GROUP BY oi.order_id
        ),
        latest_review AS (
            SELECT order_id, review_score, has_comment
            FROM (
                SELECT
                    order_id,
                    review_score,
                    has_comment,
                    ROW_NUMBER() OVER (
                        PARTITION BY order_id
                        ORDER BY
                            review_creation_date DESC,
                            review_answer_timestamp DESC,
                            review_id DESC
                    ) AS rn
                FROM order_reviews
            )
            WHERE rn = 1
        )
        SELECT
            o.order_id,
            c.{unique_customer_col} AS customer_uid,
            c.customer_state,
            strftime('%Y-%m', o.order_purchase_timestamp) AS order_month,
            DATE(o.order_purchase_timestamp) AS order_date,
            COALESCE(ia.item_revenue, 0.0) AS item_revenue,
            COALESCE(ia.freight_revenue, 0.0) AS freight_revenue,
            COALESCE(ia.item_count, 0) AS item_count,
            COALESCE(ia.seller_count, 0) AS seller_count,
            r.review_score,
            r.has_comment,
            CASE
                WHEN o.order_approved_at IS NOT NULL
                THEN (JULIANDAY(o.order_approved_at) - JULIANDAY(o.order_purchase_timestamp)) * 24.0
            END AS approval_hours,
            CASE
                WHEN o.order_approved_at IS NOT NULL
                 AND o.order_delivered_carrier_date IS NOT NULL
                THEN JULIANDAY(o.order_delivered_carrier_date) - JULIANDAY(o.order_approved_at)
            END AS seller_handoff_days,
            CASE
                WHEN o.order_delivered_carrier_date IS NOT NULL
                 AND o.order_delivered_customer_date IS NOT NULL
                THEN JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_delivered_carrier_date)
            END AS carrier_transit_days,
            CASE
                WHEN o.order_delivered_customer_date IS NOT NULL
                THEN JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)
            END AS total_delivery_days,
            CASE
                WHEN o.order_estimated_delivery_date IS NOT NULL
                THEN JULIANDAY(DATE(o.order_estimated_delivery_date)) - JULIANDAY(DATE(o.order_purchase_timestamp))
            END AS estimated_days,
            CASE
                WHEN o.order_delivered_customer_date IS NOT NULL
                 AND o.order_estimated_delivery_date IS NOT NULL
                THEN CAST(
                    ROUND(
                        JULIANDAY(DATE(o.order_delivered_customer_date))
                        - JULIANDAY(DATE(o.order_estimated_delivery_date)),
                        0
                    ) AS INTEGER
                )
            END AS delay_days
        FROM orders o
        JOIN customers c ON o.customer_id = c.customer_id
        LEFT JOIN item_agg ia ON o.order_id = ia.order_id
        LEFT JOIN latest_review r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered'
    """
    with contextlib.closing(sqlite3.connect(db_path_str)) as conn:
        df = pd.read_sql_query(query, conn)

    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce")
    df["customer_uid"] = df["customer_uid"].astype(str)
    return df


def _build_filter_clause(
    start_month: str, end_month: str, states: tuple[str, ...]
) -> tuple[str, list]:
    clause = " AND strftime('%Y-%m', o.order_purchase_timestamp) BETWEEN ? AND ?"
    params: list = [start_month, end_month]
    if states:
        placeholders = ",".join("?" for _ in states)
        clause += f" AND c.customer_state IN ({placeholders})"
        params.extend(states)
    return clause, params


@st.cache_data(show_spinner=False)
def load_route_summary(
    db_path_str: str, start_month: str, end_month: str, states: tuple[str, ...]
) -> pd.DataFrame:
    filter_sql, params = _build_filter_clause(start_month, end_month, states)
    query = f"""
        WITH order_seller AS (
            SELECT DISTINCT oi.order_id, oi.seller_id
            FROM order_items oi
        ),
        latest_review AS (
            SELECT order_id, review_score
            FROM (
                SELECT
                    order_id,
                    review_score,
                    ROW_NUMBER() OVER (
                        PARTITION BY order_id
                        ORDER BY
                            review_creation_date DESC,
                            review_answer_timestamp DESC,
                            review_id DESC
                    ) AS rn
                FROM order_reviews
            )
            WHERE rn = 1
        )
        SELECT
            CASE
                WHEN s.seller_state = c.customer_state THEN 'Same State (Local)'
                ELSE 'Cross State'
            END AS route_type,
            COUNT(*) AS order_seller_pairs,
            ROUND(AVG(JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)), 2) AS avg_delivery_days,
            ROUND(
                100.0 * SUM(
                    CASE
                        WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date)
                        THEN 1 ELSE 0
                    END
                ) / NULLIF(COUNT(*), 0),
                2
            ) AS late_rate_pct,
            ROUND(AVG(r.review_score), 2) AS avg_review_score
        FROM order_seller os
        JOIN orders o ON os.order_id = o.order_id
        JOIN customers c ON o.customer_id = c.customer_id
        JOIN sellers s ON os.seller_id = s.seller_id
        LEFT JOIN latest_review r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
          AND o.order_estimated_delivery_date IS NOT NULL
          {filter_sql}
        GROUP BY route_type
    """
    with contextlib.closing(sqlite3.connect(db_path_str)) as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        df["pct_pairs"] = (df["order_seller_pairs"] / df["order_seller_pairs"].sum() * 100).round(2)
    return df


@st.cache_data(show_spinner=False)
def load_seller_summary(
    db_path_str: str, start_month: str, end_month: str, states: tuple[str, ...]
) -> pd.DataFrame:
    filter_sql, params = _build_filter_clause(start_month, end_month, states)
    query = f"""
        WITH order_seller AS (
            SELECT
                oi.order_id,
                oi.seller_id,
                SUM(oi.price) AS seller_order_revenue
            FROM order_items oi
            GROUP BY oi.order_id, oi.seller_id
        ),
        latest_review AS (
            SELECT order_id, review_score
            FROM (
                SELECT
                    order_id,
                    review_score,
                    ROW_NUMBER() OVER (
                        PARTITION BY order_id
                        ORDER BY
                            review_creation_date DESC,
                            review_answer_timestamp DESC,
                            review_id DESC
                    ) AS rn
                FROM order_reviews
            )
            WHERE rn = 1
        )
        SELECT
            os.seller_id,
            s.seller_state,
            COUNT(*) AS delivered_orders,
            ROUND(SUM(os.seller_order_revenue), 2) AS item_revenue,
            ROUND(AVG(JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)), 2) AS avg_delivery_days,
            ROUND(
                100.0 * SUM(
                    CASE
                        WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date)
                        THEN 1 ELSE 0
                    END
                ) / NULLIF(COUNT(*), 0),
                2
            ) AS late_rate_pct,
            ROUND(AVG(r.review_score), 2) AS avg_review_score
        FROM order_seller os
        JOIN orders o ON os.order_id = o.order_id
        JOIN customers c ON o.customer_id = c.customer_id
        JOIN sellers s ON os.seller_id = s.seller_id
        LEFT JOIN latest_review r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
          AND o.order_estimated_delivery_date IS NOT NULL
          {filter_sql}
        GROUP BY os.seller_id, s.seller_state
    """
    with contextlib.closing(sqlite3.connect(db_path_str)) as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        df["seller_label"] = "Seller " + df["seller_id"].astype(str)
    return df


@st.cache_data(show_spinner=False)
def load_category_summary(
    db_path_str: str,
    start_month: str,
    end_month: str,
    states: tuple[str, ...],
    schema: dict,
) -> pd.DataFrame:
    if not (schema["has_product_id"] and schema["products_tbl"] and schema["product_cat_col"]):
        return pd.DataFrame()

    p_tbl = schema["products_tbl"]
    p_cat = schema["product_cat_col"]
    use_trans = (
        p_cat == "product_category_name"
        and schema["trans_tbl"]
        and schema["trans_pt_col"]
        and schema["trans_en_col"]
    )
    if use_trans:
        t_tbl = schema["trans_tbl"]
        t_pt = schema["trans_pt_col"]
        t_en = schema["trans_en_col"]
        cat_join = f'LEFT JOIN "{t_tbl}" t ON p."{p_cat}" = t."{t_pt}"'
        cat_expr = f'COALESCE(t."{t_en}", p."{p_cat}", \'uncategorized\')'
    else:
        cat_join = ""
        cat_expr = f'COALESCE(p."{p_cat}", \'uncategorized\')'

    filter_sql, params = _build_filter_clause(start_month, end_month, states)
    query = f"""
        WITH latest_review AS (
            SELECT order_id, review_score
            FROM (
                SELECT
                    order_id,
                    review_score,
                    ROW_NUMBER() OVER (
                        PARTITION BY order_id
                        ORDER BY
                            review_creation_date DESC,
                            review_answer_timestamp DESC,
                            review_id DESC
                    ) AS rn
                FROM order_reviews
            )
            WHERE rn = 1
        ),
        item_enriched AS (
            SELECT
                oi.order_id,
                oi.price,
                {cat_expr} AS category
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            JOIN customers c ON o.customer_id = c.customer_id
            LEFT JOIN "{p_tbl}" p ON oi.product_id = p.product_id
            {cat_join}
            WHERE o.order_status = 'delivered'
              {filter_sql}
        ),
        order_cat_reviews AS (
            SELECT
                ie.category,
                AVG(r.review_score) AS avg_review_score
            FROM (SELECT DISTINCT order_id, category FROM item_enriched) ie
            LEFT JOIN latest_review r ON ie.order_id = r.order_id
            GROUP BY ie.category
        )
        SELECT
            ie.category,
            COUNT(DISTINCT ie.order_id) AS orders,
            COUNT(*) AS units_sold,
            ROUND(SUM(ie.price), 2) AS item_revenue,
            ROUND(AVG(ie.price), 2) AS avg_item_price,
            ROUND(ocr.avg_review_score, 2) AS avg_review_score
        FROM item_enriched ie
        LEFT JOIN order_cat_reviews ocr ON ie.category = ocr.category
        GROUP BY ie.category, ocr.avg_review_score
        ORDER BY item_revenue DESC
    """
    with contextlib.closing(sqlite3.connect(db_path_str)) as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        df["category_label"] = df["category"].astype(str).str.replace("_", " ").str.title()
    return df


@st.cache_data(show_spinner=False)
def load_payment_summary(
    db_path_str: str,
    start_month: str,
    end_month: str,
    states: tuple[str, ...],
    schema: dict,
) -> pd.DataFrame:
    if not (schema["pay_tbl"] and schema["has_pay_type"] and schema["has_pay_value"]):
        return pd.DataFrame()

    pay_tbl = schema["pay_tbl"]
    inst_expr = (
        "ROUND(AVG(p.payment_installments), 2)"
        if schema["has_pay_installments"]
        else "NULL"
    )
    filter_sql, params = _build_filter_clause(start_month, end_month, states)
    query = f"""
        SELECT
            p.payment_type,
            COUNT(DISTINCT p.order_id) AS orders,
            ROUND(SUM(p.payment_value), 2) AS total_payment_value,
            {inst_expr} AS avg_installments
        FROM "{pay_tbl}" p
        JOIN orders o ON p.order_id = o.order_id
        JOIN customers c ON o.customer_id = c.customer_id
        WHERE o.order_status = 'delivered'
          {filter_sql}
        GROUP BY p.payment_type
        ORDER BY total_payment_value DESC
    """
    with contextlib.closing(sqlite3.connect(db_path_str)) as conn:
        df = pd.read_sql_query(query, conn, params=params)
    if not df.empty:
        total = df["total_payment_value"].sum()
        df["pct_value"] = (df["total_payment_value"] / total * 100).round(2) if total else 0.0
        df["payment_label"] = df["payment_type"].astype(str).str.replace("_", " ").str.title()
    return df


# ---------------------------------------------------------------------------
# Guard: Verify SQLite DB Exists
# ---------------------------------------------------------------------------
if not DB_PATH.exists():
    st.error(
        f"Database tidak ditemukan di `{DB_PATH}`. "
        "Pastikan `scripts/load_to_sqlite.py` sudah dijalankan terlebih dahulu."
    )
    st.stop()

schema = get_schema_meta(str(DB_PATH))
orders_df = load_order_fact(
    str(DB_PATH),
    schema["unique_customer_col"],
    schema["has_freight"],
)

all_months = sorted(orders_df["order_month"].dropna().unique().tolist())
all_states = sorted(orders_df["customer_state"].dropna().unique().tolist())

# ---------------------------------------------------------------------------
# Sidebar Filters
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown("### 🎛️ Filter Dashboard")
    start_month, end_month = st.select_slider(
        "Rentang Bulan Order",
        options=all_months,
        value=(all_months[0], all_months[-1]),
    )
    selected_states = st.multiselect(
        "Customer State (kosong = semua)",
        options=all_states,
        default=[],
        placeholder="Semua state (BR)",
    )
    hide_sparse_2016 = st.checkbox(
        "Sembunyikan bulan 2016 yang tipis di grafik tren & cohort",
        value=True,
    )
    st.divider()
    st.caption(
        "Sumber: `data/processed/ecommerce.db`  \n"
        "Cakupan: **Delivered orders** saja; 1 ulasan terbaru per order "
        "(bebas duplikasi review & fan-out)."
    )

states_tuple = tuple(sorted(selected_states))
mask = orders_df["order_month"].between(start_month, end_month)
if states_tuple:
    mask &= orders_df["customer_state"].isin(states_tuple)

fdf = orders_df.loc[mask].copy()

if fdf.empty:
    st.warning("Tidak ada order delivered yang cocok dengan filter yang dipilih.")
    st.stop()

eval_df = fdf.dropna(subset=["delay_days"]).copy()
eval_df["delay_days_int"] = eval_df["delay_days"].astype(int)
reviewed_df = fdf.dropna(subset=["review_score"]).copy()

# ---------------------------------------------------------------------------
# Header
# ---------------------------------------------------------------------------
st.title("Olist E-Commerce SQL Analytics Dashboard")
st.caption(
    f"Periode aktif: **{start_month}** s.d. **{end_month}** · "
    f"State: **{', '.join(states_tuple) if states_tuple else 'Seluruh Brasil (27 state)'}** · "
    f"Delivered Orders: **{len(fdf):,}**"
)

tab_exec, tab_prod, tab_rfm, tab_sla = st.tabs(
    [
        "1. Executive Overview",
        "2. Products & Sellers",
        "3. RFM & Cohort Retention",
        "4. Delivery SLA & Reviews",
    ]
)

# ---------------------------------------------------------------------------
# TAB 1: Executive Overview
# ---------------------------------------------------------------------------
with tab_exec:
    total_revenue = fdf["item_revenue"].sum()
    delivered_orders = len(fdf)
    unique_customers = fdf["customer_uid"].nunique()
    orders_with_items = int((fdf["item_revenue"] > 0).sum())
    aov = total_revenue / orders_with_items if orders_with_items else 0.0
    on_time_rate = (
        (eval_df["delay_days_int"] <= 0).mean() * 100 if not eval_df.empty else np.nan
    )
    avg_review = reviewed_df["review_score"].mean() if not reviewed_df.empty else np.nan

    c1, c2, c3 = st.columns(3)
    c1.metric("Total Item Revenue", fmt_brl(total_revenue), help="Total harga item (di luar ongkir).")
    c2.metric("Delivered Orders", f"{delivered_orders:,}")
    c3.metric("Unique Customers", f"{unique_customers:,}")

    c4, c5, c6 = st.columns(3)
    c4.metric("Avg Order Value (Item)", fmt_brl(aov))
    c5.metric(
        "On-Time Delivery Rate",
        f"{on_time_rate:.2f}%" if pd.notna(on_time_rate) else "—",
        help="Perbandingan DATE(delivered) <= DATE(estimated).",
    )
    c6.metric(
        "Avg Review Score",
        f"{avg_review:.2f} / 5.00" if pd.notna(avg_review) else "—",
        help=f"Berdasarkan {len(reviewed_df):,} ulasan terbaru per order.",
    )

    trend_src = fdf.loc[fdf["order_month"] >= "2017-01"] if hide_sparse_2016 else fdf
    monthly_kpi = (
        trend_src.groupby("order_month", as_index=False)
        .agg(
            delivered_orders=("order_id", "count"),
            item_revenue=("item_revenue", "sum"),
        )
        .sort_values("order_month")
    )

    if not monthly_kpi.empty:
        fig_rev = make_subplots(specs=[[{"secondary_y": True}]])
        fig_rev.add_trace(
            go.Bar(
                x=monthly_kpi["order_month"],
                y=monthly_kpi["item_revenue"],
                name="Item Revenue (R$)",
                marker_color=ACCENT,
                opacity=0.88,
                hovertemplate="%{x}<br>Revenue: R$ %{y:,.2f}<extra></extra>",
            ),
            secondary_y=False,
        )
        fig_rev.add_trace(
            go.Scatter(
                x=monthly_kpi["order_month"],
                y=monthly_kpi["delivered_orders"],
                name="Delivered Orders",
                mode="lines+markers",
                line=dict(color=SKY, width=2.5),
                marker=dict(size=6),
                hovertemplate="%{x}<br>Orders: %{y:,}<extra></extra>",
            ),
            secondary_y=True,
        )
        style_fig(fig_rev, height=400, title="Tren Bulanan Item Revenue & Delivered Orders")
        fig_rev.update_xaxes(type="category")
        fig_rev.update_yaxes(title_text="Item Revenue (R$)", rangemode="tozero", secondary_y=False)
        fig_rev.update_yaxes(title_text="Delivered Orders", rangemode="tozero", secondary_y=True, showgrid=False)
        st.plotly_chart(fig_rev, width="stretch")

    col_left, col_right = st.columns([1.2, 1])

    with col_left:
        state_rev = (
            fdf.groupby("customer_state", as_index=False)
            .agg(item_revenue=("item_revenue", "sum"), orders=("order_id", "count"))
            .sort_values("item_revenue", ascending=False)
            .head(10)
            .sort_values("item_revenue", ascending=True)
        )
        fig_state = go.Figure(
            go.Bar(
                x=state_rev["item_revenue"],
                y=state_rev["customer_state"],
                orientation="h",
                marker_color=ACCENT,
                text=state_rev["item_revenue"].map(fmt_brl),
                textposition="outside",
                customdata=state_rev["orders"],
                hovertemplate="%{y}<br>Revenue: R$ %{x:,.2f}<br>Orders: %{customdata:,}<extra></extra>",
            )
        )
        style_fig(fig_state, height=380, title="Top 10 Customer States by Item Revenue")
        fig_state.update_traces(cliponaxis=False)
        fig_state.update_xaxes(
            title_text="Item Revenue (R$)",
            range=[0, float(state_rev["item_revenue"].max()) * 1.24],
        )
        st.plotly_chart(fig_state, width="stretch")

    with col_right:
        pay_df = load_payment_summary(str(DB_PATH), start_month, end_month, states_tuple, schema)
        if not pay_df.empty:
            fig_pay = px.pie(
                pay_df,
                values="total_payment_value",
                names="payment_label",
                hole=0.52,
                color_discrete_sequence=[ACCENT, SKY, EMERALD, AMBER, SLATE],
            )
            fig_pay.update_traces(
                textposition="inside",
                textinfo="percent+label",
                hovertemplate="%{label}<br>Total: R$ %{value:,.2f} (%{percent})<extra></extra>",
            )
            fig_pay.update_layout(
                legend=dict(orientation="h", yanchor="top", y=-0.06, xanchor="center", x=0.5),
                margin=dict(l=20, r=20, t=58, b=56),
            )
            style_fig(fig_pay, height=380, title="Share Nilai Pembayaran per Metode")
            st.plotly_chart(fig_pay, width="stretch")
        else:
            st.info(
                "Tabel metode pembayaran tidak terdeteksi otomatis. "
                "Kirim daftar kolom `order_payments` untuk mengaktifkan grafik ini."
            )

# ---------------------------------------------------------------------------
# TAB 2: Products & Sellers
# ---------------------------------------------------------------------------
with tab_prod:
    cat_df = load_category_summary(str(DB_PATH), start_month, end_month, states_tuple, schema)
    seller_df = load_seller_summary(str(DB_PATH), start_month, end_month, states_tuple)

    if not cat_df.empty:
        top_n_cat = st.slider("Jumlah Top Kategori", min_value=5, max_value=25, value=15, step=5)
        cat_plot = cat_df.head(top_n_cat).sort_values("item_revenue", ascending=True)
        fig_cat = go.Figure(
            go.Bar(
                x=cat_plot["item_revenue"],
                y=cat_plot["category_label"],
                orientation="h",
                marker=dict(
                    color=cat_plot["avg_review_score"],
                    colorscale=[[0.0, ACCENT], [0.5, AMBER], [1.0, EMERALD]],
                    cmin=3.5,
                    cmax=4.6,
                    colorbar=dict(title="Avg Score"),
                ),
                customdata=np.stack(
                    [cat_plot["orders"], cat_plot["units_sold"], cat_plot["avg_review_score"].fillna(0)],
                    axis=-1,
                ),
                hovertemplate=(
                    "<b>%{y}</b><br>Revenue: R$ %{x:,.2f}<br>"
                    "Orders: %{customdata[0]:,} | Units: %{customdata[1]:,}<br>"
                    "Avg Review: %{customdata[2]:.2f}<extra></extra>"
                ),
            )
        )
        style_fig(fig_cat, height=max(380, top_n_cat * 26), title=f"Top {top_n_cat} Product Categories by Item Revenue")
        fig_cat.update_xaxes(title_text="Item Revenue (R$)")
        st.plotly_chart(fig_cat, width="stretch")
    else:
        st.info(
            "Tabel `products` atau kolom kategori tidak terdeteksi otomatis. "
            "Cek skema database dengan perintah `PRAGMA` agar grafik kategori aktif."
        )

    st.divider()
    st.subheader("Seller Delivery Risk Matrix")

    if not seller_df.empty:
        max_orders = int(seller_df["delivered_orders"].max())
        min_orders_default = min(100, max(10, max_orders))
        min_orders = st.slider(
            "Minimum Delivered Orders per Seller",
            min_value=10,
            max_value=max(200, min(500, max_orders)),
            value=min_orders_default,
            step=10,
        )
        s_filt = seller_df.loc[seller_df["delivered_orders"] >= min_orders].copy()

        sc1, sc2, sc3 = st.columns(3)
        total_seller_rev = seller_df["item_revenue"].sum()
        top10_n = max(1, int(len(seller_df) * 0.10))
        top10_share = (
            seller_df.nlargest(top10_n, "item_revenue")["item_revenue"].sum()
            / total_seller_rev
            * 100
            if total_seller_rev
            else 0.0
        )
        sc1.metric("Active Sellers", f"{len(seller_df):,}")
        sc2.metric("Top 10% Seller Share", f"{top10_share:.1f}%", help="Porsi item revenue dari 10% seller teratas.")
        sc3.metric(f"Sellers (≥ {min_orders} orders)", f"{len(s_filt):,}")

        if not s_filt.empty:
            fig_s = px.scatter(
                s_filt,
                x="delivered_orders",
                y="late_rate_pct",
                size="item_revenue",
                color="avg_review_score",
                color_continuous_scale=[[0.0, ACCENT], [0.55, AMBER], [1.0, EMERALD]],
                range_color=[2.2, 4.7],
                hover_name="seller_label",
                hover_data={
                    "seller_state": True,
                    "delivered_orders": ":,",
                    "item_revenue": ":,.2f",
                    "avg_delivery_days": ":.2f",
                    "late_rate_pct": ":.2f",
                    "avg_review_score": ":.2f",
                },
                size_max=40,
                labels={"avg_review_score": "Avg Score"},
            )
            style_fig(
                fig_s,
                height=420,
                title=f"Seller Volume vs Late Rate (min. {min_orders} orders; ukuran = revenue)",
            )
            fig_s.update_xaxes(title_text="Delivered Orders")
            fig_s.update_yaxes(title_text="Late Delivery Rate (%)")
            st.plotly_chart(fig_s, width="stretch")

            st.caption("Top 15 Seller dengan Late Rate Tertinggi (sesuai batas minimum order di atas)")
            risk_table = (
                s_filt.sort_values(
                    ["late_rate_pct", "delivered_orders", "item_revenue", "seller_id"],
                    ascending=[False, False, False, True],
                )
                .head(15)[
                    [
                        "seller_label",
                        "seller_state",
                        "delivered_orders",
                        "item_revenue",
                        "avg_delivery_days",
                        "late_rate_pct",
                        "avg_review_score",
                    ]
                ]
            )
            st.dataframe(
                risk_table,
                width="stretch",
                hide_index=True,
                column_config={
                    "seller_label": "Seller",
                    "seller_state": "State",
                    "delivered_orders": st.column_config.NumberColumn("Orders", format="%d"),
                    "item_revenue": st.column_config.NumberColumn("Item Revenue", format="R$ %.2f"),
                    "avg_delivery_days": st.column_config.NumberColumn("Avg Days", format="%.2f"),
                    "late_rate_pct": st.column_config.NumberColumn("Late Rate", format="%.2f%%"),
                    "avg_review_score": st.column_config.NumberColumn("Avg Score", format="%.2f"),
                },
            )
        else:
            st.info("Tidak ada seller yang memenuhi batas minimum order tersebut pada filter saat ini.")

# ---------------------------------------------------------------------------
# TAB 3: RFM & Cohort Retention
# ---------------------------------------------------------------------------
with tab_rfm:
    if not schema["has_unique_customer_id"]:
        st.warning(
            "Kolom `customer_unique_id` tidak ditemukan di tabel `customers` — "
            "perhitungan repeat sementara memakai `customer_id`."
        )

    snapshot_date = fdf["order_date"].max() + pd.Timedelta(days=1)
    rfm = (
        fdf.groupby("customer_uid", as_index=False)
        .agg(
            last_purchase=("order_date", "max"),
            first_purchase=("order_date", "min"),
            frequency=("order_id", "nunique"),
            monetary=("item_revenue", "sum"),
        )
    )
    rfm["recency"] = (snapshot_date - rfm["last_purchase"]).dt.days
    rfm["span_days"] = (rfm["last_purchase"] - rfm["first_purchase"]).dt.days

    n_cust = len(rfm)
    repeat_mask = rfm["frequency"] >= 2
    n_repeat = int(repeat_mask.sum())
    n_same_day = int((repeat_mask & (rfm["span_days"] == 0)).sum())
    n_cross_day = int((repeat_mask & (rfm["span_days"] > 0)).sum())
    pct_same_day = (n_same_day / n_repeat * 100) if n_repeat else 0.0

    r1, r2, r3, r4 = st.columns(4)
    r1.metric("Unique Customers", f"{n_cust:,}")
    r2.metric(
        "Repeat Customers",
        f"{n_repeat:,}",
        delta=f"{n_repeat / n_cust * 100:.2f}% total" if n_cust else None,
        delta_color="off",
    )
    r3.metric(
        "Same-Day Only",
        f"{n_same_day:,}",
        delta=f"{pct_same_day:.2f}% repeat" if n_repeat else None,
        delta_color="off",
        help="Seluruh order pelanggan terjadi di 1 tanggal kalender yang sama.",
    )
    r4.metric(
        "Cross-Day Repeaters",
        f"{n_cross_day:,}",
        delta=f"{n_cross_day / n_cust * 100:.2f}% total" if n_cust else None,
        delta_color="off",
    )

    st.caption(
        f"Snapshot Recency: **{snapshot_date.strftime('%Y-%m-%d')}** · "
        "Aturan segmen: quintile `R` & `M` (1–5); *Champions* = Repeat (`F≥2`) + `R≥4` + `M≥4`, "
        "*Recent High-Value (1x)* = `F=1` + `R≥4` + `M≥4`. *(Bisa disamakan persis dengan `CASE WHEN` di `03_rfm_cohort.sql`.)*"
    )

    if n_cust >= 10:
        rfm["r_score"] = pd.qcut(
            rfm["recency"].rank(method="first", ascending=False),
            5,
            labels=[1, 2, 3, 4, 5],
        ).astype(int)
        rfm["m_score"] = pd.qcut(
            rfm["monetary"].rank(method="first"),
            5,
            labels=[1, 2, 3, 4, 5],
        ).astype(int)

        conditions = [
            (rfm["frequency"] >= 2) & (rfm["r_score"] >= 4) & (rfm["m_score"] >= 4),
            (rfm["frequency"] >= 2) & (rfm["r_score"] >= 3),
            (rfm["frequency"] >= 2),
            (rfm["frequency"] == 1) & (rfm["r_score"] >= 4) & (rfm["m_score"] >= 4),
            (rfm["frequency"] == 1) & (rfm["r_score"] >= 4),
            (rfm["frequency"] == 1) & (rfm["r_score"] == 3),
        ]
        choices = [
            "Champions",
            "Loyal Repeaters",
            "At-Risk Repeaters",
            "Recent High-Value (1x)",
            "Recent Standard (1x)",
            "Mid-Recency (1x)",
        ]
        rfm["segment"] = np.select(conditions, choices, default="Dormant / Lost (1x)")

        seg_agg = (
            rfm.groupby("segment", as_index=False)
            .agg(
                customers=("customer_uid", "count"),
                revenue=("monetary", "sum"),
                avg_recency=("recency", "mean"),
                avg_monetary=("monetary", "mean"),
            )
        )
        seg_agg["pct_customers"] = seg_agg["customers"] / n_cust * 100
        seg_agg["pct_revenue"] = (
            seg_agg["revenue"] / seg_agg["revenue"].sum() * 100
            if seg_agg["revenue"].sum()
            else 0.0
        )
        seg_agg["segment"] = pd.Categorical(seg_agg["segment"], categories=SEGMENT_ORDER, ordered=True)
        seg_agg = seg_agg.sort_values("segment")

        fig_rfm = go.Figure()
        fig_rfm.add_trace(
            go.Bar(
                x=seg_agg["segment"].astype(str),
                y=seg_agg["pct_customers"],
                name="% Customers",
                marker_color=SKY,
                customdata=seg_agg["customers"],
                hovertemplate="%{x}<br>%{y:.2f}% (%{customdata:,} pelanggan)<extra></extra>",
            )
        )
        fig_rfm.add_trace(
            go.Bar(
                x=seg_agg["segment"].astype(str),
                y=seg_agg["pct_revenue"],
                name="% Item Revenue",
                marker_color=ACCENT,
                customdata=seg_agg["revenue"],
                hovertemplate="%{x}<br>%{y:.2f}% (R$ %{customdata:,.2f})<extra></extra>",
            )
        )
        fig_rfm.update_layout(barmode="group")
        style_fig(fig_rfm, height=390, title="Distribusi Segmen RFM: Porsi Pelanggan vs Porsi Revenue")
        fig_rfm.update_yaxes(title_text="Persentase (%)")
        st.plotly_chart(fig_rfm, width="stretch")

    # Repeat Timing & Pareto side by side
    col_gap, col_pareto = st.columns(2)

    with col_gap:
        dedup_orders = (
            fdf[["customer_uid", "order_date", "order_id"]]
            .drop_duplicates(["customer_uid", "order_id"])
            .sort_values(["customer_uid", "order_date", "order_id"])
            .copy()
        )
        dedup_orders["ord_rank"] = dedup_orders.groupby("customer_uid").cumcount()
        first_ord = dedup_orders.loc[dedup_orders["ord_rank"] == 0, ["customer_uid", "order_date"]]
        second_ord = dedup_orders.loc[dedup_orders["ord_rank"] == 1, ["customer_uid", "order_date"]]
        repeat_gap = first_ord.merge(second_ord, on="customer_uid", suffixes=("_1", "_2"))

        if not repeat_gap.empty:
            repeat_gap["gap_days"] = (
                repeat_gap["order_date_2"] - repeat_gap["order_date_1"]
            ).dt.days
            repeat_gap["gap_bucket"] = np.select(
                [
                    repeat_gap["gap_days"] == 0,
                    repeat_gap["gap_days"] <= 30,
                    repeat_gap["gap_days"] <= 90,
                    repeat_gap["gap_days"] <= 180,
                ],
                ["0 days (Same-Day)", "1-30 days", "31-90 days", "91-180 days"],
                default="180+ days",
            )
            gap_agg = (
                repeat_gap.groupby("gap_bucket", as_index=False)
                .size()
                .rename(columns={"size": "customers"})
            )
            gap_agg["gap_bucket"] = pd.Categorical(
                gap_agg["gap_bucket"], categories=REPEAT_GAP_ORDER, ordered=True
            )
            gap_agg = gap_agg.sort_values("gap_bucket")
            gap_agg["pct"] = gap_agg["customers"] / gap_agg["customers"].sum() * 100

            fig_gap = go.Figure(
                go.Bar(
                    x=gap_agg["gap_bucket"].astype(str),
                    y=gap_agg["customers"],
                    marker_color=[SLATE, AMBER, SKY, EMERALD, ACCENT],
                    text=gap_agg["pct"].map(lambda x: f"{x:.1f}%"),
                    textposition="outside",
                    hovertemplate="%{x}<br>Customers: %{y:,}<extra></extra>",
                )
            )
            style_fig(fig_gap, height=360, title="Jeda Beli Ulang (Order ke-1 → ke-2)")
            fig_gap.update_yaxes(title_text="Jumlah Pelanggan Repeat")
            st.plotly_chart(fig_gap, width="stretch")
        else:
            st.info("Tidak ada repeat customer pada filter saat ini.")

    with col_pareto:
        rfm_sorted = rfm.sort_values("monetary", ascending=False).reset_index(drop=True)
        total_m = rfm_sorted["monetary"].sum()
        if n_cust > 0 and total_m > 0:
            cum_cust = (np.arange(1, n_cust + 1) / n_cust) * 100
            cum_rev = (rfm_sorted["monetary"].cumsum().to_numpy() / total_m) * 100
            idx_sample = np.unique(np.linspace(0, n_cust - 1, min(n_cust, 200), dtype=int))

            top1_share = cum_rev[max(0, int(n_cust * 0.01) - 1)]
            top20_share = cum_rev[max(0, int(n_cust * 0.20) - 1)]

            fig_par = go.Figure()
            fig_par.add_trace(
                go.Scatter(
                    x=cum_cust[idx_sample],
                    y=cum_rev[idx_sample],
                    mode="lines",
                    name="Cumulative Revenue %",
                    line=dict(color=ACCENT, width=2.5),
                    fill="tozeroy",
                    fillcolor="rgba(255, 59, 59, 0.12)",
                    hovertemplate="Top %{x:.1f}% customers<br>Revenue share: %{y:.2f}%<extra></extra>",
                )
            )
            fig_par.add_trace(
                go.Scatter(
                    x=[0, 100],
                    y=[0, 100],
                    mode="lines",
                    name="Garis Merata",
                    line=dict(color=SLATE, width=1.5, dash="dash"),
                )
            )
            style_fig(
                fig_par,
                height=360,
                title=f"Kurva Pareto Revenue (Top 1%: {top1_share:.2f}% | Top 20%: {top20_share:.2f}%)",
            )
            fig_par.update_xaxes(title_text="% Kumulatif Pelanggan (diurutkan dari terbesar)")
            fig_par.update_yaxes(title_text="% Kumulatif Item Revenue", range=[0, 105])
            st.plotly_chart(fig_par, width="stretch")

    # Cohort Retention Heatmap
    st.divider()
    show_m0 = st.checkbox("Tampilkan Month 0 (100%)", value=False)
    coh_src = fdf[["customer_uid", "order_month"]].dropna().drop_duplicates().copy()

    if not coh_src.empty:
        coh_src["order_ym"] = (
            coh_src["order_month"].str[:4].astype(int) * 12
            + coh_src["order_month"].str[5:7].astype(int)
        )
        cohort_map = coh_src.groupby("customer_uid")["order_ym"].min()
        coh_src["cohort_ym"] = coh_src["customer_uid"].map(cohort_map)
        coh_src["cohort_month"] = (
            ((coh_src["cohort_ym"] - 1) // 12).astype(str)
            + "-"
            + (((coh_src["cohort_ym"] - 1) % 12) + 1).astype(str).str.zfill(2)
        )
        coh_src["month_index"] = coh_src["order_ym"] - coh_src["cohort_ym"]

        # Filter tampilan 2017+ SETELAH cohort asli dihitung agar n=7,060 dst. akurat
        if hide_sparse_2016:
            coh_src = coh_src.loc[coh_src["cohort_month"] >= "2017-01"].copy()

        max_ym = int(coh_src["order_ym"].max())
        max_display_idx = min(12, max_ym - int(coh_src["cohort_ym"].min()))

        cohort_sizes = (
            coh_src.loc[coh_src["month_index"] == 0]
            .groupby(["cohort_month", "cohort_ym"])["customer_uid"]
            .nunique()
            .reset_index(name="cohort_size")
            .sort_values("cohort_ym")
        )
        active_counts = (
            coh_src.loc[coh_src["month_index"] <= max_display_idx]
            .groupby(["cohort_month", "month_index"])["customer_uid"]
            .nunique()
            .reset_index(name="active_users")
        )

        idx_start = 0 if show_m0 else 1
        idx_cols = list(range(idx_start, max_display_idx + 1))

        if idx_cols and not cohort_sizes.empty:
            piv = active_counts.pivot(
                index="cohort_month", columns="month_index", values="active_users"
            )
            z_rows = []
            text_rows = []
            y_labels = []
            for row in cohort_sizes.itertuples(index=False):
                c_month = row.cohort_month
                c_ym = int(row.cohort_ym)
                c_size = int(row.cohort_size)
                y_labels.append(f"{c_month} (n={c_size:,})")
                z_row = []
                t_row = []
                for m_idx in idx_cols:
                    if c_ym + m_idx <= max_ym:
                        val = (
                            float(piv.loc[c_month, m_idx])
                            if (c_month in piv.index and m_idx in piv.columns and pd.notna(piv.loc[c_month, m_idx]))
                            else 0.0
                        )
                        pct = val / c_size * 100.0
                        z_row.append(pct)
                        t_row.append(f"{pct:.2f}%")
                    else:
                        z_row.append(np.nan)
                        t_row.append("")
                z_rows.append(z_row)
                text_rows.append(t_row)

            fig_coh = go.Figure(
                go.Heatmap(
                    z=z_rows,
                    x=[f"M+{i}" for i in idx_cols],
                    y=y_labels,
                    text=text_rows,
                    texttemplate="%{text}",
                    textfont=dict(size=10),
                    colorscale=[
                        [0.0, "#161b22"],
                        [0.35, "#7f1d1d"],
                        [0.7, "#dc2626"],
                        [1.0, "#ff6b6b"],
                    ],
                    zmin=0.0,
                    zmax=100.0 if show_m0 else max(0.8, np.nanmax(z_rows) if np.any(np.isfinite(z_rows)) else 0.8),
                    hoverongaps=False,
                    hovertemplate="Cohort: %{y}<br>Bulan: %{x}<br>Retensi: %{z:.2f}%<extra></extra>",
                    colorbar=dict(title="Retention %"),
                )
            )
            style_fig(
                fig_coh,
                height=max(420, len(y_labels) * 26 + 90),
                title="Monthly Cohort Retention Heatmap (0.00% hanya diisi pada bulan yang sudah lewat)",
            )
            fig_coh.update_yaxes(autorange="reversed")
            st.plotly_chart(fig_coh, width="stretch")

# ---------------------------------------------------------------------------
# TAB 4: Delivery SLA & Reviews
# ---------------------------------------------------------------------------
with tab_sla:
    if eval_df.empty:
        st.warning("Tidak ada order dengan tanggal pengiriman dan estimasi yang lengkap pada filter ini.")
    else:
        excluded_null = int(fdf["delay_days"].isna().sum())
        on_time_cnt = int((eval_df["delay_days_int"] <= 0).sum())
        late_cnt = int((eval_df["delay_days_int"] > 0).sum())
        avg_total = eval_df["total_delivery_days"].mean()
        avg_est = eval_df["estimated_days"].mean()
        avg_delay = eval_df["delay_days_int"].mean()

        s1, s2, s3, s4 = st.columns(4)
        s1.metric("Evaluated Orders", f"{len(eval_df):,}", help=f"{excluded_null:,} order NULL dikecualikan.")
        s2.metric("On-Time Rate", f"{on_time_cnt / len(eval_df) * 100:.2f}%")
        s3.metric(
            "Avg Delivery Days",
            f"{avg_total:.2f} hari",
            delta=f"{avg_delay:+.2f} hr vs est. {avg_est:.1f} hr",
            delta_color="inverse",
        )
        s4.metric("Late Orders", f"{late_cnt:,}", delta=f"{late_cnt / len(eval_df) * 100:.2f}%", delta_color="off")

        # Fulfillment Stage Breakdown
        avg_app_days = eval_df["approval_hours"].mean() / 24.0
        avg_handoff = eval_df["seller_handoff_days"].mean()
        avg_transit = eval_df["carrier_transit_days"].mean()

        fig_stage = go.Figure()
        fig_stage.add_trace(
            go.Bar(
                y=["Rata-rata Waktu"],
                x=[avg_app_days],
                name=f"Approval ({avg_app_days * 24:.2f} jam)",
                orientation="h",
                marker_color=SLATE,
                hovertemplate="Approval: %{x:.2f} hari<extra></extra>",
            )
        )
        fig_stage.add_trace(
            go.Bar(
                y=["Rata-rata Waktu"],
                x=[avg_handoff],
                name=f"Seller Handoff ({avg_handoff:.2f} hari)",
                orientation="h",
                marker_color=AMBER,
                hovertemplate="Seller Handoff: %{x:.2f} hari<extra></extra>",
            )
        )
        fig_stage.add_trace(
            go.Bar(
                y=["Rata-rata Waktu"],
                x=[avg_transit],
                name=f"Carrier Transit ({avg_transit:.2f} hari)",
                orientation="h",
                marker_color=ACCENT,
                hovertemplate="Carrier Transit: %{x:.2f} hari<extra></extra>",
            )
        )
        fig_stage.update_layout(margin=dict(l=20, r=28, t=96, b=36))
        fig_stage.add_shape(
            type="line",
            x0=avg_est,
            x1=avg_est,
            y0=0,
            y1=1,
            yref="paper",
            line=dict(color=EMERALD, width=2.5, dash="dash"),
        )
        fig_stage.add_annotation(
            x=avg_est,
            y=1.08,
            yref="paper",
            text=f"Rata-rata Estimasi: {avg_est:.2f} hari",
            showarrow=False,
            font=dict(color=EMERALD, size=11),
        )
        style_fig(fig_stage, height=220, title="Breakdown Tahap Fulfillment vs Estimasi Janji Pengiriman")
        fig_stage.update_xaxes(title_text="Hari", range=[0, max(avg_est, avg_total) * 1.15])
        st.plotly_chart(fig_stage, width="stretch")

        # Delay Bucket vs Review Cliff + Review Distribution
        col_cliff, col_dist = st.columns([1.3, 1])

        with col_cliff:
            rev_eval = eval_df.dropna(subset=["review_score"]).copy()
            if not rev_eval.empty:
                rev_eval["delay_bucket"] = np.select(
                    [
                        rev_eval["delay_days_int"] < -7,
                        rev_eval["delay_days_int"] <= -1,
                        rev_eval["delay_days_int"] == 0,
                        rev_eval["delay_days_int"] <= 3,
                        rev_eval["delay_days_int"] <= 7,
                        rev_eval["delay_days_int"] <= 14,
                    ],
                    [
                        "Early (>7 days)",
                        "Early (1-7 days)",
                        "On Time (0 days)",
                        "Late 1-3 days",
                        "Late 4-7 days",
                        "Late 8-14 days",
                    ],
                    default="Late 15+ days",
                )
                b_agg = (
                    rev_eval.groupby("delay_bucket", as_index=False)
                    .agg(
                        reviewed_orders=("order_id", "count"),
                        avg_review_score=("review_score", "mean"),
                        pct_1_star=("review_score", lambda s: (s == 1).mean() * 100),
                    )
                )
                b_agg["delay_bucket"] = pd.Categorical(
                    b_agg["delay_bucket"], categories=DELAY_ORDER, ordered=True
                )
                b_agg = b_agg.sort_values("delay_bucket")

                fig_cliff = make_subplots(specs=[[{"secondary_y": True}]])
                fig_cliff.add_trace(
                    go.Bar(
                        x=b_agg["delay_bucket"].astype(str),
                        y=b_agg["pct_1_star"],
                        name="% Bintang 1",
                        marker_color=ACCENT,
                        opacity=0.85,
                        hovertemplate="%{x}<br>1-Star: %{y:.2f}%<extra></extra>",
                    ),
                    secondary_y=False,
                )
                fig_cliff.add_trace(
                    go.Scatter(
                        x=b_agg["delay_bucket"].astype(str),
                        y=b_agg["avg_review_score"],
                        name="Avg Review Score",
                        mode="lines+markers",
                        line=dict(color=EMERALD, width=3),
                        marker=dict(size=7),
                        hovertemplate="%{x}<br>Avg Score: %{y:.2f}<extra></extra>",
                    ),
                    secondary_y=True,
                )
                style_fig(fig_cliff, height=390, title="Delay Bucket vs Jurang Bintang 1 & Avg Score")
                fig_cliff.update_xaxes(type="category")
                fig_cliff.update_yaxes(title_text="% Ulasan Bintang 1", secondary_y=False, range=[0, 85])
                fig_cliff.update_yaxes(
                    title_text="Avg Review Score",
                    secondary_y=True,
                    range=[1, 5.2],
                    tickvals=[1, 2, 3, 4, 5],
                    showgrid=False,
                )
                st.plotly_chart(fig_cliff, width="stretch")

        with col_dist:
            if not rev_eval.empty:
                dist = (
                    rev_eval.groupby("review_score", as_index=False)
                    .agg(
                        orders=("order_id", "count"),
                        pct_comment=("has_comment", lambda s: s.mean() * 100),
                        late_rate=("delay_days_int", lambda s: (s > 0).mean() * 100),
                    )
                    .sort_values("review_score")
                )
                dist["pct_orders"] = dist["orders"] / dist["orders"].sum() * 100
                one_star_ontime = 100.0 - float(
                    dist.loc[dist["review_score"] == 1, "late_rate"].iloc[0]
                    if (dist["review_score"] == 1).any()
                    else 0.0
                )

                fig_dist = go.Figure(
                    go.Bar(
                        x=dist["review_score"].astype(int).astype(str) + "★",
                        y=dist["orders"],
                        marker_color=[ACCENT, "#ea580c", AMBER, SKY, EMERALD],
                        text=dist["pct_orders"].map(lambda x: f"{x:.1f}%"),
                        textposition="outside",
                        customdata=np.stack([dist["late_rate"], dist["pct_comment"]], axis=-1),
                        hovertemplate=(
                            "%{x}<br>Orders: %{y:,}<br>"
                            "Late Rate: %{customdata[0]:.2f}%<br>"
                            "With Comment: %{customdata[1]:.2f}%<extra></extra>"
                        ),
                    )
                )
                style_fig(fig_dist, height=390, title="Distribusi Skor Ulasan (1–5 Bintang)")
                fig_dist.update_yaxes(title_text="Jumlah Order")
                st.plotly_chart(fig_dist, width="stretch")
                st.caption(
                    f"Catatan nuansa: **{one_star_ontime:.2f}%** ulasan ★1 sebenarnya tiba tepat waktu / lebih awal — "
                    "artinya faktor kualitas barang & layanan juga sangat menentukan."
                )

        # Monthly SLA Trend
        sla_src = eval_df.loc[eval_df["order_month"] >= "2017-01"] if hide_sparse_2016 else eval_df
        monthly_sla = (
            sla_src.groupby("order_month", as_index=False)
            .agg(
                delivered_orders=("order_id", "count"),
                late_rate_pct=("delay_days_int", lambda s: (s > 0).mean() * 100),
                avg_review_score=("review_score", "mean"),
                avg_delivery_days=("total_delivery_days", "mean"),
            )
            .sort_values("order_month")
        )
        if not monthly_sla.empty:
            fig_sla = make_subplots(specs=[[{"secondary_y": True}]])
            fig_sla.add_trace(
                go.Bar(
                    x=monthly_sla["order_month"],
                    y=monthly_sla["late_rate_pct"],
                    name="Late Rate (%)",
                    marker_color=ACCENT,
                    opacity=0.82,
                    hovertemplate="%{x}<br>Late Rate: %{y:.2f}%<extra></extra>",
                ),
                secondary_y=False,
            )
            fig_sla.add_trace(
                go.Scatter(
                    x=monthly_sla["order_month"],
                    y=monthly_sla["avg_review_score"],
                    name="Avg Review Score",
                    mode="lines+markers",
                    line=dict(color=SKY, width=2.5),
                    marker=dict(size=6),
                    hovertemplate="%{x}<br>Avg Score: %{y:.2f}<extra></extra>",
                ),
                secondary_y=True,
            )
            for event_month, label_txt in [
                ("2017-11", "Black Friday"),
                ("2018-03", "Puncak Krisis"),
            ]:
                if event_month in monthly_sla["order_month"].values:
                    fig_sla.add_shape(
                        type="line",
                        x0=event_month,
                        x1=event_month,
                        y0=0,
                        y1=1,
                        yref="paper",
                        line=dict(color=AMBER, width=1.6, dash="dash"),
                    )
                    fig_sla.add_annotation(
                        x=event_month,
                        y=1.02,
                        yref="paper",
                        text=label_txt,
                        showarrow=False,
                        font=dict(color=AMBER, size=10),
                    )
            style_fig(fig_sla, height=390, title="Tren Bulanan Late Rate (%) & Avg Review Score")
            fig_sla.update_xaxes(type="category")
            fig_sla.update_yaxes(title_text="Late Rate (%)", secondary_y=False)
            fig_sla.update_yaxes(
                title_text="Avg Review Score",
                secondary_y=True,
                range=[3.5, 4.5],
                dtick=0.25,
                tickformat=".2f",
                showgrid=False,
            )
            st.plotly_chart(fig_sla, width="stretch")

        # Top 15 States & Same-State vs Cross-State
        col_st, col_rt = st.columns([1.3, 1])
        with col_st:
            st_sla = (
                eval_df.groupby("customer_state", as_index=False)
                .agg(
                    delivered_orders=("order_id", "count"),
                    avg_delivery_days=("total_delivery_days", "mean"),
                    late_rate_pct=("delay_days_int", lambda s: (s > 0).mean() * 100),
                    avg_review_score=("review_score", "mean"),
                )
                .sort_values("delivered_orders", ascending=False)
                .head(15)
                .sort_values("late_rate_pct", ascending=True)
            )
            fig_st_sla = go.Figure(
                go.Bar(
                    x=st_sla["late_rate_pct"],
                    y=st_sla["customer_state"],
                    orientation="h",
                    marker=dict(
                        color=st_sla["avg_review_score"],
                        colorscale=[[0.0, ACCENT], [0.5, AMBER], [1.0, EMERALD]],
                        cmin=3.8,
                        cmax=4.3,
                        colorbar=dict(title="Avg Score"),
                    ),
                    customdata=np.stack(
                        [st_sla["delivered_orders"], st_sla["avg_delivery_days"], st_sla["avg_review_score"].fillna(0)],
                        axis=-1,
                    ),
                    hovertemplate=(
                        "<b>%{y}</b><br>Late Rate: %{x:.2f}%<br>"
                        "Orders: %{customdata[0]:,}<br>"
                        "Avg Days: %{customdata[1]:.2f}<br>"
                        "Avg Score: %{customdata[2]:.2f}<extra></extra>"
                    ),
                )
            )
            style_fig(fig_st_sla, height=430, title="Top 15 Customer States: Late Rate (%) & Avg Score")
            fig_st_sla.update_xaxes(title_text="Late Delivery Rate (%)")
            st.plotly_chart(fig_st_sla, width="stretch")

        with col_rt:
            route_df = load_route_summary(str(DB_PATH), start_month, end_month, states_tuple)
            if not route_df.empty:
                fig_rt = go.Figure()
                fig_rt.add_trace(
                    go.Bar(
                        x=route_df["route_type"],
                        y=route_df["avg_delivery_days"],
                        name="Avg Delivery Days",
                        marker_color=SKY,
                        text=route_df["avg_delivery_days"].map(lambda x: f"{x:.2f}d"),
                        textposition="outside",
                    )
                )
                fig_rt.add_trace(
                    go.Bar(
                        x=route_df["route_type"],
                        y=route_df["late_rate_pct"],
                        name="Late Rate (%)",
                        marker_color=ACCENT,
                        text=route_df["late_rate_pct"].map(lambda x: f"{x:.2f}%"),
                        textposition="outside",
                    )
                )
                fig_rt.update_layout(barmode="group")
                style_fig(fig_rt, height=280, title="Same-State vs Cross-State Shipping")
                st.plotly_chart(fig_rt, width="stretch")

                st.dataframe(
                    route_df[
                        [
                            "route_type",
                            "order_seller_pairs",
                            "pct_pairs",
                            "avg_delivery_days",
                            "late_rate_pct",
                            "avg_review_score",
                        ]
                    ],
                    width="stretch",
                    hide_index=True,
                    column_config={
                        "route_type": "Rute",
                        "order_seller_pairs": st.column_config.NumberColumn("Pairs", format="%d"),
                        "pct_pairs": st.column_config.NumberColumn("Share", format="%.2f%%"),
                        "avg_delivery_days": st.column_config.NumberColumn("Avg Days", format="%.2f"),
                        "late_rate_pct": st.column_config.NumberColumn("Late Rate", format="%.2f%%"),
                        "avg_review_score": st.column_config.NumberColumn("Avg Score", format="%.2f"),
                    },
                )
                st.caption("Level agregasi: pasangan unik *order-seller* (bisa > jumlah order pada *multi-seller orders*).")