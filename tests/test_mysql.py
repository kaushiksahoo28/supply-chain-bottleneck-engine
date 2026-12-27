"""Milestone 2 gate: the MySQL warehouse must reconcile with orders_clean.csv.

Run src/03_load_mysql.py first. Tests only read from the database. They are skipped
when .env or the cleaned CSV is absent, because both are git-ignored.
"""

import importlib.util
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"

if not (ROOT / ".env").exists() or not CLEAN_PATH.exists():
    pytest.skip(".env or orders_clean.csv not available", allow_module_level=True)

# The module name starts with a digit, so a normal import is not possible.
spec = importlib.util.spec_from_file_location(
    "load_mysql", ROOT / "src" / "03_load_mysql.py"
)
load_mysql = importlib.util.module_from_spec(spec)
spec.loader.exec_module(load_mysql)

FOREIGN_KEYS = [
    ("order_date_key", "dim_date", "date_key"),
    ("shipping_date_key", "dim_date", "date_key"),
    ("product_id", "dim_product", "product_id"),
    ("customer_key", "dim_customer", "customer_key"),
    ("shipping_mode_key", "dim_shipping_mode", "shipping_mode_key"),
    ("destination_key", "dim_order_destination", "destination_key"),
]


@pytest.fixture(scope="module")
def query():
    connection = load_mysql.connect(database=load_mysql.DATABASE)
    with connection.cursor() as cursor:

        def run(sql):
            cursor.execute(sql)
            return cursor.fetchall()

        yield run
    connection.close()


@pytest.fixture(scope="module")
def items():
    return pd.read_csv(CLEAN_PATH, parse_dates=["order_date", "shipping_date"])


@pytest.fixture(scope="module")
def shipped_items(items):
    return items[items["is_canceled"] == 0]


@pytest.fixture(scope="module")
def shipped_orders(shipped_items):
    return shipped_items.drop_duplicates("order_id")


@pytest.fixture(scope="module")
def overview(query):
    names = [row[0] for row in query("SHOW COLUMNS FROM vw_kpi_overview")]
    rows = query("SELECT * FROM vw_kpi_overview")
    assert len(rows) == 1
    return dict(zip(names, rows[0]))


def cents(value) -> Decimal:
    return Decimal(str(round(float(value), 2))).quantize(Decimal("0.01"))


# --- Fact and dimension tables ---


def test_fact_row_count(query, items):
    assert query("SELECT COUNT(*) FROM fact_order_items")[0][0] == len(items) == 180_519


@pytest.mark.parametrize("fact_column, dimension, key", FOREIGN_KEYS)
def test_no_orphan_keys(query, fact_column, dimension, key):
    orphans = query(
        f"SELECT COUNT(*) FROM fact_order_items f "
        f"LEFT JOIN {dimension} d ON d.{key} = f.{fact_column} WHERE d.{key} IS NULL"
    )
    assert orphans[0][0] == 0


def test_foreign_keys_are_enforced(query):
    rows = query(
        "SELECT COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME "
        "FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = DATABASE() "
        "AND TABLE_NAME = 'fact_order_items' AND REFERENCED_TABLE_NAME IS NOT NULL"
    )
    assert set(rows) == set(FOREIGN_KEYS)


def test_totals_match_csv(query, items):
    sales, net_sales, profit, canceled = query(
        "SELECT SUM(sales), SUM(order_item_total), SUM(order_item_profit), "
        "SUM(is_canceled) FROM fact_order_items"
    )[0]
    assert sales == cents(items["sales"].sum())
    assert net_sales == cents(items["order_item_total"].sum())
    assert profit == cents(items["order_item_profit"].sum())
    assert int(canceled) == items["is_canceled"].sum() == 7_754


def test_dimension_attributes_survive_the_joins(query, items):
    """Each item must join back to its own original attributes."""
    columns = [
        "order_item_id", "order_date", "shipping_date", "product_name",
        "category_name", "department_name", "customer_segment", "shipping_mode",
        "days_shipping_scheduled", "market", "order_region", "order_country",
        "order_state", "order_city", "order_hour",
    ]
    rows = query(
        "SELECT f.order_item_id, od.full_date, sd.full_date, p.product_name, "
        "p.category_name, p.department_name, c.customer_segment, m.shipping_mode, "
        "m.days_shipping_scheduled, g.market, g.order_region, g.order_country, "
        "g.order_state, g.order_city, f.order_hour FROM fact_order_items f "
        "JOIN dim_date od ON od.date_key = f.order_date_key "
        "JOIN dim_date sd ON sd.date_key = f.shipping_date_key "
        "JOIN dim_product p USING (product_id) JOIN dim_customer c USING (customer_key) "
        "JOIN dim_shipping_mode m USING (shipping_mode_key) "
        "JOIN dim_order_destination g USING (destination_key)"
    )
    expected = items.assign(order_hour=items["order_date"].dt.hour)[columns]
    for c in ("order_date", "shipping_date"):
        expected[c] = expected[c].dt.date
    assert set(rows) == set(expected.itertuples(index=False, name=None))


def test_customer_dimension_has_no_source_id_or_pii(query, items):
    columns = {row[0] for row in query("SHOW COLUMNS FROM dim_customer")}
    assert columns == {"customer_key", "customer_segment"}
    count = query("SELECT COUNT(*) FROM dim_customer")[0][0]
    assert count == items["customer_id"].nunique()


def test_no_pii_columns_anywhere(query):
    pattern = "email|password|fname|lname|street|zipcode|latitude|longitude"
    pattern += "|customer_(id|city|state|country)"
    rows = query(
        "SELECT TABLE_NAME, COLUMN_NAME FROM information_schema.COLUMNS "
        f"WHERE TABLE_SCHEMA = DATABASE() AND COLUMN_NAME REGEXP '{pattern}'"
    )
    assert list(rows) == []


# --- Views ---


def test_overview_late_rate_is_order_level_without_canceled(overview, shipped_orders):
    assert float(overview["late_rate_pct"]) == 57.31
    assert overview["shipped_orders"] == len(shipped_orders)
    assert int(overview["late_orders"]) == shipped_orders["late_delivery_risk"].sum()


def test_overview_matches_csv(overview, items, shipped_items):
    late = shipped_items[shipped_items["late_delivery_risk"] == 1]
    canceled_orders = items.loc[items["is_canceled"] == 1, "order_id"].nunique()
    total_orders = items["order_id"].nunique()
    assert overview["total_orders"] == total_orders
    assert overview["total_items"] == len(items)
    assert overview["canceled_orders"] == canceled_orders
    assert float(overview["canceled_rate_pct"]) == pytest.approx(
        canceled_orders / total_orders * 100, abs=0.005
    )
    assert overview["shipped_net_sales"] == cents(shipped_items["order_item_total"].sum())
    assert overview["shipped_profit"] == cents(shipped_items["order_item_profit"].sum())
    assert overview["exposed_net_sales"] == cents(late["order_item_total"].sum())
    assert overview["exposed_profit"] == cents(late["order_item_profit"].sum())


@pytest.mark.parametrize(
    "view, view_keys, csv_keys",
    [
        ("vw_bottleneck_by_shipping_mode", ["shipping_mode"], ["shipping_mode"]),
        (
            "vw_bottleneck_by_market_region",
            ["market", "order_region"],
            ["market", "order_region"],
        ),
        ("vw_bottleneck_by_category", ["category_id"], ["category_id"]),
        ("vw_monthly_late_trend", ["order_month"], ["order_month"]),
    ],
)
def test_grouped_views_match_csv(query, shipped_items, view, view_keys, csv_keys):
    """Recompute each grouped view from the CSV and compare every row."""
    df = shipped_items.assign(
        order_month=shipped_items["order_date"].dt.strftime("%Y-%m")
    )
    orders = df.drop_duplicates(["order_id", *csv_keys]).groupby(csv_keys)
    late = df[df["late_delivery_risk"] == 1].groupby(csv_keys)
    expected = pd.DataFrame(
        {
            "orders": orders["order_id"].count(),
            "late_rate": orders["late_delivery_risk"].mean() * 100,
            "sales": late["order_item_total"].sum(),
            "profit": late["order_item_profit"].sum(),
        }
    ).fillna(0)
    rows = query(
        f"SELECT {', '.join(view_keys)}, shipped_orders, late_rate_pct, "
        f"exposed_net_sales, exposed_profit FROM {view}"
    )
    assert len(rows) == len(expected)
    for row in rows:
        *keys, order_count, late_rate, sales, profit = row
        want = expected.loc[keys[0] if len(keys) == 1 else tuple(keys)]
        assert order_count == want["orders"], keys
        assert float(late_rate) == pytest.approx(want["late_rate"], abs=0.0051), keys
        assert float(sales) == pytest.approx(want["sales"], abs=0.01), keys
        assert float(profit) == pytest.approx(want["profit"], abs=0.01), keys


def test_order_hour_covers_the_whole_day(query):
    hours = [row[0] for row in query("SELECT DISTINCT order_hour FROM fact_order_items")]
    assert sorted(hours) == list(range(24))


def test_same_day_hours_match_csv(query, shipped_orders):
    same_day = shipped_orders[shipped_orders["shipping_mode"] == "Same Day"]
    late = same_day.groupby(same_day["order_date"].dt.hour)["late_delivery_risk"]
    rows = query(
        "SELECT order_hour, shipped_orders, late_orders, late_rate_pct "
        "FROM vw_same_day_by_order_hour ORDER BY order_hour"
    )
    assert [row[0] for row in rows] == list(range(24))
    for hour, order_count, late_orders, late_rate in rows:
        orders = late.get_group(hour)
        assert order_count == len(orders)
        assert int(late_orders) == orders.sum()
        assert float(late_rate) == pytest.approx(orders.mean() * 100, abs=0.0051)


def test_monthly_change_matches_csv(query, shipped_orders):
    late = shipped_orders.groupby(shipped_orders["order_date"].dt.strftime("%Y-%m"))[
        "late_delivery_risk"
    ]
    orders, rate = late.size(), late.mean() * 100
    expected = pd.DataFrame(
        {
            "shipped_orders": orders,
            "previous_shipped_orders": orders.shift(),
            "shipped_orders_change": orders.diff(),
            "shipped_orders_change_pct": orders.pct_change() * 100,
            "late_rate_pct": rate,
            "previous_late_rate_pct": rate.shift(),
            "late_rate_change_pp": rate.diff(),
        }
    )
    rows = query(
        f"SELECT order_month, {', '.join(expected)} FROM vw_monthly_late_change "
        "ORDER BY order_month"
    )
    assert [row[0] for row in rows] == list(expected.index)
    assert rows[0][2:5] == (None, None, None) and rows[0][6:] == (None, None)
    for month, *values in rows:
        got = [float("nan") if v is None else float(v) for v in values]
        assert got == pytest.approx(list(expected.loc[month]), abs=0.0051, nan_ok=True), month


def test_category_rank_matches_csv(query, shipped_items):
    late = shipped_items[shipped_items["late_delivery_risk"] == 1]
    sales = late.groupby(["department_id", "category_id"])["order_item_total"].sum().round(2)
    departments = sales.groupby("department_id")
    rank = departments.rank(method="min", ascending=False)
    total = departments.transform("sum")
    rows = query(
        "SELECT department_id, category_id, exposed_net_sales, rank_in_department, "
        "department_exposed_net_sales, share_of_department_pct "
        "FROM vw_category_rank_by_department"
    )
    assert {row[:2] for row in rows} == set(sales.index)
    assert len(rows) == len(sales)
    for department, category, exposed, position, department_total, share in rows:
        key = (department, category)
        assert float(exposed) == pytest.approx(sales[key], abs=0.01), key
        assert position == rank[key], key
        assert float(department_total) == pytest.approx(total[key], abs=0.01), key
        assert float(share) == pytest.approx(100 * sales[key] / total[key], abs=0.0051), key


def test_shipping_mode_delay_figures(query, shipped_orders):
    rows = query(
        "SELECT shipping_mode, scheduled_days, avg_actual_days, avg_delay_days, "
        "delay_variance FROM vw_bottleneck_by_shipping_mode"
    )
    groups = shipped_orders.groupby("shipping_mode")
    for mode, scheduled, actual, delay, variance in rows:
        orders = groups.get_group(mode)
        assert (orders["days_shipping_scheduled"] == scheduled).all()
        assert float(actual) == pytest.approx(
            orders["days_shipping_actual"].mean(), abs=0.0051
        )
        assert float(delay) == pytest.approx(orders["delay_days"].mean(), abs=0.0051)
        assert float(variance) == pytest.approx(
            orders["delay_days"].var(ddof=0), abs=0.0051
        )
