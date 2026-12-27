"""Milestone 2: load the cleaned data into the MySQL star schema.

Creates the schema, replaces all rows in one transaction, then applies the views.
Re-running gives the same result. If a load fails, the previous data stays in place.

Needs a git-ignored .env file with MYSQL_HOST, MYSQL_PORT, MYSQL_USER,
MYSQL_PASSWORD and MYSQL_DATABASE.

Usage: python src/03_load_mysql.py
"""

import os
from pathlib import Path

import pandas as pd
import pymysql
from dotenv import load_dotenv
from pymysql.constants import CLIENT

ROOT = Path(__file__).resolve().parents[1]
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"
SCHEMA_PATH = ROOT / "sql" / "01_schema.sql"
VIEWS_PATH = ROOT / "sql" / "02_bottleneck_views.sql"

DATABASE = "supply_chain"  # Also named in the SQL files.
BATCH_SIZE = 5_000

PRODUCT = [
    "product_id", "product_name", "product_price", "category_id", "category_name",
    "department_id", "department_name",
]
MODE = ["shipping_mode", "days_shipping_scheduled"]
DESTINATION = ["market", "order_region", "order_country", "order_state", "order_city"]
FACT = [
    "order_item_id", "order_id", "order_date_key", "shipping_date_key", "order_hour",
    "product_id", "customer_key", "shipping_mode_key", "destination_key", "payment_type",
    "order_status", "delivery_status", "order_item_quantity", "sales",
    "order_item_discount", "order_item_discount_rate", "order_item_total",
    "order_item_profit", "order_item_profit_ratio", "days_shipping_actual",
    "delay_days", "late_delivery_risk", "is_canceled",
]


def connect(database: str | None = None) -> pymysql.connections.Connection:
    load_dotenv(ROOT / ".env")
    required = ("MYSQL_HOST", "MYSQL_USER", "MYSQL_PASSWORD", "MYSQL_DATABASE")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Missing settings in .env: {', '.join(missing)}")
    if os.environ["MYSQL_DATABASE"] != DATABASE:
        raise RuntimeError(f"MYSQL_DATABASE must be '{DATABASE}'")
    return pymysql.connect(
        host=os.environ["MYSQL_HOST"],
        port=int(os.getenv("MYSQL_PORT") or 3306),
        user=os.environ["MYSQL_USER"],
        password=os.environ["MYSQL_PASSWORD"],
        database=database,
        charset="utf8mb4",
        client_flag=CLIENT.MULTI_STATEMENTS,
    )


def run_sql_file(cursor, path: Path) -> None:
    cursor.execute(path.read_text(encoding="utf-8"))
    while cursor.nextset():  # Reading every result surfaces errors in later statements.
        pass


def date_key(dates: pd.Series) -> pd.Series:
    return dates.dt.year * 10_000 + dates.dt.month * 100 + dates.dt.day


def build_dim_date(items: pd.DataFrame) -> pd.DataFrame:
    days = pd.Series(
        pd.date_range(
            items["order_date"].min().normalize(),
            items["shipping_date"].max().normalize(),
        )
    )
    return pd.DataFrame(
        {
            "date_key": date_key(days),
            "full_date": days.dt.date,
            "year_number": days.dt.year,
            "quarter_number": days.dt.quarter,
            "month_number": days.dt.month,
            "month_name": days.dt.month_name(),
            "order_month": days.dt.strftime("%Y-%m"),
            "day_of_month": days.dt.day,
            "day_of_week": days.dt.day_of_week + 1,
            "day_name": days.dt.day_name(),
            "is_weekend": (days.dt.day_of_week >= 5).astype(int),
        }
    )


def add_key(dimension: pd.DataFrame, key: str) -> pd.DataFrame:
    dimension = dimension.reset_index(drop=True)
    dimension.insert(0, key, dimension.index + 1)
    return dimension


def build_tables(items: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Return every table in load order: dimensions first, then the fact table."""
    products = items[PRODUCT].drop_duplicates().sort_values("product_id")
    modes = add_key(items[MODE].drop_duplicates().sort_values(MODE), "shipping_mode_key")
    destinations = add_key(
        items[DESTINATION].drop_duplicates().sort_values(DESTINATION), "destination_key"
    )
    # Numbered by first order, so the key does not reveal the source customer ID.
    customers = add_key(
        items.sort_values(["order_date", "order_id"])[
            ["customer_id", "customer_segment"]
        ].drop_duplicates(),
        "customer_key",
    )

    fact = (
        items.assign(
            order_date_key=date_key(items["order_date"]),
            shipping_date_key=date_key(items["shipping_date"]),
            order_hour=items["order_date"].dt.hour,
        )
        .merge(modes, on=MODE, validate="many_to_one")
        .merge(destinations, on=DESTINATION, validate="many_to_one")
        .merge(
            customers[["customer_id", "customer_key"]],
            on="customer_id",
            validate="many_to_one",
        )
        .sort_values("order_item_id")
    )
    if len(fact) != len(items):
        raise ValueError("Rows were lost while assigning dimension keys")

    return {
        "dim_date": build_dim_date(items),
        "dim_product": products,
        "dim_customer": customers.drop(columns="customer_id"),
        "dim_shipping_mode": modes,
        "dim_order_destination": destinations,
        "fact_order_items": fact[FACT],
    }


def insert(cursor, table: str, df: pd.DataFrame) -> None:
    columns = ", ".join(df.columns)
    marks = ", ".join(["%s"] * df.shape[1])
    sql = f"INSERT INTO {table} ({columns}) VALUES ({marks})"
    # tolist() converts numpy values to plain Python values for the driver.
    rows = list(zip(*(df[c].tolist() for c in df)))
    for start in range(0, len(rows), BATCH_SIZE):
        cursor.executemany(sql, rows[start : start + BATCH_SIZE])


def load(connection, tables: dict[str, pd.DataFrame]) -> None:
    """Replace all rows in one transaction. DELETE is used because TRUNCATE commits."""
    try:
        with connection.cursor() as cursor:
            for table in reversed(tables):
                cursor.execute(f"DELETE FROM {table}")
            for table, df in tables.items():
                insert(cursor, table, df)
        connection.commit()
    except Exception:
        connection.rollback()
        raise


def main() -> None:
    items = pd.read_csv(CLEAN_PATH, parse_dates=["order_date", "shipping_date"])
    tables = build_tables(items)
    connection = connect()
    try:
        with connection.cursor() as cursor:
            run_sql_file(cursor, SCHEMA_PATH)
        load(connection, tables)
        with connection.cursor() as cursor:
            run_sql_file(cursor, VIEWS_PATH)
            print(f"Loaded into MySQL database '{DATABASE}':")
            for table in tables:
                cursor.execute(f"SELECT COUNT(*) FROM {table}")
                print(f"  {table:<24}{cursor.fetchone()[0]:>9,}")
        print(f"Applied {VIEWS_PATH.relative_to(ROOT).as_posix()}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
