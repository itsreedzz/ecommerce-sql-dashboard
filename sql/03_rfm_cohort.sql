-- 1. Order Frequency Distribution per Unique Customer (cek skew sebelum RFM)
WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        o.order_id,
        SUM(COALESCE(oi.price, 0)) AS order_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    LEFT JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, o.order_id
),
customer_summary AS (
    SELECT
        customer_unique_id,
        COUNT(*) AS frequency,
        SUM(order_revenue) AS monetary
    FROM customer_orders
    GROUP BY customer_unique_id
),
bucketed AS (
    SELECT
        CASE
            WHEN frequency >= 4 THEN '4+ orders'
            ELSE frequency || ' order(s)'
        END AS order_bucket,
        CASE
            WHEN frequency >= 4 THEN 4
            ELSE frequency
        END AS sort_order,
        monetary
    FROM customer_summary
)
SELECT
    order_bucket,
    COUNT(*) AS customer_count,
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS pct_customers,
    ROUND(SUM(monetary), 2) AS total_revenue,
    ROUND(100.0 * SUM(monetary) / NULLIF(SUM(SUM(monetary)) OVER (), 0), 2) AS pct_revenue,
    ROUND(AVG(monetary), 2) AS avg_ltv_revenue
FROM bucketed
GROUP BY order_bucket, sort_order
ORDER BY sort_order;

-- 2. RFM Customer Segmentation Summary
-- Reference date = MAX(delivered purchase date) + 1 day (agar recency realistis untuk data historis 2016-2018)
-- Frequency pakai threshold eksplisit karena >96% pelanggan hanya beli 1x (menghindari split acak NTILE)
WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        o.order_id,
        o.order_purchase_timestamp,
        SUM(COALESCE(oi.price, 0)) AS order_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    LEFT JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, o.order_id, o.order_purchase_timestamp
),
ref AS (
    SELECT DATE(MAX(order_purchase_timestamp), '+1 day') AS snapshot_date
    FROM customer_orders
),
rfm_base AS (
    SELECT
        co.customer_unique_id,
        CAST(JULIANDAY(ref.snapshot_date) - JULIANDAY(DATE(MAX(co.order_purchase_timestamp))) AS INTEGER) AS recency_days,
        COUNT(*) AS frequency,
        SUM(co.order_revenue) AS monetary
    FROM customer_orders co
    CROSS JOIN ref
    GROUP BY co.customer_unique_id, ref.snapshot_date
),
rfm_scored AS (
    SELECT
        customer_unique_id,
        recency_days,
        frequency,
        monetary,
        NTILE(5) OVER (ORDER BY recency_days DESC) AS r_score,
        CASE
            WHEN frequency >= 4 THEN 4
            ELSE frequency
        END AS f_score,
        NTILE(5) OVER (ORDER BY monetary ASC) AS m_score
    FROM rfm_base
),
segmented AS (
    SELECT
        *,
        CASE
            WHEN frequency >= 2 AND r_score >= 4 AND m_score >= 4 THEN 'Champions (Repeat High-Value)'
            WHEN frequency >= 2 AND r_score >= 3 THEN 'Loyal / Active Repeat'
            WHEN frequency >= 2 AND r_score <= 2 THEN 'At-Risk Repeat'
            WHEN frequency = 1 AND r_score >= 4 AND m_score >= 4 THEN 'Recent High-Value (1x)'
            WHEN frequency = 1 AND r_score >= 4 THEN 'Recent Buyers (1x)'
            WHEN frequency = 1 AND r_score = 3 THEN 'Mid-Term Buyers (1x)'
            ELSE 'Hibernating / Lost (1x)'
        END AS segment
    FROM rfm_scored
)
SELECT
    segment,
    COUNT(*) AS customer_count,
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS pct_customers,
    ROUND(AVG(recency_days), 1) AS avg_recency_days,
    ROUND(AVG(frequency), 2) AS avg_frequency,
    ROUND(AVG(monetary), 2) AS avg_monetary,
    ROUND(SUM(monetary), 2) AS total_revenue,
    ROUND(100.0 * SUM(monetary) / NULLIF(SUM(SUM(monetary)) OVER (), 0), 2) AS pct_revenue
FROM segmented
GROUP BY segment
ORDER BY total_revenue DESC;

-- 3. Top 10 Repeat Customers by Lifetime Revenue (surrogate ID only)
WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        o.order_id,
        o.order_purchase_timestamp,
        SUM(COALESCE(oi.price, 0)) AS order_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    LEFT JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, o.order_id, o.order_purchase_timestamp
)
SELECT
    customer_unique_id,
    COUNT(*) AS total_orders,
    ROUND(SUM(order_revenue), 2) AS lifetime_revenue,
    ROUND(AVG(order_revenue), 2) AS avg_order_value,
    DATE(MIN(order_purchase_timestamp)) AS first_order_date,
    DATE(MAX(order_purchase_timestamp)) AS last_order_date
FROM customer_orders
GROUP BY customer_unique_id
HAVING COUNT(*) >= 2
ORDER BY lifetime_revenue DESC
LIMIT 10;

-- 4. Monthly Cohort Retention Matrix (2017-01 s.d. 2018-08, long format siap heatmap)
-- Hitung cohort_month dari seluruh riwayat dulu agar pelanggan 2016 tidak salah terhitung sebagai cohort baru di 2017
WITH customer_months AS (
    SELECT DISTINCT
        c.customer_unique_id,
        strftime('%Y-%m', o.order_purchase_timestamp) AS order_month
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
),
cohorts AS (
    SELECT
        customer_unique_id,
        MIN(order_month) AS cohort_month
    FROM customer_months
    GROUP BY customer_unique_id
),
activity AS (
    SELECT
        co.cohort_month,
        (CAST(substr(cm.order_month, 1, 4) AS INTEGER) - CAST(substr(co.cohort_month, 1, 4) AS INTEGER)) * 12
            + (CAST(substr(cm.order_month, 6, 2) AS INTEGER) - CAST(substr(co.cohort_month, 6, 2) AS INTEGER)) AS month_index,
        COUNT(DISTINCT cm.customer_unique_id) AS active_customers
    FROM customer_months cm
    JOIN cohorts co ON cm.customer_unique_id = co.customer_unique_id
    WHERE co.cohort_month BETWEEN '2017-01' AND '2018-08'
    GROUP BY co.cohort_month, month_index
),
cohort_sizes AS (
    SELECT
        cohort_month,
        active_customers AS cohort_size
    FROM activity
    WHERE month_index = 0
)
SELECT
    a.cohort_month,
    cs.cohort_size,
    a.month_index,
    a.active_customers,
    ROUND(100.0 * a.active_customers / NULLIF(cs.cohort_size, 0), 2) AS retention_pct
FROM activity a
JOIN cohort_sizes cs ON a.cohort_month = cs.cohort_month
WHERE a.month_index BETWEEN 0 AND 12
ORDER BY a.cohort_month, a.month_index;

-- 5. Repeat Purchase Timing: Jarak Hari dari Order ke-1 ke Order ke-2
WITH customer_orders AS (
    SELECT DISTINCT
        c.customer_unique_id,
        o.order_id,
        o.order_purchase_timestamp
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
),
sequenced AS (
    SELECT
        customer_unique_id,
        order_purchase_timestamp,
        ROW_NUMBER() OVER (
            PARTITION BY customer_unique_id
            ORDER BY order_purchase_timestamp, order_id
        ) AS order_seq,
        LAG(order_purchase_timestamp) OVER (
            PARTITION BY customer_unique_id
            ORDER BY order_purchase_timestamp, order_id
        ) AS prev_order_at
    FROM customer_orders
),
gaps AS (
    SELECT
        CAST(JULIANDAY(order_purchase_timestamp) - JULIANDAY(prev_order_at) AS INTEGER) AS days_to_second_order
    FROM sequenced
    WHERE order_seq = 2
),
bucketed AS (
    SELECT
        CASE
            WHEN days_to_second_order = 0 THEN '0 days (same day)'
            WHEN days_to_second_order BETWEEN 1 AND 7 THEN '1-7 days'
            WHEN days_to_second_order BETWEEN 8 AND 30 THEN '8-30 days'
            WHEN days_to_second_order BETWEEN 31 AND 90 THEN '31-90 days'
            WHEN days_to_second_order BETWEEN 91 AND 180 THEN '91-180 days'
            ELSE '180+ days'
        END AS gap_bucket,
        CASE
            WHEN days_to_second_order = 0 THEN 1
            WHEN days_to_second_order BETWEEN 1 AND 7 THEN 2
            WHEN days_to_second_order BETWEEN 8 AND 30 THEN 3
            WHEN days_to_second_order BETWEEN 31 AND 90 THEN 4
            WHEN days_to_second_order BETWEEN 91 AND 180 THEN 5
            ELSE 6
        END AS sort_order,
        days_to_second_order
    FROM gaps
)
SELECT
    gap_bucket,
    COUNT(*) AS repeat_customers,
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS pct_of_repeat_customers,
    ROUND(AVG(days_to_second_order), 1) AS avg_days_in_bucket
FROM bucketed
GROUP BY gap_bucket, sort_order
ORDER BY sort_order;

-- 6. Revenue Concentration / Pareto Tier (Top 1%, 5%, 10%, 20% vs Bottom 80%)
WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        o.order_id,
        SUM(COALESCE(oi.price, 0)) AS order_revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    LEFT JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id, o.order_id
),
customer_ltv AS (
    SELECT
        customer_unique_id,
        SUM(order_revenue) AS monetary
    FROM customer_orders
    GROUP BY customer_unique_id
),
ranked AS (
    SELECT
        monetary,
        ROW_NUMBER() OVER (ORDER BY monetary DESC) AS rn,
        COUNT(*) OVER () AS total_customers,
        SUM(monetary) OVER () AS total_revenue
    FROM customer_ltv
),
tiered AS (
    SELECT
        CASE
            WHEN 100.0 * rn / total_customers <= 1 THEN 'Top 1%'
            WHEN 100.0 * rn / total_customers <= 5 THEN 'Top 1%-5%'
            WHEN 100.0 * rn / total_customers <= 10 THEN 'Top 5%-10%'
            WHEN 100.0 * rn / total_customers <= 20 THEN 'Top 10%-20%'
            ELSE 'Bottom 80%'
        END AS revenue_tier,
        CASE
            WHEN 100.0 * rn / total_customers <= 1 THEN 1
            WHEN 100.0 * rn / total_customers <= 5 THEN 2
            WHEN 100.0 * rn / total_customers <= 10 THEN 3
            WHEN 100.0 * rn / total_customers <= 20 THEN 4
            ELSE 5
        END AS sort_order,
        monetary,
        total_revenue
    FROM ranked
)
SELECT
    revenue_tier,
    COUNT(*) AS customer_count,
    ROUND(SUM(monetary), 2) AS tier_revenue,
    ROUND(100.0 * SUM(monetary) / NULLIF(MAX(total_revenue), 0), 2) AS pct_total_revenue,
    ROUND(AVG(monetary), 2) AS avg_revenue_per_customer
FROM tiered
GROUP BY revenue_tier, sort_order
ORDER BY sort_order;