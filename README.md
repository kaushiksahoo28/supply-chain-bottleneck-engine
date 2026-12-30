# End-to-End Supply Chain Delivery Bottleneck & Late-Delivery Risk Engine

**57.31% of 62,897 orders shipped late. The main cause is not slow regions or products.
Two shipping modes promise faster shipping than they achieve.**

**What "late" means here:** an order shipped late if the days from its order date to its shipping
date were more than the promised days. The data has no arrival dates, so it cannot show when an
order reached the customer.

This project takes 180,519 raw order items through cleaning, a MySQL star schema, a
leakage-free risk model and a shipping-promise simulation. It ends with an
[executive memo](outputs/summary/executive_memo.md) and a three-page Power BI dashboard.

> **Check the timing data first.** Same Day always takes exactly 12 hours and First Class exactly 48,
> while Second and Standard Class are spread almost evenly over exactly 2, 3, 4, 5 and 6 days.
> Records this regular may be simulated or simplified.

**Recommended next steps**

1. **Check the timing data** against real shipment timestamps.
2. **Audit carrier commitments** for First and Second Class.
3. **Pilot First Class at 2 days.**
4. **Decide what to do with Second Class:** merge it, reprice it or make it faster.

In a simulation, matching the First and Second Class promises to actual performance takes the
measured late rate from 57.31% to 34.26%. No order ships sooner, and this is not a promised
improvement.

## Dashboard

![Power BI overview: 57.31% late, promised against actual days, late rate by shipping mode and by month](dashboard/overview.png)

**More pages:** [where the late orders are](dashboard/where.png) · [what new promises would do](dashboard/fix.png)

## Interactive Web Checker (Online — Live Demo)

Live Demo: [supply-chain-bottleneck-engine-docs.vercel.app](https://supply-chain-bottleneck-engine-docs.vercel.app)

![Tour of the web checker: load a file, check it, test new promises, then match the columns of another file](assets/web-demo.gif)

*A 27-second tour. It uses the built-in sample of 1,000 orders and then a made-up electronics file, so
its figures differ from the full results.*

This one-page web app (`docs/index.html`) checks an order file and shows where orders ship late.
It runs in your browser, so your file is never uploaded to a server. It has two modes:

- **DataCo Mode:** for files with the 14 DataCo columns it needs. It checks every row and suggests
  fixes, then shows the KPIs and scenarios A to D. On the full dataset, its figures match the
  Python, SQL and Power BI pipeline.
- **Dynamic / Auto-Map Mode:** for any other `.csv` or `.xlsx` order file, such as electronics, food or
  apparel. It guesses what each column means and you confirm. The filters and charts then use your own
  column names and values. The file needs actual shipping days, or an order date and a shipped date.

**The dashboard**, with the built-in sample:

![Interactive Supply Chain Dashboard](assets/web-dashboard.png)

**Matching the columns** of a made-up electronics file:

![Matching the columns of a made-up electronics file](assets/validation-check.png)

To preview it locally, run this in the project folder and open http://localhost:8000. The page needs
an internet connection to load its chart and file-reading libraries.

```
python -m http.server 8000 --directory docs
```

## Key findings

| Finding | Evidence |
|---|---|
| **First Class is always late** | 100.00% late: it promises 1 day and always takes 2 |
| **Second Class promises half the time it needs** | 79.99% late: it averages 4.00 days against a 2-day promise |
| **Same Day lateness comes from date counting** | Every order ships exactly 12 hours after it is placed. All 1,759 orders placed before 12:00 ship the same day and count as on time; all 1,648 placed from 12:00 ship the next day and count as late |
| **Geography is not the cause** | Regional late rates run from 52.6% to 60.0%, consistent with chance (p = 0.10) |
| **Orders shrank in October 2017, but the late rate barely moved** | Items per order fell from 3.01 in September to 1.07 in October |
| **A simple rule matches gradient boosting** | On validation data, gradient boosting added only 0.002 ROC-AUC, within the margin of error. Final test scores: 0.777 against 0.781 |

Late orders carry 18.08M of 31.64M in net sales and 2.14M of 3.81M in profit. This is value
attached to orders that shipped late, not proven lost revenue.

## Charts

### Where the bottleneck is

![Promised and actual shipping days, and late rate, by shipping mode](outputs/charts/01_shipping_mode_bottleneck.png)

![Same Day orders by hour placed, on time before noon and late from noon](outputs/charts/02_same_day_noon_cutoff.png)

![Late rate by region, all close to the overall rate](outputs/charts/03_market_region_late_rates.png)

### Which orders are at risk

![Four risk models compared on ROC-AUC, PR-AUC and Brier score](outputs/charts/04_model_comparison.png)

The model was chosen on validation data, and the test data was used once, for the final scores.
The recommended rule uses only the shipping mode and, for Same Day, whether the order was placed
before noon. The noon split follows from the fixed 12-hour shipping time, not from a dispatch
cutoff. Within Second Class and Standard Class, gradient boosting scores 0.50 and 0.51,
close to guessing, so the extra complexity adds nothing useful.

### What resetting promises would do

![Late rate and exposed profit removed under four promise-reset scenarios](outputs/charts/05_sla_simulation_impact.png)

With a 4-day promise, Second Class would match Standard Class on both promise and average speed
(4.00 days against 3.99). It could be merged with Standard Class, repriced or made faster. The data
has no shipping costs or fees, so it cannot show which is best.

### How the order mix changed

![Monthly late rate, items per order and net sales per order](outputs/charts/06_monthly_trend_oct2017_shift.png)

## Read more

| Document | Content |
|---|---|
| [Executive memo](outputs/summary/executive_memo.md) | Findings, recommendation and next steps |
| [KPI specification](docs/KPI_SPEC.md) | Definition, grain, formula and exclusions for each KPI |
| [Modeling summary](docs/milestone3_modeling_summary.md) | Method, leakage control, results and calibration |
| [Cleaning log](docs/cleaning_log.md) | Every change made to the raw data |
| [Project plan](docs/PROJECT_PLAN.md) | Goal, method, milestones and data rules |

## Project workflow

```mermaid
%%{init: {"flowchart": {"wrappingWidth": 420, "nodeSpacing": 40, "rankSpacing": 45}}}%%
flowchart TB
    RAW[("<b>Raw Data</b><br/>DataCo Supply Chain CSV<br/>180,519 rows, latin-1, git-ignored")]
    M1["<b>1. Audit & Clean</b><br/>src/01_data_audit.py → src/02_clean_data.py<br/>→ orders_clean.csv<br/>PII dropped, 7,754 canceled rows flagged"]
    M2["<b>2. MySQL 8 Star Schema</b><br/>sql/01_schema.sql<br/>src/03_load_mysql.py<br/>sql/02_bottleneck_views.sql: 9 views<br/>65,752 orders<br/>57.31% late rate, canceled orders excluded"]
    M3["<b>3. Risk Model & Simulation</b><br/>src/04_risk_model.py<br/>Mode + noon cutoff rule wins on validation data<br/>src/05_impact_simulation.py<br/>SLA scenarios A to D"]
    M4["<b>4. Charts & Exports</b><br/>src/06_generate_charts.py: 6 charts<br/>src/07_export_powerbi.py:<br/>PII-free summary and Power BI CSVs<br/>executive_memo.md<br/>Power BI dashboard, 3 pages"]
    QA{{"<b>Automated Quality Gate</b><br/>pytest: 197 tests<br/>cleaning, MySQL, leakage and modeling,<br/>PII and exports, dashboard, docs"}}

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
├── assets/                       web checker GIF and screenshots
├── dashboard/
│   ├── DeliveryBottleneck.pbip   Power BI project, with its two folders
│   └── *.png                     page screenshots
├── data/
│   ├── raw/                      git-ignored: source CSV files
│   └── processed/                git-ignored: cleaned data and Power BI exports
├── docs/
│   ├── KPI_SPEC.md
│   ├── PROJECT_PLAN.md
│   ├── cleaning_log.md
│   ├── index.html                interactive web checker
│   ├── milestone1_audit_summary.txt
│   └── milestone3_modeling_summary.md
├── outputs/
│   ├── charts/                   six PNG charts
│   └── summary/                  executive memo and aggregated CSVs
├── sql/
│   ├── 01_schema.sql             star schema
│   └── 02_bottleneck_views.sql   nine analytical views
├── src/
│   ├── 01_data_audit.py
│   ├── 02_clean_data.py
│   ├── 03_load_mysql.py
│   ├── 04_risk_model.py
│   ├── 05_impact_simulation.py
│   ├── 06_generate_charts.py
│   └── 07_export_powerbi.py
├── tests/
│   ├── test_cleaning.py
│   ├── test_dashboard.py
│   ├── test_docs.py
│   ├── test_exports.py
│   ├── test_modeling.py
│   └── test_mysql.py
├── .env                          git-ignored: MySQL login
├── .env.example                  template for .env
├── .gitattributes                GitHub language bar settings
├── .gitignore
├── LICENSE
└── requirements.txt
```

## How to Run Offline (Full Python / SQL / Power BI Pipeline)

You need Python 3.12, MySQL 8.0 and the dataset. Power BI Desktop is optional. In short: put the raw
CSV in `data/raw/`, run the seven scripts in order, then open the dashboard and click **Refresh**.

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

**4. Run the seven scripts in order**, from the project folder.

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
| `04_risk_model.py` | Chooses a risk model on validation data and scores it on test data |
| `05_impact_simulation.py` | Simulates four promise changes |
| `06_generate_charts.py` | Draws the six charts |
| `07_export_powerbi.py` | Writes the Power BI and summary CSVs |

Every script is safe to re-run. `03_load_mysql.py` replaces the rows in its own tables. If you loaded
an older version of this project, drop the `fact_order_items` table once before running it, because the table now
has an `order_hour` column.

**Optional: Single-Command Runner.** The repository has no runner script. If you prefer one command, you
can wrap the seven scripts in your own `run_pipeline.py` that runs them in this order and stops at
the first error.

**5. Check the result.**

```
pytest -v
```

The tests cover cleaning rules, database totals, model leakage, PII, and the figures and links
in the documents. They also check that the dashboard's fields exist, not the figures it
draws. Tests that need the data or the database are skipped if those are missing.

**6. Open the dashboard** (optional, Windows only). Open `dashboard/DeliveryBottleneck.pbip` in
Power BI Desktop. Under Transform data > Edit parameters, set `ProjectFolder` to the full path of
this folder, ending in a backslash. Then click **Refresh**. The project holds no data, so run step 4
first.

## Tech stack

Python (pandas, scikit-learn, SciPy, Matplotlib), MySQL 8, Power BI (DAX, Power Query), and pytest.

## Limitations

- **Exposure, not savings.** The data has no carrier or shipping costs. The simulation shows how
  much value would no longer be tied to late orders, not net cost savings.
- **Promises, not speed.** No order ships sooner in any scenario, and customers' reaction to
  longer promises is not modeled.
- **Second Class is only partly fixed.** It would still miss a 4-day promise about 40% of the time.
- **The noon cutoff is a date-counting effect.** Every Same Day order ships exactly 12 hours after
  it is placed, and lateness is counted in calendar days. It is not evidence of a dispatch cutoff.
- **The October 2017 change is unexplained.** Its cause is not in the data.
- **No customer PII is exported.** Customers appear only as a generated key and a segment.
- **No currency is assumed**, because the dataset does not name one.

## Dataset credit

Constante, Fabian; Silva, Fernando; Pereira, António (2019), "DataCo SMART SUPPLY CHAIN FOR BIG
DATA ANALYSIS", Mendeley Data, V5, [doi:10.17632/8gx2fvg2k6.5](https://doi.org/10.17632/8gx2fvg2k6.5).
Licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

The raw data is not included here. This project cleaned it, removed personal data, and created the
summary tables, charts and dashboard from it. The [cleaning log](docs/cleaning_log.md) lists every
change. The authors have not endorsed this project.

## License

The code is under the [MIT License](LICENSE). The dataset keeps its own license, shown above.
