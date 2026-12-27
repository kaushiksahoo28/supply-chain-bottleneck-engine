"""Milestone 4: export PII-free CSVs from MySQL.

- data/processed/powerbi/: full star schema for Power BI (git-ignored).
- outputs/summary/: small aggregated tables (tracked by git).

Customers appear only as the generated customer_key and their segment. Files in the
Power BI folder use UTF-8 with a byte order mark so accented place names import correctly.

Run src/03_load_mysql.py first.

Usage: python src/07_export_powerbi.py
"""

import importlib.util
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
POWERBI = ROOT / "data" / "processed" / "powerbi"
SUMMARY = ROOT / "outputs" / "summary"

# File name -> query. Columns are listed for tables that touch customers.
POWERBI_EXPORTS = {
    "fact_order_items_export.csv": "SELECT * FROM fact_order_items ORDER BY order_item_id",
    "dim_date.csv": "SELECT * FROM dim_date ORDER BY date_key",
    "dim_product.csv": "SELECT * FROM dim_product ORDER BY product_id",
    "dim_shipping_mode.csv": "SELECT * FROM dim_shipping_mode ORDER BY shipping_mode_key",
    "dim_order_destination.csv": (
        "SELECT * FROM dim_order_destination ORDER BY destination_key"
    ),
    "dim_customer_segment.csv": (
        "SELECT customer_key, customer_segment FROM dim_customer ORDER BY customer_key"
    ),
}
SUMMARY_EXPORTS = {
    "kpi_overview.csv": "SELECT * FROM vw_kpi_overview",
    "bottleneck_by_shipping_mode.csv": (
        "SELECT * FROM vw_bottleneck_by_shipping_mode ORDER BY late_rate_pct DESC"
    ),
    "bottleneck_by_market_region.csv": (
        "SELECT * FROM vw_bottleneck_by_market_region ORDER BY market, order_region"
    ),
    "bottleneck_by_category.csv": (
        "SELECT * FROM vw_bottleneck_by_category ORDER BY exposed_net_sales DESC"
    ),
    "monthly_late_trend.csv": "SELECT * FROM vw_monthly_late_trend ORDER BY order_month",
    "same_day_by_order_hour.csv": (
        "SELECT order_hour, shipped_orders, late_orders, "
        "CAST(late_rate_pct AS DOUBLE) AS late_rate_pct "
        "FROM vw_same_day_by_order_hour ORDER BY order_hour"
    ),
    "monthly_late_change.csv": "SELECT * FROM vw_monthly_late_change ORDER BY order_month",
    "category_rank_by_department.csv": (
        "SELECT * FROM vw_category_rank_by_department "
        "ORDER BY department_id, rank_in_department, category_id"
    ),
}


def connect():
    # The module name starts with a digit, so a normal import is not possible.
    spec = importlib.util.spec_from_file_location(
        "load_mysql", ROOT / "src" / "03_load_mysql.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.connect(database=module.DATABASE)


def fetch(connection, sql: str) -> pd.DataFrame:
    with connection.cursor() as cursor:
        cursor.execute(sql)
        columns = [c[0] for c in cursor.description]
        df = pd.DataFrame(cursor.fetchall(), columns=columns, dtype=object)
    # Columns with NULL stay as objects, so their whole numbers are not saved as 1713.0.
    complete = [c for c in df if df[c].notna().all()]
    return df.astype({c: df[c].infer_objects().dtype for c in complete})


def save(df: pd.DataFrame, path: Path, encoding: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False, encoding=encoding)
    print(f"  {path.relative_to(ROOT).as_posix():<56}{len(df):>9,} rows")


def main() -> None:
    print("Exported:")
    connection = connect()
    try:
        for name, sql in POWERBI_EXPORTS.items():
            save(fetch(connection, sql), POWERBI / name, "utf-8-sig")
        for name, sql in SUMMARY_EXPORTS.items():
            save(fetch(connection, sql), SUMMARY / name, "utf-8")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
