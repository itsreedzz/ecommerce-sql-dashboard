-- 1. Executive KPI Summary (delivered orders only, aggregated separately to prevent fan-out)
WITH order_stats AS (
    SELECT
        COUNT(DISTINCT o.order_id) AS delivered_orders,
        COUNT(DISTINCT c.customer_unique_id) AS unique_customers
    FROM orders o
    JOIN customers c ON o.customer_id = c.customer_id
    WHERE o.order_status = 'delivered'
),
item_stats AS (
    SELECT
        COUNT(*) AS total_items_sold,
        COALESCE(SUM(oi.price), 0) AS total_item_revenue,
        COALESCE(SUM(oi.freight_value), 0) AS total_freight
    FROM order_items oi
    JOIN orders o ON oi.order_id = o.order_id
    WHERE o.order_status = 'delivered'
),
payment_stats AS (
    SELECT
        COALESCE(SUM(op.payment_value), 0) AS total_payment_value
    FROM order_payments op
    JOIN orders o ON op.order_id = o.order_id
    WHERE o.order_status = 'delivered'
      AND op.payment_value > 0
)
SELECT
    os.delivered_orders,
    os.unique_customers,
    its.total_items_sold,
    ROUND(its.total_item_revenue, 2) AS total_item_revenue,
    ROUND(its.total_freight, 2) AS total_freight,
    ROUND(its.total_item_revenue + its.total_freight, 2) AS total_gmv_incl_freight,
    ROUND(ps.total_payment_value, 2) AS total_payment_value,
    ROUND(its.total_item_revenue / NULLIF(os.delivered_orders, 0), 2) AS aov_item_revenue,
    ROUND(ps.total_payment_value / NULLIF(os.delivered_orders, 0), 2) AS aov_payment,
    ROUND(1.0 * its.total_items_sold / NULLIF(os.delivered_orders, 0), 2) AS avg_items_per_order
FROM order_stats os
CROSS JOIN item_stats its
CROSS JOIN payment_stats ps;

-- 2. Monthly Revenue Trend, AOV & MoM Growth (CTE + LAG + Running Total)
WITH monthly AS (
    SELECT
        strftime('%Y-%m', o.order_purchase_timestamp) AS order_month,
        COUNT(DISTINCT o.order_id) AS total_orders,
        ROUND(SUM(COALESCE(oi.price, 0)), 2) AS item_revenue,
        ROUND(SUM(COALESCE(oi.price, 0) + COALESCE(oi.freight_value, 0)), 2) AS gmv_incl_freight,
        ROUND(SUM(COALESCE(oi.price, 0)) / NULLIF(COUNT(DISTINCT o.order_id), 0), 2) AS aov_item_revenue
    FROM orders o
    LEFT JOIN order_items oi ON o.order_id = oi.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY strftime('%Y-%m', o.order_purchase_timestamp)
),
with_lag AS (
    SELECT
        order_month,
        total_orders,
        item_revenue,
        gmv_incl_freight,
        aov_item_revenue,
        LAG(item_revenue) OVER (ORDER BY order_month) AS prev_month_revenue,
        LAG(total_orders) OVER (ORDER BY order_month) AS prev_month_orders,
        ROUND(
            SUM(item_revenue) OVER (
                ORDER BY order_month
                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
            ),
            2
        ) AS cumulative_revenue
    FROM monthly
)
SELECT
    order_month,
    total_orders,
    item_revenue,
    gmv_incl_freight,
    aov_item_revenue,
    ROUND(100.0 * (item_revenue - prev_month_revenue) / NULLIF(prev_month_revenue, 0), 2) AS mom_revenue_pct,
    ROUND(100.0 * (total_orders - prev_month_orders) / NULLIF(prev_month_orders, 0), 2) AS mom_orders_pct,
    cumulative_revenue
FROM with_lag
ORDER BY order_month;

-- 3. Top 15 Product Categories by Item Revenue & Share of Total Revenue
WITH category_sales AS (
    SELECT
        COALESCE(t.product_category_name_english, p.product_category_name, 'uncategorized') AS category,
        COUNT(*) AS items_sold,
        COUNT(DISTINCT o.order_id) AS total_orders,
        SUM(oi.price) AS item_revenue,
        AVG(oi.price) AS avg_item_price
    FROM order_items oi
    JOIN orders o ON oi.order_id = o.order_id
    LEFT JOIN products p ON oi.product_id = p.product_id
    LEFT JOIN category_translation t ON p.product_category_name = t.product_category_name
    WHERE o.order_status = 'delivered'
    GROUP BY COALESCE(t.product_category_name_english, p.product_category_name, 'uncategorized')
)
SELECT
    RANK() OVER (ORDER BY item_revenue DESC) AS revenue_rank,
    category,
    items_sold,
    total_orders,
    ROUND(item_revenue, 2) AS item_revenue,
    ROUND(avg_item_price, 2) AS avg_item_price,
    ROUND(100.0 * item_revenue / NULLIF(SUM(item_revenue) OVER (), 0), 2) AS revenue_share_pct
FROM category_sales
ORDER BY item_revenue DESC
LIMIT 15;

-- 4. Top 10 Customer States by Revenue & Freight Ratio
SELECT
    c.customer_state,
    COUNT(DISTINCT o.order_id) AS total_orders,
    COUNT(DISTINCT c.customer_unique_id) AS unique_customers,
    ROUND(SUM(COALESCE(oi.price, 0)), 2) AS item_revenue,
    ROUND(SUM(COALESCE(oi.price, 0)) / NULLIF(COUNT(DISTINCT o.order_id), 0), 2) AS aov_item_revenue,
    ROUND(SUM(COALESCE(oi.freight_value, 0)) / NULLIF(COUNT(DISTINCT o.order_id), 0), 2) AS avg_freight_per_order,
    ROUND(100.0 * SUM(COALESCE(oi.freight_value, 0)) / NULLIF(SUM(COALESCE(oi.price, 0)), 0), 2) AS freight_to_price_pct
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
LEFT JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status = 'delivered'
GROUP BY c.customer_state
ORDER BY item_revenue DESC
LIMIT 10;

-- 5. Payment Method Breakdown (delivered orders, payment_value > 0)
WITH payment_stats AS (
    SELECT
        op.payment_type,
        COUNT(*) AS payment_transactions,
        COUNT(DISTINCT op.order_id) AS orders_using_method,
        SUM(op.payment_value) AS total_payment_value,
        AVG(op.payment_installments) AS avg_installments
    FROM order_payments op
    JOIN orders o ON op.order_id = o.order_id
    WHERE o.order_status = 'delivered'
      AND op.payment_value > 0
    GROUP BY op.payment_type
)
SELECT
    payment_type,
    payment_transactions,
    orders_using_method,
    ROUND(total_payment_value, 2) AS total_payment_value,
    ROUND(avg_installments, 2) AS avg_installments,
    ROUND(100.0 * total_payment_value / NULLIF(SUM(total_payment_value) OVER (), 0), 2) AS value_share_pct
FROM payment_stats
ORDER BY total_payment_value DESC;

-- 6. Order & Revenue Pattern by Day of Week
SELECT
    CAST(strftime('%w', o.order_purchase_timestamp) AS INTEGER) AS dow_num,
    CASE strftime('%w', o.order_purchase_timestamp)
        WHEN '0' THEN 'Sun'
        WHEN '1' THEN 'Mon'
        WHEN '2' THEN 'Tue'
        WHEN '3' THEN 'Wed'
        WHEN '4' THEN 'Thu'
        WHEN '5' THEN 'Fri'
        WHEN '6' THEN 'Sat'
    END AS day_of_week,
    COUNT(DISTINCT o.order_id) AS total_orders,
    ROUND(SUM(COALESCE(oi.price, 0)), 2) AS item_revenue,
    ROUND(SUM(COALESCE(oi.price, 0)) / NULLIF(COUNT(DISTINCT o.order_id), 0), 2) AS aov_item_revenue
FROM orders o
LEFT JOIN order_items oi ON o.order_id = oi.order_id
WHERE o.order_status = 'delivered'
GROUP BY dow_num, day_of_week
ORDER BY dow_num;