# Project Plan: End-to-End Supply Chain Delivery Bottleneck & Late-Delivery Risk Engine

## Goal

More than half of orders ship later than promised. The project answers three questions:

1. **Where is the bottleneck?** Find which shipping modes, regions and products ship late, and
   whether the cause is slow shipping or an unrealistic promise.
2. **What is exposed?** Measure the net sales and profit attached to late orders. This is not
   proven lost revenue.
3. **Which orders are at risk?** Score the risk of shipping late, using only information known
   when the order is placed.

Definitions are in the [KPI specification](KPI_SPEC.md). Results are in the
[executive memo](../outputs/summary/executive_memo.md).

## Method

| Step | Approach |
|---|---|
| Clean | Python and pandas. Every change is recorded in the [cleaning log](cleaning_log.md). |
| Store | MySQL 8 star schema with one row per order item. Late rates count each order once. |
| Analyze | SQL views by shipping mode, region, category, month and hour of day |
| Predict | Fit on 2015 and 2016, choose the model on January to June 2017, and score it once on July 2017 onward. A more complex model must clearly beat a simpler one. |
| Simulate | Recount late orders under four new promises. The data has no shipping costs, so results show exposure removed, not savings. |
| Report | Matplotlib charts, executive memo and a Power BI dashboard |
| Check | pytest for every stage |

## Milestones

All five are complete.

| Milestone | Main files | Done when |
|---|---|---|
| 1. Audit and cleaning | `src/01_data_audit.py`, `src/02_clean_data.py` | All rows are kept, sales and profit match the raw file, and no direct PII remains |
| 2. MySQL star schema and views | `sql/`, `src/03_load_mysql.py` | Totals and every view match the cleaned CSV, with no orphan keys |
| 3. Risk model and simulation | `src/04_risk_model.py`, `src/05_impact_simulation.py` | No post-order data reaches the model, and the test period has no part in choosing it |
| 4. Charts, memo, exports and dashboard | `src/06_generate_charts.py`, `src/07_export_powerbi.py`, `dashboard/` | Exports hold no PII, and memo figures match the saved results |
| 5. Documentation | `README.md`, `docs/KPI_SPEC.md` | The project rebuilds from the raw CSV using only the README |

## Data rules

**Reading and cleaning**

- Read the main CSV with `encoding="latin-1"`, and never modify the raw files.
- Trim every text column that is kept.
- Keep one column of each identical pair, and drop empty or constant columns.
- Join on category ID, never on name, because two categories are both called `Electronics`.

**Canceled orders**

- Keep the rows and flag them with `is_canceled`. The source marks them as not late.
- Leave them out of late rates, exposed value and model training.

**Personal data**

- Drop customer names, email, password, street, city, zipcode, latitude and longitude.
- Use the source customer ID for internal joins only. MySQL and the exports hold a generated
  `customer_key` instead.

**Model leakage**

- Never use actual shipping days, delivery status, order status, the shipping date, or anything
  derived from them as a feature.
- Never use customer or order IDs as features.
- Use `is_canceled` only to filter rows.
- Calculate historical late rates from the fitting period only.
