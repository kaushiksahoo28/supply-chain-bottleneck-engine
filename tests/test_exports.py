"""Milestone 4 gate: exports, charts and memo are complete, reconciled and PII-free.

Run src/06_generate_charts.py and src/07_export_powerbi.py first.

The docs name dropped PII columns on purpose, to record that they were removed. So
column names are checked in every CSV header, while PII values (emails, masked
passwords and real street addresses) are searched for in every file.
"""

import re
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy.stats import chi2_contingency

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "DataCoSupplyChainDataset.csv"
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"
POWERBI = ROOT / "data" / "processed" / "powerbi"
SUMMARY = ROOT / "outputs" / "summary"
CHARTS = ROOT / "outputs" / "charts"
MEMO = SUMMARY / "executive_memo.md"

CHART_FILES = [
    "01_shipping_mode_bottleneck.png",
    "02_same_day_noon_cutoff.png",
    "03_market_region_late_rates.png",
    "04_model_comparison.png",
    "05_sla_simulation_impact.png",
    "06_monthly_trend_oct2017_shift.png",
]
POWERBI_FILES = [
    "fact_order_items_export.csv",
    "dim_date.csv",
    "dim_product.csv",
    "dim_shipping_mode.csv",
    "dim_order_destination.csv",
    "dim_customer_segment.csv",
]
SUMMARY_FILES = [
    "kpi_overview.csv",
    "bottleneck_by_shipping_mode.csv",
    "bottleneck_by_market_region.csv",
    "bottleneck_by_category.csv",
    "monthly_late_trend.csv",
    "same_day_by_order_hour.csv",
    "monthly_late_change.csv",
    "category_rank_by_department.csv",
]
FORBIDDEN_COLUMN = re.compile(
    r"^customer_id$|email|password|fname|lname|street|zip_?code|latitude|longitude"
    r"|customer_(city|state|country|name)"
)
FORBIDDEN_VALUES = {
    "email address": re.compile(r"[\w.%+-]+@[\w-]+\.[A-Za-z]{2,}"),
    "password placeholder": re.compile(r"X{4,}"),
}

pytestmark = pytest.mark.skipif(
    not POWERBI.exists(), reason="run src/07_export_powerbi.py first"
)


def scanned_files() -> list[Path]:
    folders = (POWERBI, SUMMARY, ROOT / "docs")
    return sorted(p for folder in folders for p in folder.rglob("*") if p.is_file())


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, encoding="utf-8-sig")


def file_id(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


# --- Completeness ---


@pytest.mark.parametrize("name", CHART_FILES)
def test_chart_is_a_readable_png(name):
    path = CHARTS / name
    assert path.stat().st_size > 10_000
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert int.from_bytes(data[16:20], "big") >= 1_600  # pixel width


@pytest.mark.parametrize(
    "path", [POWERBI / n for n in POWERBI_FILES] + [SUMMARY / n for n in SUMMARY_FILES],
    ids=file_id,
)
def test_export_exists_with_rows(path):
    assert len(read(path)) > 0


def test_memo_exists():
    assert len(MEMO.read_text(encoding="utf-8")) > 1_000


# --- PII ---


@pytest.mark.parametrize(
    "path", [p for p in scanned_files() if p.suffix == ".csv"], ids=file_id
)
def test_no_pii_columns(path):
    header = pd.read_csv(path, encoding="utf-8-sig", nrows=0).columns
    names = [re.sub(r"\W+", "_", c.strip().lower()) for c in header]
    assert [n for n in names if FORBIDDEN_COLUMN.search(n)] == []


@pytest.mark.parametrize("path", scanned_files(), ids=file_id)
def test_no_pii_values(path):
    text = path.read_text(encoding="utf-8-sig")
    for label, pattern in FORBIDDEN_VALUES.items():
        assert not pattern.search(text), f"{label} found in {file_id(path)}"


@pytest.fixture(scope="module")
def raw_streets():
    if not RAW_PATH.exists():
        pytest.skip("raw dataset not available")
    raw = pd.read_csv(RAW_PATH, encoding="latin-1", usecols=["Customer Street"])
    streets = raw["Customer Street"].str.strip()
    # A few rows hold a city here because their address shifted by one column.
    return set(streets[streets.str.contains(r"^\d+ \S")])


def test_no_real_street_addresses(raw_streets):
    assert len(raw_streets) > 6_000
    for path in scanned_files():
        if path.suffix == ".csv":
            df = read(path)
            for column in df.select_dtypes(["object", "string"]):
                found = raw_streets & set(df[column].dropna().unique())
                assert not found, f"{file_id(path)}: {column}"
        else:
            text = path.read_text(encoding="utf-8")
            assert not any(s in text for s in raw_streets), file_id(path)


def test_customer_export_is_minimal():
    customers = read(POWERBI / "dim_customer_segment.csv")
    assert list(customers.columns) == ["customer_key", "customer_segment"]
    assert customers["customer_key"].is_unique


# --- Reconciliation ---


@pytest.fixture(scope="module")
def items():
    return pd.read_csv(CLEAN_PATH, parse_dates=["order_date"])


@pytest.fixture(scope="module")
def shipped(items):
    return items[items["is_canceled"] == 0]


def test_kpi_overview_matches_clean_data(items, shipped):
    kpi = read(SUMMARY / "kpi_overview.csv").iloc[0]
    orders = shipped.drop_duplicates("order_id")
    late = shipped[shipped["late_delivery_risk"] == 1]
    assert kpi["total_orders"] == items["order_id"].nunique() == 65_752
    assert kpi["total_items"] == len(items) == 180_519
    assert kpi["shipped_orders"] == len(orders)
    assert kpi["late_rate_pct"] == 57.31
    assert round(orders["late_delivery_risk"].mean() * 100, 2) == 57.31
    assert kpi["exposed_net_sales"] == pytest.approx(late["order_item_total"].sum(), abs=0.01)
    assert kpi["exposed_profit"] == pytest.approx(late["order_item_profit"].sum(), abs=0.01)


def test_fact_export_matches_clean_data(items):
    fact = read(POWERBI / "fact_order_items_export.csv")
    assert len(fact) == len(items)
    assert set(fact["order_item_id"]) == set(items["order_item_id"])
    for column in ("sales", "order_item_total", "order_item_profit", "is_canceled"):
        assert fact[column].sum() == pytest.approx(items[column].sum(), abs=0.01)


@pytest.mark.parametrize(
    "file, key, fact_keys",
    [
        ("dim_date.csv", "date_key", ["order_date_key", "shipping_date_key"]),
        ("dim_product.csv", "product_id", ["product_id"]),
        ("dim_shipping_mode.csv", "shipping_mode_key", ["shipping_mode_key"]),
        ("dim_order_destination.csv", "destination_key", ["destination_key"]),
        ("dim_customer_segment.csv", "customer_key", ["customer_key"]),
    ],
)
def test_exported_keys_join(file, key, fact_keys):
    dimension = read(POWERBI / file)
    fact = pd.read_csv(POWERBI / "fact_order_items_export.csv", usecols=fact_keys)
    assert dimension[key].is_unique
    for column in fact_keys:
        assert fact[column].isin(dimension[key]).all()


def test_place_names_survive_the_export(items):
    exported = read(POWERBI / "dim_order_destination.csv")
    assert set(exported["order_city"]) == set(items["order_city"])


def test_monthly_mix_matches_clean_data(shipped):
    trend = read(SUMMARY / "monthly_late_trend.csv").set_index("order_month")
    groups = shipped.groupby(shipped["order_date"].dt.strftime("%Y-%m"))
    orders = groups["order_id"].nunique()
    assert list(trend.index) == list(orders.index)
    items_per_order = groups.size() / orders
    sales_per_order = groups["order_item_total"].sum() / orders
    assert np.allclose(trend["items_per_order"], items_per_order, atol=0.0051)
    assert np.allclose(trend["net_sales_per_order"], sales_per_order, atol=0.0051)


def test_same_day_hours_match_clean_data(shipped):
    hours = read(SUMMARY / "same_day_by_order_hour.csv").set_index("order_hour")
    orders = shipped[shipped["shipping_mode"] == "Same Day"].drop_duplicates("order_id")
    assert list(hours.index) == list(range(24))
    assert hours["shipped_orders"].sum() == len(orders)
    assert hours["late_orders"].sum() == orders["late_delivery_risk"].sum()


# --- Memo figures, rebuilt from the saved files ---


def memo_figures() -> dict[str, str]:
    kpi = read(SUMMARY / "kpi_overview.csv").iloc[0]
    modes = read(SUMMARY / "bottleneck_by_shipping_mode.csv").set_index("shipping_mode")
    regions = read(SUMMARY / "bottleneck_by_market_region.csv").set_index("order_region")
    hours = read(SUMMARY / "same_day_by_order_hour.csv")
    trend = read(SUMMARY / "monthly_late_trend.csv").set_index("order_month")
    metrics = read(SUMMARY / "model_metrics.csv")
    test = metrics[metrics["segment"] == "overall"].set_index("model")
    scenarios = read(SUMMARY / "simulation_scenarios.csv").set_index("scenario")

    on_time = regions["shipped_orders"] - regions["late_orders"]
    region_p_value = chi2_contingency(
        np.column_stack([regions["late_orders"], on_time])
    ).pvalue
    validation = read(SUMMARY / "model_validation.csv").set_index("model")
    boosting = validation.loc["hist_gradient_boosting"]
    assert boosting["compared_with"] == "mode_plus_noon_cutoff"

    def millions(value):
        return f"{value / 1e6:.2f}M"

    figures = {
        "shipped orders": f"{kpi['shipped_orders']:,.0f}",
        "late rate": f"{kpi['late_rate_pct']:.2f}%",
        "exposed sales": millions(kpi["exposed_net_sales"]),
        "shipped sales": millions(kpi["shipped_net_sales"]),
        "exposed profit": millions(kpi["exposed_profit"]),
        "shipped profit": millions(kpi["shipped_profit"]),
        "lowest region": f"{regions['late_rate_pct'].min():.1f}%",
        "highest region": f"{regions['late_rate_pct'].max():.1f}%",
        "before noon orders": f"{hours.loc[hours['order_hour'] < 12, 'shipped_orders'].sum():,}",
        "from noon orders": f"{hours.loc[hours['order_hour'] >= 12, 'shipped_orders'].sum():,}",
        "sales per order, Sep 2017": f"{trend.loc['2017-09', 'net_sales_per_order']:.0f}",
        "sales per order, Jan 2018": f"{trend.loc['2018-01', 'net_sales_per_order']:.0f}",
        "items per order, Sep 2017": f"{trend.loc['2017-09', 'items_per_order']:.2f}",
        "items per order, Oct 2017": f"{trend.loc['2017-10', 'items_per_order']:.2f}",
        "test orders": f"{test['n_orders'].iloc[0]:,}",
        "region p-value": f"p = {region_p_value:.2f}",
        "validation orders": f"{boosting['n_orders']:,} validation orders",
        "boosting gain": f"added only {boosting['auc_gain']:.3f} ROC-AUC",
    }
    for mode, row in modes.iterrows():
        figures[f"{mode} row"] = (
            f"| {mode} | {row['scheduled_days']:.0f} | {row['avg_actual_days']:.2f} "
            f"| {row['late_rate_pct']:.2f}% | {millions(row['exposed_net_sales'])} "
            f"| {millions(row['exposed_profit'])} |"
        )
    for model, row in test.iterrows():
        figures[f"{model} row"] = (
            f"| {row['roc_auc']:.3f} | {row['pr_auc_ties_averaged']:.3f} "
            f"| {row['brier']:.3f} |"
        )
    for name, row in scenarios.iterrows():
        figures[f"scenario {name} row"] = (
            f"| {row['projected_late_rate_pct']:.2f}% | {row['late_orders_removed']:,} "
            f"| {millions(row['exposed_sales_reduction'])} "
            f"| {millions(row['exposed_profit_reduction'])} |"
        )
    second = modes.loc["Second Class"]
    still_late = second["late_orders"] - scenarios.loc["B", "late_orders_removed"]
    figures["Second Class late at 4 days"] = f"{still_late / second['shipped_orders']:.0%}"
    return figures


def test_memo_figures_match_saved_results():
    memo = MEMO.read_text(encoding="utf-8")
    missing = {name: text for name, text in memo_figures().items() if text not in memo}
    assert missing == {}


def test_memo_within_mode_scores_match_model_report():
    report = (ROOT / "docs" / "milestone3_modeling_summary.md").read_text(encoding="utf-8")
    scores = re.search(r"Second Class (0\.\d+), Standard Class (0\.\d+)", report)
    memo = MEMO.read_text(encoding="utf-8")
    for score in scores.groups():
        assert f"{float(score):.2f}" in memo


def test_memo_does_not_claim_savings():
    memo = MEMO.read_text(encoding="utf-8").lower()
    assert "not cost savings" in memo
