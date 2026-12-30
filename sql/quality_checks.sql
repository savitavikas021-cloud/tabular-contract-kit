-- SQLite example: run structural validation first with tabular-contract.
-- Independent relational gate: product dimension keys, unmatched keys and
-- stable semantic-layer summaries. No raw identifiers in the quality output.
CREATE VIEW product_key_errors AS
SELECT 'duplicate_product_key' AS rule, COALESCE(SUM(n - 1), 0) AS violations
FROM (SELECT product_id, COUNT(*) AS n FROM dim_product GROUP BY product_id HAVING COUNT(*) > 1)
UNION ALL
SELECT 'missing_product_key', COUNT(*) FROM dim_product WHERE product_id IS NULL OR TRIM(product_id) = '';

CREATE VIEW fact_reference_errors AS
SELECT 'unmatched_product', COUNT(*)
FROM fact_order AS f
WHERE NOT EXISTS (SELECT 1 FROM dim_product AS p WHERE p.product_id = f.product_id);

CREATE VIEW data_quality AS
SELECT * FROM product_key_errors
UNION ALL
SELECT * FROM fact_reference_errors;

-- Use a view only after both contract and relational gates pass.
CREATE VIEW reporting_orders AS
SELECT f.order_id, f.line_id, f.order_date, f.product_id, p.category,
       f.region, f.quantity, f.unit_price_cents, f.is_returned,
       f.quantity * f.unit_price_cents AS line_revenue_cents
FROM fact_order f JOIN dim_product p ON p.product_id = f.product_id;
