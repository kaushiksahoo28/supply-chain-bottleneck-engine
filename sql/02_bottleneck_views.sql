-- Milestone 2: analytical bottleneck views. Safe to re-run.
--
-- Shared definitions:
--   shipped    is_canceled = 0. Canceled orders are excluded from every late rate
--              and every exposed value.
--   late rate  late orders / shipped orders, counting each order once.
--   net sales  order_item_total (after discount).
--   exposed    net sales or profit on late orders. It is not proven lost revenue.
--              Profit is net, so loss-making items reduce exposed profit.

USE supply_chain;

-- Helper: one row per shipped order. Delivery fields are the same on every item
-- of an order, so MAX() only collapses the repeats.
CREATE OR REPLACE VIEW vw_shipped_orders AS
SELECT
    order_id,
    MAX(order_date_key)        AS order_date_key,
    MAX(order_hour)            AS order_hour,
    MAX(shipping_mode_key)     AS shipping_mode_key,
    MAX(destination_key)       AS destination_key,
    MAX(days_shipping_actual)  AS days_shipping_actual,
    MAX(delay_days)            AS delay_days,
    MAX(late_delivery_risk)    AS is_late,
    COUNT(*)                   AS item_count,
    SUM(order_item_total)      AS net_sales,
    SUM(order_item_profit)     AS profit
FROM fact_order_items
WHERE is_canceled = 0
GROUP BY order_id;

CREATE OR REPLACE VIEW vw_kpi_overview AS
SELECT
    a.total_orders,
    a.total_items,
    a.total_net_sales,
    a.total_profit,
    a.canceled_orders,
    ROUND(100 * a.canceled_orders / a.total_orders, 2)       AS canceled_rate_pct,
    s.shipped_orders,
    s.shipped_net_sales,
    s.shipped_profit,
    s.late_orders,
    ROUND(100 * s.late_orders / s.shipped_orders, 2)         AS late_rate_pct,
    s.exposed_net_sales,
    s.exposed_profit,
    ROUND(100 * s.exposed_net_sales / s.shipped_net_sales, 2) AS exposed_sales_share_pct
FROM (
    SELECT
        COUNT(DISTINCT order_id)                                AS total_orders,
        COUNT(*)                                                AS total_items,
        SUM(order_item_total)                                   AS total_net_sales,
        SUM(order_item_profit)                                  AS total_profit,
        COUNT(DISTINCT CASE WHEN is_canceled = 1 THEN order_id END) AS canceled_orders
    FROM fact_order_items
) AS a
CROSS JOIN (
    SELECT
        COUNT(*)                                          AS shipped_orders,
        SUM(net_sales)                                    AS shipped_net_sales,
        SUM(profit)                                       AS shipped_profit,
        SUM(is_late)                                      AS late_orders,
        SUM(CASE WHEN is_late = 1 THEN net_sales ELSE 0 END) AS exposed_net_sales,
        SUM(CASE WHEN is_late = 1 THEN profit ELSE 0 END)    AS exposed_profit
    FROM vw_shipped_orders
) AS s;

CREATE OR REPLACE VIEW vw_bottleneck_by_shipping_mode AS
SELECT
    m.shipping_mode,
    COUNT(*)                                               AS shipped_orders,
    m.days_shipping_scheduled                              AS scheduled_days,
    ROUND(AVG(o.days_shipping_actual), 2)                  AS avg_actual_days,
    ROUND(AVG(o.delay_days), 2)                            AS avg_delay_days,
    ROUND(VAR_POP(o.delay_days), 2)                        AS delay_variance,
    SUM(o.is_late)                                         AS late_orders,
    ROUND(100 * AVG(o.is_late), 2)                         AS late_rate_pct,
    SUM(CASE WHEN o.is_late = 1 THEN o.net_sales ELSE 0 END) AS exposed_net_sales,
    SUM(CASE WHEN o.is_late = 1 THEN o.profit ELSE 0 END)    AS exposed_profit
FROM vw_shipped_orders AS o
JOIN dim_shipping_mode AS m ON m.shipping_mode_key = o.shipping_mode_key
GROUP BY m.shipping_mode_key, m.shipping_mode, m.days_shipping_scheduled;

CREATE OR REPLACE VIEW vw_bottleneck_by_market_region AS
SELECT
    d.market,
    d.order_region,
    COUNT(*)                                               AS shipped_orders,
    ROUND(AVG(o.delay_days), 2)                            AS avg_delay_days,
    SUM(o.is_late)                                         AS late_orders,
    ROUND(100 * AVG(o.is_late), 2)                         AS late_rate_pct,
    SUM(CASE WHEN o.is_late = 1 THEN o.net_sales ELSE 0 END) AS exposed_net_sales,
    SUM(CASE WHEN o.is_late = 1 THEN o.profit ELSE 0 END)    AS exposed_profit
FROM vw_shipped_orders AS o
JOIN dim_order_destination AS d ON d.destination_key = o.destination_key
GROUP BY d.market, d.order_region;

-- An order with several categories counts once in each of them, so shipped_orders
-- does not add up to the overall total. Sales and profit do add up.
CREATE OR REPLACE VIEW vw_bottleneck_by_category AS
SELECT
    p.department_id,
    p.department_name,
    p.category_id,
    p.category_name,
    COUNT(DISTINCT f.order_id)                             AS shipped_orders,
    COUNT(DISTINCT CASE WHEN f.late_delivery_risk = 1 THEN f.order_id END)
                                                           AS late_orders,
    ROUND(100 * COUNT(DISTINCT CASE WHEN f.late_delivery_risk = 1 THEN f.order_id END)
        / COUNT(DISTINCT f.order_id), 2)                   AS late_rate_pct,
    SUM(CASE WHEN f.late_delivery_risk = 1 THEN f.order_item_total ELSE 0 END)
                                                           AS exposed_net_sales,
    SUM(CASE WHEN f.late_delivery_risk = 1 THEN f.order_item_profit ELSE 0 END)
                                                           AS exposed_profit
FROM fact_order_items AS f
JOIN dim_product AS p ON p.product_id = f.product_id
WHERE f.is_canceled = 0
GROUP BY p.department_id, p.department_name, p.category_id, p.category_name;

-- Months are based on the order date.
CREATE OR REPLACE VIEW vw_monthly_late_trend AS
SELECT
    d.order_month,
    COUNT(*)                                               AS shipped_orders,
    ROUND(AVG(o.item_count), 2)                            AS items_per_order,
    ROUND(AVG(o.net_sales), 2)                             AS net_sales_per_order,
    SUM(o.is_late)                                         AS late_orders,
    ROUND(100 * AVG(o.is_late), 2)                         AS late_rate_pct,
    SUM(CASE WHEN o.is_late = 1 THEN o.net_sales ELSE 0 END) AS exposed_net_sales,
    SUM(CASE WHEN o.is_late = 1 THEN o.profit ELSE 0 END)    AS exposed_profit
FROM vw_shipped_orders AS o
JOIN dim_date AS d ON d.date_key = o.order_date_key
GROUP BY d.order_month;

-- Same Day orders by the hour they were placed. Shows the noon cutoff.
CREATE OR REPLACE VIEW vw_same_day_by_order_hour AS
SELECT
    o.order_hour,
    COUNT(*)                                               AS shipped_orders,
    SUM(o.is_late)                                         AS late_orders,
    ROUND(100 * AVG(o.is_late), 2)                         AS late_rate_pct
FROM vw_shipped_orders AS o
JOIN dim_shipping_mode AS m ON m.shipping_mode_key = o.shipping_mode_key
WHERE m.shipping_mode = 'Same Day'
GROUP BY o.order_hour;

-- Change from the previous order month. The first month has nothing to compare with,
-- so its previous and change columns are NULL. Rates are subtracted before rounding.
CREATE OR REPLACE VIEW vw_monthly_late_change AS
WITH monthly AS (
    SELECT
        order_month,
        shipped_orders,
        100 * late_orders / shipped_orders                 AS late_rate
    FROM vw_monthly_late_trend
),
with_previous AS (
    SELECT
        order_month,
        shipped_orders,
        late_rate,
        LAG(shipped_orders) OVER (ORDER BY order_month)    AS previous_shipped_orders,
        LAG(late_rate) OVER (ORDER BY order_month)         AS previous_late_rate
    FROM monthly
)
SELECT
    order_month,
    shipped_orders,
    previous_shipped_orders,
    shipped_orders - previous_shipped_orders               AS shipped_orders_change,
    ROUND(100 * (shipped_orders - previous_shipped_orders)
        / previous_shipped_orders, 2)                      AS shipped_orders_change_pct,
    ROUND(late_rate, 2)                                    AS late_rate_pct,
    ROUND(previous_late_rate, 2)                           AS previous_late_rate_pct,
    ROUND(late_rate - previous_late_rate, 2)               AS late_rate_change_pp
FROM with_previous;

-- Rank 1 is the category with the most exposed net sales in its department.
CREATE OR REPLACE VIEW vw_category_rank_by_department AS
SELECT
    department_id,
    department_name,
    category_id,
    category_name,
    exposed_net_sales,
    RANK() OVER (
        PARTITION BY department_id ORDER BY exposed_net_sales DESC
    )                                                      AS rank_in_department,
    SUM(exposed_net_sales) OVER (PARTITION BY department_id)
                                                           AS department_exposed_net_sales,
    ROUND(100 * exposed_net_sales
        / SUM(exposed_net_sales) OVER (PARTITION BY department_id), 2)
                                                           AS share_of_department_pct
FROM vw_bottleneck_by_category;
