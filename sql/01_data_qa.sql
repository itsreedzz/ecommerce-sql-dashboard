-- 1. Row count semua tabel
SELECT 'customers' AS table_name, COUNT(*) AS row_count FROM customers
UNION ALL SELECT 'orders', COUNT(*) FROM orders
UNION ALL SELECT 'order_items', COUNT(*) FROM order_items
UNION ALL SELECT 'order_payments', COUNT(*) FROM order_payments
UNION ALL SELECT 'order_reviews', COUNT(*) FROM order_reviews
UNION ALL SELECT 'products', COUNT(*) FROM products
UNION ALL SELECT 'sellers', COUNT(*) FROM sellers
UNION ALL SELECT 'category_translation', COUNT(*) FROM category_translation;

-- 2. Rentang tanggal dan jumlah pelanggan unik
SELECT
    MIN(o.order_purchase_timestamp) AS first_order_at,
    MAX(o.order_purchase_timestamp) AS last_order_at,
    COUNT(DISTINCT o.order_id) AS total_orders,
    COUNT(DISTINCT c.customer_unique_id) AS unique_customers
FROM orders o
JOIN customers c ON o.customer_id = c.customer_id;

-- 3. Distribusi status pesanan
SELECT
    order_status,
    COUNT(*) AS total_orders,
    ROUND(100.0 * COUNT(*) / NULLIF((SELECT COUNT(*) FROM orders), 0), 2) AS pct_orders
FROM orders
GROUP BY order_status
ORDER BY total_orders DESC;

-- 4. Null check kolom tanggal penting pada order berstatus delivered
SELECT
    COUNT(*) AS delivered_orders,
    SUM(CASE WHEN order_approved_at IS NULL THEN 1 ELSE 0 END) AS null_approved_at,
    SUM(CASE WHEN order_delivered_carrier_date IS NULL THEN 1 ELSE 0 END) AS null_carrier_date,
    SUM(CASE WHEN order_delivered_customer_date IS NULL THEN 1 ELSE 0 END) AS null_customer_date
FROM orders
WHERE order_status = 'delivered';

-- 5. Cek kardinalitas / duplikasi (penting untuk mencegah fan-out saat JOIN)
SELECT 'orders_with_multiple_payments' AS check_name, COUNT(*) AS cnt
FROM (SELECT order_id FROM order_payments GROUP BY order_id HAVING COUNT(*) > 1)
UNION ALL
SELECT 'orders_with_multiple_reviews', COUNT(*)
FROM (SELECT order_id FROM order_reviews GROUP BY order_id HAVING COUNT(*) > 1)
UNION ALL
SELECT 'duplicate_review_ids', COUNT(*)
FROM (SELECT review_id FROM order_reviews GROUP BY review_id HAVING COUNT(*) > 1);

-- 6. Cek kelengkapan relasi produk & terjemahan kategori
SELECT
    COUNT(*) AS total_products,
    SUM(CASE WHEN p.product_category_name IS NULL THEN 1 ELSE 0 END) AS null_category_pt,
    SUM(CASE WHEN p.product_category_name IS NOT NULL AND t.product_category_name_english IS NULL THEN 1 ELSE 0 END) AS missing_translation_en
FROM products p
LEFT JOIN category_translation t
    ON p.product_category_name = t.product_category_name;

-- 7. Sanity check nilai numerik
SELECT 'invalid_item_price' AS check_name, COUNT(*) AS cnt FROM order_items WHERE price <= 0 OR price IS NULL
UNION ALL SELECT 'negative_freight_value', COUNT(*) FROM order_items WHERE freight_value < 0 OR freight_value IS NULL
UNION ALL SELECT 'non_positive_payment', COUNT(*) FROM order_payments WHERE payment_value <= 0 OR payment_value IS NULL
UNION ALL SELECT 'invalid_review_score', COUNT(*) FROM order_reviews WHERE review_score NOT BETWEEN 1 AND 5 OR review_score IS NULL;