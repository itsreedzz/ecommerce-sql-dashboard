-- 1. Overall Delivery SLA & Fulfillment Stage Breakdown (delivered orders)
-- Catatan: perbandingan tepat waktu memakai DATE() karena estimated_delivery_date selalu 00:00:00
WITH base AS (
    SELECT
        o.order_id,
        o.order_purchase_timestamp,
        o.order_approved_at,
        o.order_delivered_carrier_date,
        o.order_delivered_customer_date,
        o.order_estimated_delivery_date,
        CASE
            WHEN o.order_delivered_customer_date IS NOT NULL
             AND o.order_estimated_delivery_date IS NOT NULL
            THEN CAST(
                ROUND(JULIANDAY(DATE(o.order_delivered_customer_date)) - JULIANDAY(DATE(o.order_estimated_delivery_date)), 0)
                AS INTEGER
            )
        END AS delay_days
    FROM orders o
    WHERE o.order_status = 'delivered'
)
SELECT
    COUNT(*) AS total_delivered_orders,
    SUM(CASE WHEN order_delivered_customer_date IS NULL THEN 1 ELSE 0 END) AS excluded_null_delivery_date,
    SUM(CASE WHEN delay_days IS NOT NULL THEN 1 ELSE 0 END) AS evaluated_orders,
    ROUND(AVG(CASE WHEN order_approved_at IS NOT NULL THEN (JULIANDAY(order_approved_at) - JULIANDAY(order_purchase_timestamp)) * 24.0 END), 2) AS avg_approval_hours,
    ROUND(AVG(CASE WHEN order_approved_at IS NOT NULL AND order_delivered_carrier_date IS NOT NULL THEN JULIANDAY(order_delivered_carrier_date) - JULIANDAY(order_approved_at) END), 2) AS avg_seller_handoff_days,
    ROUND(AVG(CASE WHEN order_delivered_carrier_date IS NOT NULL AND order_delivered_customer_date IS NOT NULL THEN JULIANDAY(order_delivered_customer_date) - JULIANDAY(order_delivered_carrier_date) END), 2) AS avg_carrier_transit_days,
    ROUND(AVG(CASE WHEN order_delivered_customer_date IS NOT NULL THEN JULIANDAY(order_delivered_customer_date) - JULIANDAY(order_purchase_timestamp) END), 2) AS avg_total_delivery_days,
    ROUND(AVG(CASE WHEN order_estimated_delivery_date IS NOT NULL THEN JULIANDAY(DATE(order_estimated_delivery_date)) - JULIANDAY(DATE(order_purchase_timestamp)) END), 2) AS avg_estimated_days,
    ROUND(AVG(delay_days), 2) AS avg_delay_days,
    SUM(CASE WHEN delay_days <= 0 THEN 1 ELSE 0 END) AS on_time_orders,
    SUM(CASE WHEN delay_days > 0 THEN 1 ELSE 0 END) AS late_orders,
    ROUND(100.0 * SUM(CASE WHEN delay_days <= 0 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN delay_days IS NOT NULL THEN 1 ELSE 0 END), 0), 2) AS on_time_rate_pct,
    ROUND(100.0 * SUM(CASE WHEN delay_days > 0 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN delay_days IS NOT NULL THEN 1 ELSE 0 END), 0), 2) AS late_rate_pct
FROM base;

-- 2. Delivery Delay Bucket vs Review Score & Comment Rate (latest review per order)
WITH latest_review AS (
    SELECT
        order_id,
        review_score,
        has_comment
    FROM (
        SELECT
            order_id,
            review_score,
            has_comment,
            ROW_NUMBER() OVER (
                PARTITION BY order_id
                ORDER BY review_creation_date DESC, review_answer_timestamp DESC, review_id DESC
            ) AS rn
        FROM order_reviews
    )
    WHERE rn = 1
),
bucketed AS (
    SELECT
        CASE
            WHEN delay_days < -7 THEN 'Early (>7 days)'
            WHEN delay_days BETWEEN -7 AND -1 THEN 'Early (1-7 days)'
            WHEN delay_days = 0 THEN 'On Time (0 days)'
            WHEN delay_days BETWEEN 1 AND 3 THEN 'Late 1-3 days'
            WHEN delay_days BETWEEN 4 AND 7 THEN 'Late 4-7 days'
            WHEN delay_days BETWEEN 8 AND 14 THEN 'Late 8-14 days'
            ELSE 'Late 15+ days'
        END AS delay_bucket,
        CASE
            WHEN delay_days < -7 THEN 1
            WHEN delay_days BETWEEN -7 AND -1 THEN 2
            WHEN delay_days = 0 THEN 3
            WHEN delay_days BETWEEN 1 AND 3 THEN 4
            WHEN delay_days BETWEEN 4 AND 7 THEN 5
            WHEN delay_days BETWEEN 8 AND 14 THEN 6
            ELSE 7
        END AS sort_order,
        review_score,
        has_comment
    FROM (
        SELECT
            CAST(
                ROUND(JULIANDAY(DATE(o.order_delivered_customer_date)) - JULIANDAY(DATE(o.order_estimated_delivery_date)), 0)
                AS INTEGER
            ) AS delay_days,
            r.review_score,
            r.has_comment
        FROM orders o
        JOIN latest_review r ON o.order_id = r.order_id
        WHERE o.order_status = 'delivered'
          AND o.order_delivered_customer_date IS NOT NULL
          AND o.order_estimated_delivery_date IS NOT NULL
    )
)
SELECT
    delay_bucket,
    COUNT(*) AS reviewed_orders,
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS pct_orders,
    ROUND(AVG(review_score), 2) AS avg_review_score,
    ROUND(100.0 * SUM(CASE WHEN review_score = 1 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS pct_1_star,
    ROUND(100.0 * SUM(CASE WHEN review_score = 5 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS pct_5_star,
    ROUND(100.0 * SUM(CASE WHEN has_comment = 1 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS pct_with_comment
FROM bucketed
GROUP BY delay_bucket, sort_order
ORDER BY sort_order;

-- 3. Review Score Distribution (1-5 Stars, latest review per delivered order)
WITH latest_review AS (
    SELECT
        order_id,
        review_score,
        has_comment
    FROM (
        SELECT
            order_id,
            review_score,
            has_comment,
            ROW_NUMBER() OVER (
                PARTITION BY order_id
                ORDER BY review_creation_date DESC, review_answer_timestamp DESC, review_id DESC
            ) AS rn
        FROM order_reviews
    )
    WHERE rn = 1
)
SELECT
    r.review_score,
    COUNT(*) AS order_count,
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS pct_orders,
    ROUND(100.0 * SUM(CASE WHEN r.has_comment = 1 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS pct_with_comment,
    ROUND(AVG(JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)), 2) AS avg_delivery_days,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1
                ELSE 0
            END
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS late_rate_pct
FROM orders o
JOIN latest_review r ON o.order_id = r.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
GROUP BY r.review_score
ORDER BY r.review_score;

-- 4. Delivery SLA & Review Score by Customer State (Top 15 states by order volume)
WITH latest_review AS (
    SELECT
        order_id,
        review_score
    FROM (
        SELECT
            order_id,
            review_score,
            ROW_NUMBER() OVER (
                PARTITION BY order_id
                ORDER BY review_creation_date DESC, review_answer_timestamp DESC, review_id DESC
            ) AS rn
        FROM order_reviews
    )
    WHERE rn = 1
)
SELECT
    c.customer_state,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)), 2) AS avg_delivery_days,
    ROUND(AVG(JULIANDAY(DATE(o.order_estimated_delivery_date)) - JULIANDAY(DATE(o.order_purchase_timestamp))), 2) AS avg_estimated_days,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1
                ELSE 0
            END
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS late_rate_pct,
    ROUND(AVG(r.review_score), 2) AS avg_review_score
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id
LEFT JOIN latest_review r ON o.order_id = r.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL
GROUP BY c.customer_state
ORDER BY delivered_orders DESC
LIMIT 15;

-- 5. Monthly Delivery SLA & Review Score Trend (2017-01 s.d. 2018-08)
WITH latest_review AS (
    SELECT
        order_id,
        review_score
    FROM (
        SELECT
            order_id,
            review_score,
            ROW_NUMBER() OVER (
                PARTITION BY order_id
                ORDER BY review_creation_date DESC, review_answer_timestamp DESC, review_id DESC
            ) AS rn
        FROM order_reviews
    )
    WHERE rn = 1
)
SELECT
    strftime('%Y-%m', o.order_purchase_timestamp) AS order_month,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)), 2) AS avg_delivery_days,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN DATE(o.order_delivered_customer_date) <= DATE(o.order_estimated_delivery_date) THEN 1
                ELSE 0
            END
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS on_time_rate_pct,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1
                ELSE 0
            END
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS late_rate_pct,
    ROUND(AVG(r.review_score), 2) AS avg_review_score
FROM orders o
LEFT JOIN latest_review r ON o.order_id = r.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL
  AND strftime('%Y-%m', o.order_purchase_timestamp) BETWEEN '2017-01' AND '2018-08'
GROUP BY strftime('%Y-%m', o.order_purchase_timestamp)
ORDER BY order_month;

-- 6. Same-State vs Cross-State Shipping Impact (order-seller pair level)
WITH order_seller AS (
    SELECT DISTINCT
        oi.order_id,
        oi.seller_id
    FROM order_items oi
),
latest_review AS (
    SELECT
        order_id,
        review_score
    FROM (
        SELECT
            order_id,
            review_score,
            ROW_NUMBER() OVER (
                PARTITION BY order_id
                ORDER BY review_creation_date DESC, review_answer_timestamp DESC, review_id DESC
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
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 2) AS pct_pairs,
    ROUND(AVG(JULIANDAY(o.order_delivered_customer_date) - JULIANDAY(o.order_purchase_timestamp)), 2) AS avg_delivery_days,
    ROUND(
        100.0 * SUM(
            CASE
                WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1
                ELSE 0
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
GROUP BY route_type;

-- 7. Highest Late-Rate High-Volume Sellers (min. 100 delivered orders)
WITH order_seller AS (
    SELECT
        oi.order_id,
        oi.seller_id,
        SUM(oi.price) AS seller_order_revenue
    FROM order_items oi
    GROUP BY oi.order_id, oi.seller_id
),
latest_review AS (
    SELECT
        order_id,
        review_score
    FROM (
        SELECT
            order_id,
            review_score,
            ROW_NUMBER() OVER (
                PARTITION BY order_id
                ORDER BY review_creation_date DESC, review_answer_timestamp DESC, review_id DESC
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
                WHEN DATE(o.order_delivered_customer_date) > DATE(o.order_estimated_delivery_date) THEN 1
                ELSE 0
            END
        ) / NULLIF(COUNT(*), 0),
        2
    ) AS late_rate_pct,
    ROUND(AVG(r.review_score), 2) AS avg_review_score
FROM order_seller os
JOIN orders o ON os.order_id = o.order_id
JOIN sellers s ON os.seller_id = s.seller_id
LEFT JOIN latest_review r ON o.order_id = r.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL
GROUP BY os.seller_id, s.seller_state
HAVING COUNT(*) >= 100
ORDER BY late_rate_pct DESC, delivered_orders DESC
LIMIT 10;