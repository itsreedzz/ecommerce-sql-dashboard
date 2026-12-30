<div align="center">

# E-Commerce SQL & Streamlit Dashboard (Olist)

**End-to-end Brazilian E-Commerce analytics pipeline — from raw Kaggle CSVs and compact SQLite modeling to CTE/Window-Function SQL analysis and an interactive 4-tab Streamlit dashboard.**

<p>
  <img src="https://img.shields.io/badge/SQLite-111111?style=for-the-badge&logo=sqlite&logoColor=FF3B3B" alt="SQLite" />
  <img src="https://img.shields.io/badge/Python-111111?style=for-the-badge&logo=python&logoColor=FF3B3B" alt="Python" />
  <img src="https://img.shields.io/badge/Pandas-111111?style=for-the-badge&logo=pandas&logoColor=FF3B3B" alt="Pandas" />
  <img src="https://img.shields.io/badge/Plotly-111111?style=for-the-badge&logo=plotly&logoColor=FF3B3B" alt="Plotly" />
  <img src="https://img.shields.io/badge/Streamlit-111111?style=for-the-badge&logo=streamlit&logoColor=FF3B3B" alt="Streamlit" />
</p>

**[Live Demo](https://ecommerce-sql-dashboard-redz.streamlit.app)** · [Overview](#overview) · [Key Insights](#key-insights--business-recommendations) · [Data Engineering & QA](#data-engineering--qa) · [Dashboard Preview](#dashboard-preview) · [Getting Started](#getting-started)

</div>

---

## Overview

This project analyzes the **Brazilian E-Commerce Public Dataset by Olist** (2016–2018) across 8 relational tables (`99,441` total orders; `96,478` delivered orders evaluated for realized revenue and SLA performance). Rather than jumping straight into Python notebooks, all business logic is implemented as **auditable, fan-out-safe SQL queries** (`CTEs`, `ROW_NUMBER()`, `LAG()`, `NTILE()`, `JULIANDAY()`) executed against a compact SQLite database and surfaced via an interactive dark-red **Streamlit + Plotly** dashboard.

### Executive Snapshot (Delivered Orders Only)

| Metric | Value | Notes |
| --- | --- | --- |
| **Delivered Orders** | **96,478** | `97.02%` of all `99,441` orders (`2016-09` – `2018-08`) |
| **Unique Customers** | **93,358** | `1.033` avg orders/customer (`97.00%` bought only once) |
| **Item Revenue** | **R$ 13.22M** | Exact: `R$ 13,221,498.11` (`110,197` items sold) |
| **GMV (incl. Freight)** | **R$ 15.42M** | `R$ 15,419,773.75` (`R$ 2.20M` freight; payment total `R$ 15.42M`) |
| **AOV (Item / Payment)** | **R$ 137.04 / R$ 159.85** | `1.14` avg items per delivered order |
| **On-Time Delivery Rate** | **93.23%** | `89,936` on-time vs `6,534` late (`8` null delivery dates excluded) |
| **Avg Review Score** | **4.16 / 5.00** | Latest review per delivered order |

---

## Dashboard Preview

Interactive features include sidebar filters for **order month range**, **customer state** (multi-select), and a **sparse-2016 toggle** that hides low-volume 2016 rows visually *without* corrupting original cohort acquisition months.

### 1. Executive Overview
KPI cards, monthly revenue & order trend (highlighting the Nov 2017 Black Friday peak), top 10 states by item revenue, and payment method share.
![Executive Overview](visuals/01_executive_overview.png)

### 2. Products & Sellers
Top categories by revenue and review score, seller risk matrix (order volume vs late rate), and top 15 late-rate high-volume sellers (`≥100` orders) with deterministic tie-breaking.
![Products and Sellers](visuals/02_products_sellers.png)

### 3. RFM & Cohort Retention
Order frequency skew, same-day vs cross-day repeat separation, RFM segments, repeat-purchase timing gaps, Pareto concentration curve, and monthly cohort retention heatmap.
![RFM and Cohort Retention](visuals/03_rfm_cohort.png)

### 4. Delivery SLA & Reviews
Fulfillment stage breakdown (approval, seller handoff, carrier transit), delay bucket vs 1-star review cliff, star distribution, monthly SLA crisis trend, state late rates, and same-state vs cross-state shipping comparison.
![Delivery SLA and Reviews](visuals/04_delivery_sla.png)

---

## Key Insights & Business Recommendations

### 1. Revenue, Categories & Payments (`sql/02_kpi_overview.sql`)
- **Growth & Seasonality:** **Nov 2017 (Black Friday)** hit the single-month peak (`7,289` orders, `R$ 987.8K` item revenue, **+52.37% MoM**). Jan–Aug 2018 stabilized at `6.1K–7.1K` orders/month. Weekly demand peaks on **Monday (`15,701`) and Tuesday (`15,503`)**, dipping ~**33%** on **Saturday (`10,555`)** while AOV holds steady (`R$ 132.84–139.61`).
- **Category Contrast:** Top 5 categories drive **39.8%** of revenue (Top 15 = **76.3%**). **`health_beauty`** leads revenue (`R$ 1.23M`, `9.33%`), **`watches_gifts`** captures #2 via higher ticket size (`R$ 1.17M`, avg **`R$ 199.04`**), and **`bed_bath_table`** leads unit volume (`10,953` items, avg `R$ 93.44`).
- **Regional Freight Gap:** **`SP`** accounts for **42.0%** of delivered orders (`40,501`) and **38.3%** of revenue (`R$ 5.07M`) with the lowest freight-to-price ratio (**13.85%**, `R$ 17.33`/order). Outside `SP`, freight jumps to `R$ 23–30`/order (**`BA`** highest at **`R$ 29.96` / `19.76%`**). Top 3 states (`SP`, `RJ`, `MG`) represent **66.5%** of orders.
- **Payment Mix:** **`credit_card`** dominates **78.46%** of total payment value (avg **`3.5` installments**), followed by **`boleto`** (**17.96%**), `voucher` (`2.22%`), and `debit_card` (`1.35%`).

### 2. Retention, RFM & Pareto (`sql/03_rfm_cohort.sql`)
- **True Repeat Rate Is Lower Than It Looks:** `2,801` customers (`3.00%`) placed `≥2` delivered orders (`5.51%` of revenue). However, SQL timestamp gap analysis (`< 24h`) reveals **`853` customers (`30.45%` of repeaters)** placed a second order on `0 days` — consistent with split checkouts — leaving **`1,948` (`2.09%`)** true cross-day repeat customers.
- **Cohort Retention Under 1%:** Month-1 retention across `2017-01`–`2018-07` cohorts ranges from **`0.18%` to `0.72%`**. Even the largest cohort (**`2017-11`, `n = 7,060`**) drops to `0.57%` at M+1 and `0.06%` at M+9.
- **Two-Mode Repeat Timing:** `50.80%` of repeat purchases occur within 30 days (heavily skewed by same-day orders), while **`31.74%` (`889` customers)** return **after 90+ days** (`17.10%` at `180+` days, avg `286.1` days).
- **Flatter Pareto Curve:** The **Top 1%** (`933` customers) generate **11.46%** of revenue (avg `R$ 1,623.72` vs `Bottom 80%` `R$ 76.79` — a **21.1×** gap), and the **Top 20%** generate **56.62%**. High-ticket one-off purchases drive revenue concentration rather than repeat whales.
- **Biggest Quick-Win Segment:** **`Recent High-Value (1x)`** (`14,487` customers, `15.52%`) accounts for **`R$ 3.88M` (`29.33%` of revenue)** with avg recency of `92.3` days, whereas `Champions` (`932`, `1.00%`) average `R$ 327.97` (**~2.38×** single-order buyers' `R$ 137.96`).

### 3. Delivery SLA & Review Cliff (`sql/04_delivery_reviews.sql`)
- **Fulfillment Breakdown:** Avg total delivery takes **`12.56` days** (`10.28h` approval + `2.80d` seller handoff + `9.33d` carrier transit) against an overly conservative **`24.37`-day** estimate (`-11.88d` buffer).
- **The Review Cliff:** Average review score holds strong while on time (**`4.32`** when early `>7d`; **`4.03`** on day `0`), then collapses as soon as orders run late:
  - Late `1–3d`: **`3.29`** (`25.11%` 1★)
  - Late `4–7d`: **`2.10`** (`58.58%` 1★)
  - Late `8–14d`: **`1.67`** (`70.61%` 1★)
  - Late `15+d`: **`1.72`** (`69.06%` 1★)
- **Non-Delivery Complaints Still Matter:** While **`5★`** reviews (`59.21%`) are only `1.86%` late, **`1★`** reviews (`9.76%`, `77.55%` with text comments) are `36.69%` late — meaning **`63.31%` of 1-star reviews were delivered on time** (pointing to product quality, wrong items, or expectations).
- **Crisis Spikes & Routes:** Late rates spiked during **Nov 2017 (`12.40%`, avg `3.99`)**, **Feb 2018 (`14.13%`, `3.88`)**, and **Mar 2018 (`18.96%`, `3.81`)**, recovering to **`1.16%`** (`4.31`) by **Jun 2018**. **Cross-state** routes (`64.03%` of pairs) take **`15.09d`** (`7.95%` late, `4.08`★) vs **same-state** **`7.92d`** (`4.45%` late, `4.25`★).
- **Regional & Seller Hotspots:** Highest late rates among top 15 states occur in **`MA` (`17.43%`, `3.83`★)**, **`CE` (`13.76%`, `3.94`★)**, **`BA` (`12.16%`, `3.93`★)**, **`RJ` (`12.11%`, `3.97`★ — largest high-risk volume at `12,350` orders)**, and **`PA` (`11.21%`, `3.91`★)**. Among high-volume sellers (`≥100` orders), **`Seller 89` (`MA`, `19.02%` late)**, **`Seller 128` (`PR`, `17.07%` late, `3.43`★)**, and especially **`Seller 327` (`SP`, `16.67%` late, `2.39`★)** stand out as top intervention targets.

### Actionable Recommendations
1. **Run a 2nd-order incentive for `Recent High-Value (1x)` buyers** (`14.487` customers, `29.33%` revenue) with automated email nudges at **Day 30 and Day 90** to align with observed repeat cycles.
2. **Audit `Seller 327` (`2.39`★) and `Seller 128` (`3.43`★)** immediately, separating SLA penalties from product-quality audits (since `63.31%` of 1★ reviews arrived on time).
3. **Prioritize logistics SLAs & fulfillment hubs in `RJ`, `MA`, `CE`, and `BA`**, plus proactive customer notifications before Day 4 late (before 1-star rates jump past **58%**).
4. **Test weekend promotions** to lift Saturday volume (`~33%` below Monday) while keeping credit-card installment options prominent (`78.46%` of payment value).

---

## Data Engineering & QA

### ETL Pipeline (`scripts/load_to_sqlite.py`)
The raw Kaggle CSVs total too much weight for lightweight deployment. `load_to_sqlite.py` transforms 8 CSVs (omitting `olist_geolocation_dataset.csv`) into `data/processed/ecommerce.db`:
- Maps 6 high-cardinality 32-character hex ID columns to **integer surrogate keys (`1..N`)**, preserving 100% of row counts, `JOIN` cardinalities, and duplicate patterns while shrinking the SQLite DB from **`94.55 MB`** down to well under GitHub's 50 MB warning threshold.
- Strips UTF-8 BOMs, fixes Kaggle's `lenght` → `length` column typo, normalizes timestamps, and replaces raw free-text review comments with a lightweight `has_comment` boolean flag.
- Builds B-tree indexes across key join columns and runs `ANALYZE` + `VACUUM` so multi-CTE analytical queries complete in ~1–4 seconds.

### Data Quality Audit Findings (`sql/01_data_qa.sql`)

| Audit Check | Finding | How Queries Handle It |
| --- | --- | --- |
| **Order status mix** | `96,478` `delivered` (`97.02%`); remaining `2,963` (`shipped`, `canceled`, `unavailable`, etc.) | Filter `order_status = 'delivered'` for realized revenue & SLA metrics |
| **Null delivery dates** | `14` `approved_at`, `2` `carrier_date`, `8` `customer_date` NULL in `delivered` | Exclude `NULL` delivery dates in SLA (`96,470` evaluated) |
| **Fan-out join risks** | `2,961` multi-payment orders, `547` multi-review orders, `789` duplicate `review_id`s | Pre-aggregate per `order_id` or pick latest review via `ROW_NUMBER()` before joining |
| **Missing categories** | `610` `NULL` PT categories, `13` missing EN translations | `LEFT JOIN` + `COALESCE(..., 'uncategorized')` |
| **Numeric sanity** | `0` invalid prices/freight/scores; `9` rows with `payment_value <= 0` | Filter `payment_value > 0` in payment totals |

### Methodology Notes
- **Same-day repeat metric nuance:** `sql/03_rfm_cohort.sql` measures `< 24h` elapsed (`CAST(JULIANDAY(...) - JULIANDAY(...) AS INTEGER) = 0`), yielding **`853` (`30.45%`)** repeaters at `0 days`. In the dashboard (`app.py`), calendar `DATE()` comparison separates **`786` (`28.06%`)** customers whose *entire* order history sits on a single date (`Same-Day Only (All Orders)`) from **`29.6%` (`~829`)** whose 1st→2nd order gap is `0` calendar days.
- **Cohort integrity with sidebar toggle:** Original acquisition cohort months are computed *before* hiding sparse 2016 rows visually, keeping cohort sizes exact (e.g., `2017-11` remains `n = 7,060`).
- **Sparse boundary months:** `2016-09` and `2016-12` each contain only `1` delivered order (`2016-11` is empty), and orders from `2018-09`–`2018-10` were not yet delivered; MoM charts default to `2017-01`–`2018-08`.

---

## Project Structure

```text
ecommerce-sql-dashboard/
├── .streamlit/
│   └── config.toml                # Dark-red theme (#ff3b3b) & headless server config
├── data/
│   ├── raw/                       # Raw Kaggle Olist CSVs (gitignored)
│   └── processed/
│       └── ecommerce.db           # Compact SQLite DB (surrogate keys, indexed)
├── scripts/
│   ├── load_to_sqlite.py          # ETL: CSV -> SQLite (cleaning, surrogate keys, indexes)
│   └── run_sql.py                 # CLI SQL runner with per-query progress timer
├── sql/
│   ├── 01_data_qa.sql             # Row counts, nulls, fan-out & numeric sanity checks
│   ├── 02_kpi_overview.sql        # Executive KPIs, MoM growth, categories, states, payments
│   ├── 03_rfm_cohort.sql          # Frequency skew, RFM, cohort retention, timing, Pareto
│   └── 04_delivery_reviews.sql    # SLA stages, delay cliff, states, crisis trend, sellers
├── visuals/                       # Dashboard screenshots (4 PNGs)
├── .gitignore
├── app.py                         # Interactive 4-tab Streamlit + Plotly dashboard
├── requirements.txt
└── README.md