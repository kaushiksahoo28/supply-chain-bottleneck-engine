# End-to-End Supply Chain Delivery Bottleneck & Late-Delivery Risk Engine

**57.31% of 62,897 shipped orders arrived late. The main cause is not slow regions or products.
Two shipping modes promise faster delivery than they achieve.**

This project takes 180,519 raw order items through cleaning, a MySQL star schema, a
leakage-free risk model and a delivery-promise simulation. It ends with an
[executive memo](outputs/summary/executive_memo.md) and Power BI–ready exports.

**Recommendation:** match the First and Second Class promises to actual performance. That would
lower the measured late rate from 57.31% to 34.26%, without any order arriving sooner.

## Key findings

| Finding | Evidence |
|---|---|
| **First Class is always late** | 100.00% late: it promises 1 day and always takes 2 |
| **Second Class promises half the time it needs** | 79.99% late: it averages 4.00 days against a 2-day promise |
| **Same Day works only before noon** | All 1,759 orders placed before 12:00 were on time; all 1,648 placed from 12:00 were late |
| **Geography is not the cause** | Regional late rates run from 52.6% to 60.0%, consistent with chance (p = 0.10) |
| **Orders shrank in October 2017, but the late rate barely moved** | Items per order fell from 3.01 in September to 1.07 in October |
| **A simple rule matches gradient boosting** | ROC-AUC of 0.777 against 0.781, a gap within the margin of error |

Late orders carry 18.08M of 31.64M in net sales and 2.14M of 3.81M in profit. This is value
exposed to late delivery, not proven lost revenue.

## Charts

### Where the bottleneck is

![Promised and actual delivery days, and late rate, by shipping mode](outputs/charts/01_shipping_mode_bottleneck.png)

![Same Day orders by hour placed, on time before noon and late from noon](outputs/charts/02_same_day_noon_cutoff.png)

![Late rate by region, all close to the overall rate](outputs/charts/03_market_region_late_rates.png)

### Which orders are at risk

![Four risk models compared on ROC-AUC, PR-AUC and Brier score](outputs/charts/04_model_comparison.png)

The recommended rule uses only the shipping mode and, for Same Day, whether the order was placed
before noon. Within Second Class and Standard Class, gradient boosting scores 0.50 and 0.51,
close to guessing, so the extra complexity adds nothing useful.

### What resetting promises would do

![Late rate and exposed profit removed under four promise-reset scenarios](outputs/charts/05_sla_simulation_impact.png)

### How the order mix changed

![Monthly late rate, items per order and net sales per order](outputs/charts/06_monthly_trend_oct2017_shift.png)

## Read more

| Document | Content |
|---|---|
| [Executive memo](outputs/summary/executive_memo.md) | Findings, recommendation and next steps |
| [KPI specification](docs/KPI_SPEC.md) | Definition, grain, formula and exclusions for each KPI |
| [Modeling summary](docs/milestone3_modeling_summary.md) | Method, leakage control, results and calibration |
| [Cleaning log](docs/cleaning_log.md) | Every change made to the raw data |
| [Project plan](docs/PROJECT_PLAN.md) | Milestones, quality gates and data rules |

## Project workflow

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420, "nodeSpacing": 40, "rankSpacing": 45}}}%%
flowchart TB
    RAW[("<b>Raw data</b><br/>DataCo Supply Chain CSV<br/>180,519 rows, latin-1, git-ignored")]
    M1["<b>Milestone 1: Audit and clean</b><br/>src/01_data_audit.py → src/02_clean_data.py<br/>→ orders_clean.csv<br/>PII dropped, 7,754 canceled rows flagged"]
    M2["<b>Milestone 2: MySQL 8 star schema</b><br/>sql/01_schema.sql<br/>src/03_load_mysql.py<br/>sql/02_bottleneck_views.sql<br/>65,752 orders<br/>57.31% late rate, canceled orders excluded"]
    M3["<b>Milestone 3: Risk model and simulation</b><br/>src/04_risk_model.py<br/>Mode + noon cutoff rule wins<br/>src/05_impact_simulation.py<br/>SLA scenarios A to D"]
    M4["<b>Milestone 4: Outputs and delivery</b><br/>src/06_generate_charts.py: 6 charts<br/>src/07_export_powerbi.py:<br/>PII-free summary and Power BI CSVs<br/>executive_memo.md"]
    QA{{"<b>Automated quality gate</b><br/>pytest: 158 tests<br/>cleaning, MySQL, leakage and modeling,<br/>PII and exports, docs"}}

    RAW --> M1
    M1 --> M2 & M3
    M2 & M3 --> M4
    M1 & M2 & M3 & M4 -.-> QA

    classDef stage stroke:#8b949e,stroke-width:1px
    classDef gate stroke:#8b949e,stroke-width:1px,stroke-dasharray:5 4
    class RAW,M1,M2,M3,M4 stage
    class QA gate
```

Solid arrows show data flow. Dotted arrows show what the tests check.

## Repository structure

```
├── data/
│   ├── raw/                      git-ignored: source CSV files
│   └── processed/                git-ignored: cleaned data and Power BI exports
├── docs/
│   ├── KPI_SPEC.md
│   ├── PROJECT_PLAN.md
│   ├── cleaning_log.md
│   ├── milestone1_audit_summary.txt
│   └── milestone3_modeling_summary.md
├── outputs/
│   ├── charts/                   six PNG charts
│   └── summary/                  executive memo and aggregated CSVs
├── sql/
│   ├── 01_schema.sql             star schema
│   └── 02_bottleneck_views.sql   analytical views
├── src/
│   ├── 01_data_audit.py
│   ├── 02_clean_data.py
│   ├── 03_load_mysql.py
│   ├── 04_risk_model.py
│   ├── 05_impact_simulation.py
│   ├── 06_generate_charts.py
│   └── 07_export_powerbi.py
├── tests/                        pytest checks for every milestone
├── .env                          git-ignored: MySQL login
├── .env.example                  template for .env
└── requirements.txt
```

## Rebuild it from scratch

You need Python 3.12, MySQL 8.0 and the dataset.

**1. Clone the repository and install the packages.** Run this in the project folder:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

On macOS or Linux, activate with `source .venv/bin/activate`.

**2. Add the data.** Download `DataCoSupplyChainDataset.csv` from
[Mendeley Data](https://data.mendeley.com/datasets/8gx2fvg2k6/5) or
[Kaggle](https://www.kaggle.com/datasets/shashwatwork/dataco-smart-supply-chain-for-big-data-analysis).
Create the folder `data/raw/` and put the file in it. The scripts handle its latin-1 encoding.

**3. Add your MySQL login.** Copy `.env.example` to `.env` and fill in the user and password.
Keep `MYSQL_DATABASE=supply_chain`. The user needs permission to create that database.

**4. Run the pipeline in order.**

```
python src/01_data_audit.py
python src/02_clean_data.py
python src/03_load_mysql.py
python src/04_risk_model.py
python src/05_impact_simulation.py
python src/06_generate_charts.py
python src/07_export_powerbi.py
```

| Script | What it does |
|---|---|
| `01_data_audit.py` | Reports on the raw data |
| `02_clean_data.py` | Cleans the data, removes PII and writes the cleaning log |
| `03_load_mysql.py` | Creates the database, loads the star schema and applies the views |
| `04_risk_model.py` | Trains and compares the risk models |
| `05_impact_simulation.py` | Simulates four promise changes |
| `06_generate_charts.py` | Draws the six charts |
| `07_export_powerbi.py` | Writes the Power BI and summary CSVs |

Every script is safe to re-run. `03_load_mysql.py` replaces the rows in its own tables.

**5. Check the result.**

```
pytest -v
```

The tests cover cleaning rules, database totals, model leakage, PII, and the figures and links
in the documents. Tests that need the data or the database are skipped if those are missing.

**Use it in Power BI:** import the CSV files from `data/processed/powerbi/` and join them on
their key columns. `fact_order_items_export.csv` links to `dim_date.csv` twice, once by order
date and once by shipping date.

## Tech stack

Python (pandas, scikit-learn, SciPy, Matplotlib), MySQL 8, pytest, and Power BI–ready CSVs.

## Limitations

- **Exposure, not savings.** The data has no carrier or shipping costs. The simulation shows how
  much value would no longer be tied to late orders, not net cost savings.
- **Promises, not speed.** No order arrives sooner in any scenario, and customers' reaction to
  longer promises is not modeled.
- **Second Class is only partly fixed.** It would still miss a 4-day promise about 40% of the time.
- **The noon cutoff may be specific to this dataset.** It is unusually exact, so confirm it
  against a real dispatch process.
- **The October 2017 change is unexplained.** Its cause is not in the data.
- **No customer PII is exported.** Customers appear only as a generated key and a segment.
- **No currency is assumed**, because the dataset does not name one.
