# End-to-End Supply Chain Delivery Bottleneck & Late-Delivery Risk Engine

## Stack

Python, MySQL, pytest, and Power BI–ready CSV exports.

## Layout

- `data/raw/`: source CSVs (git-ignored)
- `data/processed/`: cleaned and derived data (git-ignored)
- `sql/`: MySQL scripts
- `src/`: Python code
- `tests/`: pytest tests
- `docs/`: documentation
- `outputs/charts/`, `outputs/summary/`: generated charts and summaries

## Data

- Always read `DataCoSupplyChainDataset.csv` with `encoding="latin-1"`.
- `DescriptionDataCoSupplyChain.csv` is the data dictionary.
- `tokenized_access_logs.csv` is an optional stretch goal. Keep it out of the core pipeline.

## No leakage in pre-shipment risk models

The target is `Late_delivery_risk`. Never use post-order information as a model
feature, directly or through a derived column. This includes:

- `Days for shipping (real)`
- `Delivery Status`
- `Order Status`
- `shipping date (DateOrders)`

These columns are fine for descriptive bottleneck analysis. For any other
column, use it as a feature only if its value is known before shipment.

## Git

- Never add `Co-Authored-By` or any AI/Claude attribution to commits.

## Verification

- After modifying any script, run `pytest` or the script directly, and confirm
  it passes before stopping.
