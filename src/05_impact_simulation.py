"""Milestone 3: delivery-promise impact simulation.

Recounts late orders as if a shipping mode had promised a different number of days.
Actual shipping days stay as recorded, so no order arrives sooner in any scenario.

The result is promise-alignment (SLA exposure) reduction, NOT net cost savings. The
dataset has no carrier or shipping costs, and customers' reaction to a longer promise
is not modeled.

The low and high columns are the smallest and largest late-rate reduction seen in any
full calendar quarter of the data.

Usage: python src/05_impact_simulation.py
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"
RESULT_PATH = ROOT / "outputs" / "summary" / "simulation_scenarios.csv"

LAST_FULL_QUARTER_END = pd.Timestamp("2018-01-01")  # The data stops in January 2018.
NOTE = "Promise-alignment (SLA exposure) reduction, not net cost savings"

# Scenario -> description and the new promised days by shipping mode.
SCENARIOS = {
    "A": ("First Class promise 1 to 2 days", {"First Class": 2}),
    "B": ("Second Class promise 2 to 4 days", {"Second Class": 4}),
    "C": (
        "First Class to 2 days and Second Class to 4 days",
        {"First Class": 2, "Second Class": 4},
    ),
    "D": ("Standard Class promise 4 to 5 days (+1 day buffer)", {"Standard Class": 5}),
}


def load_orders() -> pd.DataFrame:
    """One row per shipped order. Canceled orders are excluded."""
    items = pd.read_csv(CLEAN_PATH, parse_dates=["order_date"])
    items = items[items["is_canceled"] == 0]
    return items.groupby("order_id", as_index=False).agg(
        order_date=("order_date", "first"),
        shipping_mode=("shipping_mode", "first"),
        promised_days=("days_shipping_scheduled", "first"),
        actual_days=("days_shipping_actual", "first"),
        net_sales=("order_item_total", "sum"),
        profit=("order_item_profit", "sum"),
    )


def is_late(orders: pd.DataFrame, promises: dict[str, int]) -> pd.Series:
    promised = orders["shipping_mode"].map(promises).fillna(orders["promised_days"])
    return orders["actual_days"] > promised


def simulate(orders: pd.DataFrame, scenario: str) -> dict:
    description, promises = SCENARIOS[scenario]
    before = is_late(orders, {})
    after = is_late(orders, promises)

    full = orders["order_date"] < LAST_FULL_QUARTER_END
    quarter = orders.loc[full, "order_date"].dt.to_period("Q")
    by_quarter = (before.astype(int) - after.astype(int))[full].groupby(quarter).mean()

    sales_before = orders.loc[before, "net_sales"].sum()
    sales_after = orders.loc[after, "net_sales"].sum()
    profit_before = orders.loc[before, "profit"].sum()
    profit_after = orders.loc[after, "profit"].sum()
    return {
        "scenario": scenario,
        "description": description,
        "shipped_orders": len(orders),
        "baseline_late_rate_pct": 100 * before.mean(),
        "projected_late_rate_pct": 100 * after.mean(),
        "late_rate_reduction_pp": 100 * (before.mean() - after.mean()),
        "late_rate_reduction_pp_low": 100 * by_quarter.min(),
        "late_rate_reduction_pp_high": 100 * by_quarter.max(),
        "baseline_late_orders": int(before.sum()),
        "projected_late_orders": int(after.sum()),
        "late_orders_removed": int(before.sum() - after.sum()),
        "baseline_exposed_sales": sales_before,
        "projected_exposed_sales": sales_after,
        "exposed_sales_reduction": sales_before - sales_after,
        "exposed_sales_reduction_pct": 100 * (1 - sales_after / sales_before),
        "baseline_exposed_profit": profit_before,
        "projected_exposed_profit": profit_after,
        "exposed_profit_reduction": profit_before - profit_after,
        "exposed_profit_reduction_pct": 100 * (1 - profit_after / profit_before),
        "note": NOTE,
    }


def main() -> None:
    orders = load_orders()
    results = pd.DataFrame([simulate(orders, s) for s in SCENARIOS]).round(2)
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    results.to_csv(RESULT_PATH, index=False)

    shown = [
        "scenario", "projected_late_rate_pct", "late_rate_reduction_pp",
        "late_rate_reduction_pp_low", "late_rate_reduction_pp_high",
        "late_orders_removed", "exposed_sales_reduction", "exposed_profit_reduction",
    ]
    print(f"Baseline late rate: {results['baseline_late_rate_pct'].iloc[0]}%\n")
    print(results[shown].to_string(index=False))
    print(f"\n{NOTE}.")
    print(f"Wrote {RESULT_PATH.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
