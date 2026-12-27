"""Data-quality checks for src/02_clean_data.py.

Rule tests use small synthetic rows. Dataset tests use the real raw file and are
skipped when it is absent, because data/ is git-ignored.
"""

import importlib.util
from itertools import combinations
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "DataCoSupplyChainDataset.csv"
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"

# The module name starts with a digit, so a normal import is not possible.
spec = importlib.util.spec_from_file_location(
    "clean_data", ROOT / "src" / "02_clean_data.py"
)
clean_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(clean_data)

BASE_ROW = {
    "Type": "DEBIT",
    "Days for shipping (real)": 3,
    "Days for shipment (scheduled)": 4,
    "Benefit per order": 91.25,
    "Sales per customer": 314.6400146,
    "Delivery Status": "Advance shipping",
    "Late_delivery_risk": 0,
    "Category Id": 73,
    "Category Name": "Sporting Goods",
    "Customer City": "Testville",
    "Customer Country": "Puerto Rico",
    "Customer Email": "XXXXXXXXX",
    "Customer Fname": "Test",
    "Customer Id": 1,
    "Customer Lname": "Person",
    "Customer Password": "XXXXXXXXX",
    "Customer Segment": "Consumer",
    "Customer State": "PR",
    "Customer Street": "1 Test Street",
    "Customer Zipcode": 1.0,
    "Department Id": 2,
    "Department Name": "Fitness ",
    "Latitude": 1.0,
    "Longitude": 1.0,
    "Market": "Pacific Asia",
    "Order City": "Bekasi",
    "Order Country": "Indonesia",
    "Order Customer Id": 1,
    "order date (DateOrders)": "1/31/2018 22:56",
    "Order Id": 10,
    "Order Item Cardprod Id": 1360,
    "Order Item Discount": 13.10999966,
    "Order Item Discount Rate": 0.039999999,
    "Order Item Id": 100,
    "Order Item Product Price": 327.75,
    "Order Item Profit Ratio": 0.289999992,
    "Order Item Quantity": 1,
    "Sales": 327.75,
    "Order Item Total": 314.6400146,
    "Order Profit Per Order": 91.25,
    "Order Region": "South of  USA ",
    "Order State": "Java Occidental",
    "Order Status": "COMPLETE",
    "Order Zipcode": None,
    "Product Card Id": 1360,
    "Product Category Id": 73,
    "Product Description": None,
    "Product Image": "http://example.com/a ",
    "Product Name": "Smart watch ",
    "Product Price": 327.75,
    "Product Status": 0,
    "shipping date (DateOrders)": "2/3/2018 22:56",
    "Shipping Mode": "Standard Class",
}


def clean_row(**changes) -> pd.Series:
    return clean_data.clean(pd.DataFrame([BASE_ROW | changes])).iloc[0]


# --- Rules, on synthetic rows ---


def test_text_is_trimmed_and_inner_spaces_collapsed():
    row = clean_row()
    assert row["product_name"] == "Smart watch"
    assert row["order_region"] == "South of USA"


def test_windows_1252_characters_are_repaired():
    row = clean_row(**{"Order City": "Cox\x92s", "Order State": "\x8eilina"})
    assert row["order_city"] == "Cox\u2019s"
    assert row["order_state"] == "\u017dilina"


def test_valid_accents_are_unchanged():
    assert clean_row(**{"Order City": "S\u00e3o Paulo"})["order_city"] == "S\u00e3o Paulo"


def test_zipcode_in_customer_state_is_replaced_by_shifted_state():
    row = clean_row(**{"Customer State": "00000", "Customer City": "CA"})
    assert row["customer_state"] == "CA"


def test_unrepairable_customer_state_raises():
    with pytest.raises(ValueError, match="Customer State"):
        clean_row(**{"Customer State": "00000", "Customer City": "Testville"})


def test_dates_are_month_first():
    row = clean_row()
    assert row["order_date"] == pd.Timestamp(2018, 1, 31, 22, 56)
    assert row["shipping_date"] == pd.Timestamp(2018, 2, 3, 22, 56)


def test_bad_date_raises():
    with pytest.raises(ValueError):
        clean_row(**{"order date (DateOrders)": "31/31/2018 22:56"})


def test_float_noise_is_rounded():
    row = clean_row()
    assert row["order_item_total"] == 314.64
    assert row["order_item_discount_rate"] == 0.04


@pytest.mark.parametrize(
    "status, expected", [("Shipping canceled", 1), ("Late delivery", 0)]
)
def test_canceled_flag(status, expected):
    assert clean_row(**{"Delivery Status": status})["is_canceled"] == expected


def test_delay_days_is_actual_minus_scheduled():
    assert clean_row()["delay_days"] == -1


def test_missing_source_column_raises():
    with pytest.raises(ValueError, match="Market"):
        clean_data.clean(pd.DataFrame([BASE_ROW]).drop(columns="Market"))


def test_duplicate_order_item_raises():
    with pytest.raises(ValueError, match="Order Item Id"):
        clean_data.clean(pd.DataFrame([BASE_ROW, BASE_ROW]))


def test_input_is_not_modified():
    raw = pd.DataFrame([BASE_ROW])
    before = raw.copy()
    clean_data.clean(raw)
    pd.testing.assert_frame_equal(raw, before)


# --- Milestone 1 gate, on the real dataset ---


@pytest.fixture(scope="module")
def raw():
    if not RAW_PATH.exists():
        pytest.skip("raw dataset not available")
    return pd.read_csv(RAW_PATH, encoding="latin-1")


@pytest.fixture(scope="module")
def cleaned(raw):
    return clean_data.clean(raw)


def test_every_row_is_kept_with_unique_items(raw, cleaned):
    assert len(cleaned) == len(raw) == 180_519
    assert cleaned["order_item_id"].is_unique
    assert set(cleaned["order_item_id"]) == set(raw["Order Item Id"])


def test_expected_columns(cleaned):
    assert len(clean_data.COLUMN_NAMES) == 34
    expected = list(clean_data.COLUMN_NAMES.values()) + ["is_canceled", "delay_days"]
    assert list(cleaned.columns) == expected


def test_no_pii_columns(cleaned):
    banned = (
        "email", "password", "fname", "lname", "street",
        "zipcode", "latitude", "longitude", "customer_city",
    )
    assert [c for c in cleaned if any(b in c for b in banned)] == []


def test_customer_state_holds_only_state_codes(cleaned):
    assert cleaned["customer_state"].str.fullmatch("[A-Z]{2}").all()


def test_no_missing_values(cleaned):
    assert cleaned.isna().sum().sum() == 0


def test_text_is_tidy(cleaned):
    for c in cleaned.select_dtypes("string"):
        values = pd.Series(cleaned[c].unique())
        assert not values.str.contains(r"^\s|\s$|\s{2,}|[\x80-\x9f]").any(), c


def test_no_identical_columns(cleaned):
    pairs = combinations(cleaned.columns, 2)
    assert [p for p in pairs if cleaned[p[0]].equals(cleaned[p[1]])] == []


def test_dropped_duplicate_columns_matched_the_kept_ones(raw):
    for dropped, kept in clean_data.DUPLICATE_OF.items():
        assert raw[dropped].equals(raw[kept]), dropped


def test_dates_agree_with_shipping_days(cleaned):
    assert (cleaned["shipping_date"] >= cleaned["order_date"]).all()
    calendar_days = (
        cleaned["shipping_date"].dt.normalize() - cleaned["order_date"].dt.normalize()
    ).dt.days
    assert (calendar_days == cleaned["days_shipping_actual"]).all()


def test_canceled_rows(cleaned):
    canceled = cleaned[cleaned["is_canceled"] == 1]
    assert len(canceled) == 7_754
    assert (canceled["late_delivery_risk"] == 0).all()


def test_late_flag_means_positive_delay_for_shipped_rows(cleaned):
    shipped = cleaned[cleaned["is_canceled"] == 0]
    assert ((shipped["delay_days"] > 0) == (shipped["late_delivery_risk"] == 1)).all()


@pytest.mark.parametrize(
    "source", ["Sales", "Order Item Total", "Order Profit Per Order"]
)
def test_money_matches_raw(raw, cleaned, source):
    values = cleaned[clean_data.COLUMN_NAMES[source]]
    assert (values - raw[source]).abs().max() < 0.0001
    assert values.sum() == pytest.approx(raw[source].sum(), abs=1.0)


def test_saved_file_matches_pipeline(cleaned):
    if not CLEAN_PATH.exists():
        pytest.skip("run src/02_clean_data.py first")
    saved = pd.read_csv(CLEAN_PATH, parse_dates=["order_date", "shipping_date"])
    pd.testing.assert_frame_equal(saved, cleaned, check_dtype=False)
