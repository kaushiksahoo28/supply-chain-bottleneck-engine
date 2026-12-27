# KPI Specification

Definitions for every core KPI, simulation measure and SQL view in the project. Views are
defined in `sql/02_bottleneck_views.sql`.

## Shared rules

| Term | Meaning |
|---|---|
| Order item | One row of `fact_order_items`. An order has one to five items. |
| Order | All items with the same `order_id`. Shipping fields are the same on every item of an order. |
| Canceled | `is_canceled = 1`, set when the delivery status is `Shipping canceled`. |
| Shipped | `is_canceled = 0`. |
| Net sales | `order_item_total`: the item's value after discount. |
| Profit | `order_item_profit`. It can be negative, so loss-making items reduce totals. |

- **Canceled orders are excluded from every late rate and every exposed value.** The source
  marks them as "not late" although they were never shipped, so including them would
  understate the late rate.
- **Late rates count each order once.** Multi-item orders carry no extra weight.
- **Sales and profit are summed per item**, so they add up correctly at any level.
- Amounts have no currency symbol because the dataset does not name a currency.
- All values cover orders placed from January 2015 to January 2018.

## Headline KPIs

Source: `vw_kpi_overview`, saved as `outputs/summary/kpi_overview.csv`.

| KPI | Value | Grain | Formula | Canceled orders |
|---|---|---|---|---|
| Order-level late rate | 57.31% | Order | late orders ÷ shipped orders = 36,048 ÷ 62,897 | Excluded |
| Canceled order rate | 4.34% | Order | canceled orders ÷ all orders = 2,855 ÷ 65,752 | Included (this KPI measures them) |
| Exposed net sales | 18.08M | Item, summed | sum of net sales on late orders | Excluded |
| Exposed profit | 2.14M | Item, summed | sum of profit on late orders | Excluded |
| Exposed sales share | 57.14% | Item, summed | exposed net sales ÷ shipped net sales = 18.08M ÷ 31.64M | Excluded |

- **Late** means shipped late: the days from order date to shipping date were more than the
  promised days. The data has no arrival dates, so it cannot show when an order reached the
  customer. In the data this is `late_delivery_risk = 1`, which always matches `delay_days > 0`
  for shipped orders.
- **Exposed** means attached to a late order. It is not proven lost revenue.

## Delay days

| | |
|---|---|
| Definition | How many days later or earlier than promised an order shipped |
| Formula | `days_shipping_actual - days_shipping_scheduled` |
| Grain | Order (the same on every item) |
| Reading | Positive is late, zero is on time, negative is early |
| Source | `fact_order_items.delay_days`; averages in the shipping-mode and region views |
| Exclusions | Canceled orders are excluded from every average |

Actual days count calendar days between the order date and the shipping date. Delay days are
only known after shipping, so they are never a model feature.

## Shipping-mode SLA metrics

Source: `vw_bottleneck_by_shipping_mode`, saved as
`outputs/summary/bottleneck_by_shipping_mode.csv`. Grain: order. Canceled orders excluded.

| Metric | Column | Formula |
|---|---|---|
| Promised days | `scheduled_days` | The one scheduled value each mode has |
| Actual days | `avg_actual_days` | Average of `days_shipping_actual` |
| Average delay | `avg_delay_days` | Average of `delay_days` |
| Delay variance | `delay_variance` | Population variance of `delay_days` |
| Late rate | `late_rate_pct` | Late orders ÷ shipped orders in the mode |

| Shipping mode | Promised days | Actual days | Average delay | Variance | Late rate |
|---|---|---|---|---|---|
| First Class | 1 | 2.00 | 1.00 | 0.00 | 100.00% |
| Second Class | 2 | 4.00 | 2.00 | 2.00 | 79.99% |
| Same Day | 0 | 0.48 | 0.48 | 0.25 | 48.37% |
| Standard Class | 4 | 3.99 | -0.01 | 2.01 | 39.85% |

## Same Day noon cutoff rule

| | |
|---|---|
| Definition | A Same Day order placed at or after 12:00 is predicted late. One placed before 12:00 is predicted on time. |
| Formula | `shipping_mode = 'Same Day' AND order_hour >= 12` |
| Grain | Order |
| Why it works | Every Same Day order ships exactly 12 hours after it is placed. From noon, that falls on the next calendar day, which counts as late. |
| Evidence | 1,759 orders before noon, 0% late; 1,648 orders from noon, 100% late |
| Source | `vw_same_day_by_order_hour`, saved as `outputs/summary/same_day_by_order_hour.csv` |
| Exclusions | Canceled orders |

**Recommended risk score:** the late rate of the order's shipping mode in the training period,
with Same Day split at noon. It was chosen on the validation period and scores 0.777 ROC-AUC on the
test period. Method and results
are in [milestone3_modeling_summary.md](milestone3_modeling_summary.md).

**Caveat:** the cutoff is a result of counting calendar days, not evidence of a dispatch cutoff.
The fixed 12-hour time suggests simulated or simplified data, so test the rule on real shipment
timestamps before using it.

## Scenario A–D: SLA exposure reduction

Source: `src/05_impact_simulation.py`, saved as `outputs/summary/simulation_scenarios.csv`.
Grain: order. Canceled orders excluded.

| Measure | Formula |
|---|---|
| Projected late rate | Orders where `days_shipping_actual` is more than the new promise ÷ shipped orders |
| Late orders removed | Baseline late orders − projected late orders |
| Exposed net sales removed | Baseline exposed net sales − projected exposed net sales |
| Exposed profit removed | Baseline exposed profit − projected exposed profit |
| Low and high | Smallest and largest late-rate reduction in any full calendar quarter |

| Scenario | New promise | Late rate | Late orders removed | Exposed net sales removed | Exposed profit removed |
|---|---|---|---|---|---|
| A | First Class 1 to 2 days | 42.05% | 9,602 | 4.86M | 0.62M |
| B | Second Class 2 to 4 days | 49.53% | 4,895 | 2.45M | 0.29M |
| C | A and B together | 34.26% | 14,497 | 7.31M | 0.90M |
| D | Standard Class 4 to 5 days | 45.46% | 7,458 | 3.72M | 0.44M |

**This is promise alignment, not cost savings.** Actual shipping times do not change, the data
has no shipping costs, and customers' reaction to longer promises is not modeled.

## SQL view reference

| View | One row per | Purpose | Saved as |
|---|---|---|---|
| `vw_shipped_orders` | Shipped order | Helper for the other views. Combines items into orders and removes canceled orders. | Not exported |
| `vw_kpi_overview` | Whole dataset | Headline KPIs. The `total_` and `canceled_` columns include canceled orders. | `kpi_overview.csv` |
| `vw_bottleneck_by_shipping_mode` | Shipping mode | Promised and actual days, late rate, exposed value | `bottleneck_by_shipping_mode.csv` |
| `vw_bottleneck_by_market_region` | Market and region | Late rate, average delay, exposed value | `bottleneck_by_market_region.csv` |
| `vw_bottleneck_by_category` | Department and category | Late rate and exposed value | `bottleneck_by_category.csv` |
| `vw_monthly_late_trend` | Order month | Orders, items and net sales per order, late rate, exposed value | `monthly_late_trend.csv` |
| `vw_same_day_by_order_hour` | Hour of day, 0 to 23 | Shipped orders, late orders and late rate of Same Day orders by the hour they were placed | `same_day_by_order_hour.csv` |
| `vw_monthly_late_change` | Order month | Change in shipped orders and late rate from the month before | `monthly_late_change.csv` |
| `vw_category_rank_by_department` | Category | Rank by exposed net sales within its department, and its share of the department | `category_rank_by_department.csv` |

**Month-over-month change** (`vw_monthly_late_change`)

| Column | Formula |
|---|---|
| `shipped_orders_change` | Shipped orders − shipped orders in the month before |
| `shipped_orders_change_pct` | `shipped_orders_change` ÷ shipped orders in the month before |
| `late_rate_change_pp` | Late rate − late rate in the month before, in percentage points |

- The first month has no earlier month, so its previous and change columns are empty.
- The late-rate change is rounded after subtracting, so it can differ by 0.01 from the
  difference between the two rounded rates.

**Category rank** (`vw_category_rank_by_department`)

| Column | Formula |
|---|---|
| `rank_in_department` | Position by exposed net sales within the department. 1 is the highest, and ties share a rank. |
| `share_of_department_pct` | Category exposed net sales ÷ department exposed net sales |

**Notes**

- **Category order counts do not add up to the total**, because an order with several
  categories counts once in each. Sales and profit do add up.
- Group categories by `category_id`, not by name. Two categories are both called
  `Electronics`.
