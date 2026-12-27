# Project Plan: End-to-End Supply Chain Delivery Bottleneck & Late-Delivery Risk Engine

This is the single blueprint for the project. Audit evidence is in
`docs/milestone1_audit_summary.txt`. Figures marked † come from
a planning check on the raw data and are not in the audit report. The milestone that
uses each one must reproduce it.

## 1. Business Problem & Goal

More than half of shipped orders arrive late. The project answers three questions:

1. **Where is the bottleneck?** Find which shipping modes, regions and
   products drive late delivery, and whether the cause is slow shipping or an
   unrealistic delivery promise.
2. **What is exposed?** Quantify the net sales and profit tied to late orders.
3. **Which orders are at risk?** Score late-delivery risk before shipment, using
   only information known at that point.

**Starting evidence (canceled shipments excluded)**

| Measure | Value |
|---|---|
| Late rate, order items / orders | 57.29% / 57.31% † |
| Net sales on late items | 18.08M of 31.64M † |
| Profit on late items | 2.14M of 3.81M † |
| Late rate by mode: First / Second / Same Day / Standard | 100% / 79.8% / 47.9% / 39.8% † |
| Late rate by market (five markets) | 56.8% to 57.7% † |

First Class promises 1 day and always takes 2 †. The working hypothesis is that
the bottleneck is the delivery promise for each mode, not geography. Milestone 2 tests it.

"Exposed" means value attached to late orders. It is not proven lost revenue.

## 2. Tech Stack & Rules

| Area | Choice |
|---|---|
| Processing and modeling | Python, pandas, scikit-learn |
| Warehouse | MySQL 8 star schema, credentials in a git-ignored `.env` |
| Testing | pytest |
| Charts | Matplotlib |
| BI | Power BI project fed by CSV exports |

- **No PII in exports, charts or docs.** Exports identify customers only by a
  generated `customer_key`.
- **No post-order feature leakage** in the risk model (section 4).
- **Every script is run, or covered by pytest, before its milestone closes.**
- **Raw files are never modified.**

## 3. Roadmap

**All five milestones are complete.**

A milestone closes only when every item in its gate passes and the owner approves.

### Milestone 1: Audit & Cleaning (complete)

| Deliverable | Status |
|---|---|
| `src/01_data_audit.py`, `docs/milestone1_audit_summary.txt` | Done (Part A) |
| `src/02_clean_data.py` → `data/processed/orders_clean.csv` | Done (Part B) |
| `docs/cleaning_log.md`: each change, reason and row/column impact | Done (Part B) |
| `tests/test_cleaning.py` | Done (Part B) |

**Gate**
- 180,519 rows in and out, with `Order Item Id` unique.
- 34 of the 53 source columns kept, plus documented derived columns.
- No direct PII, untrimmed text or identical column pairs remain.
- Both dates are parsed, and no order ships before it was placed.
- 7,754 rows have `is_canceled = 1`.
- Total sales and profit match the raw file.
- `pytest` passes.

### Milestone 2: MySQL Star Schema & Bottleneck Views (complete)

| Deliverable | Content |
|---|---|
| `sql/01_schema.sql` | `fact_order_items` plus `dim_date`, `dim_customer`, `dim_product`, `dim_order_destination`, `dim_shipping_mode` |
| `src/03_load_mysql.py` | Repeatable load from the cleaned CSV |
| `sql/02_bottleneck_views.sql` | Late rate, delay days and exposed value by mode, region, product and month |
| `tests/test_mysql.py` | Reconciliation checks |

The fact table has one row per order item. Late rates are counted per distinct order, so
multi-item orders are not over-weighted. Sales and profit are summed per item.

**Gate**
- The fact table has 180,519 rows and no orphan keys.
- Loading twice gives the same result.
- Sales and profit totals match the cleaned CSV.
- Every late-rate view excludes canceled rows and reproduces 57.31% overall.

### Milestone 3: Risk Model & Business Impact Simulation (complete)

| Deliverable | Content |
|---|---|
| `src/04_risk_model.py` | One row per order, time-based split, saved metrics |
| `src/05_impact_simulation.py` | Late rate, exposed sales and exposed profit under each scenario |
| `docs/milestone3_modeling_summary.md` | Method, results and limits (generated) |
| `outputs/summary/`: `model_metrics.csv`, `feature_importance.csv`, `simulation_scenarios.csv` | Saved results |
| `tests/test_modeling.py` | Leakage, split and output checks |

- **Split:** train on 2015–2016, tune on January–June 2017, test on July 2017 onward.
  Results are also reported before and after October 2017, when items per order fell
  from about 3 to 1.
- **Baselines:** a shipping-mode-only model, and the same model with a Same Day noon cutoff.
- **Scenarios:** reset the promised days for First Class (2), Second Class (4), both, and
  Standard Class (5). Routes are left out because Milestone 2 found no significant
  regional differences.

**Gate**
- An automated test fails if a banned column, or anything derived from one, is
  used as a feature.
- No order appears in more than one split.
- ROC-AUC, PR-AUC and calibration are reported against both baselines. If the
  model does not beat shipping mode alone, the report says so, and the simpler
  model is used.
- Each scenario lists its assumptions and a low-to-high range.

The data has no shipping costs, so scenarios show exposure removed, not net savings.

### Milestone 4: Charts, Executive Memo & Exports (complete)

| Deliverable | Content |
|---|---|
| `src/06_generate_charts.py` → `outputs/charts/` | Six charts: shipping modes, Same Day noon cutoff, regions, model comparison, simulation, monthly trend |
| `src/07_export_powerbi.py` → `data/processed/powerbi/` | Star-schema CSVs for Power BI (git-ignored) |
| `src/07_export_powerbi.py` → `outputs/summary/` | Small aggregated CSVs, tracked by git |
| `outputs/summary/executive_memo.md` | Findings, recommendation, scenarios and next steps |
| `dashboard/` | Three-page Power BI project built on the CSV exports, with screenshots |
| `tests/test_exports.py` | PII, completeness, reconciliation and memo checks |
| `tests/test_dashboard.py` | Dashboard fields, PII and data-cache checks |

**Gate**
- An automated scan finds no PII columns in any export.
- Export totals match MySQL.
- Every number in the memo traces to a view or script output.
- Charts are readable at report size.

### Milestone 5: Documentation & Reproducibility (complete)

| Deliverable | Content |
|---|---|
| `README.md` | Findings, charts, setup, run order and limitations |
| `docs/KPI_SPEC.md` | Definition, grain, formula, source and exclusions for each KPI and view |
| `requirements.txt`, `.env.example` | Pinned packages and blank credential template |
| `tests/test_docs.py` | Link and headline-figure checks |

**Gate**
- A fresh virtual environment and empty database rebuild everything from the raw
  CSV using only the README.
- All tests pass, and rebuilt KPIs match the published ones.
- No secrets, PII or raw data are tracked by git.

## 4. Key Data Risks & Handling Rules

| Risk | Rule |
|---|---|
| File encoding | Always read the main CSV with `encoding="latin-1"`. |
| 7,754 canceled rows have `Late_delivery_risk = 0` | Keep the rows and flag them `is_canceled`. Exclude them from late-rate KPIs, exposed value and model training. |
| 6 columns with stray spaces: `Category Name`, `Customer Street`, `Department Name`, `Order Region`, `Product Image`, `Product Name` | Trim every text column that is kept. |
| 7 identical column pairs | Keep one of each (see below). |
| Direct PII: customer email, first name, last name, password, street | Drop during cleaning. |
| Indirect PII: customer city, zipcode, latitude, longitude | Drop during cleaning. |
| Indirect PII: `Customer Id` | Keep for internal joins only. Export `customer_key` instead. |
| `Product Description` (empty), `Product Status` (constant), `Order Zipcode` (86.24% missing), `Product Image` (no analytical use) | Drop during cleaning. |
| `Electronics` has two category IDs † | Join on category ID, never on name. |

**Identical pairs**

| Keep | Drop |
|---|---|
| `Order Profit Per Order` | `Benefit per order` |
| `Order Item Total` | `Sales per customer` |
| `Category Id` | `Product Category Id` |
| `Customer Id` | `Order Customer Id` |
| `Product Card Id` | `Order Item Cardprod Id` |
| `Product Price` | `Order Item Product Price` |
| Neither (PII) | `Customer Email`, `Customer Password` |

`Order Profit Per Order` varies between items in the same order †, so treat it as item-level
profit and sum it.

**Leakage rules**

- **Banned as features:** `Days for shipping (real)`, `Delivery Status`,
  `Order Status`, `shipping date (DateOrders)`, and anything derived from them.
- **Also excluded:** raw customer and order IDs.
- **Allowed:** shipping mode or scheduled days (they carry the same information),
  destination, product, price, discount, quantity, customer segment, payment type,
  order date parts, and profit margin (assumes product cost is known at order time).
- `is_canceled` only filters training rows and is never a feature. At scoring
  time, future cancellations are unknown, so the model estimates late risk for
  orders that do ship.
- Historical late rates used as features must be computed from the training period only.
