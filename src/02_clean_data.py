"""Milestone 1, Part B: clean the raw DataCo supply chain dataset.

Reads the raw CSV without modifying it, then writes data/processed/orders_clean.csv
and docs/cleaning_log.md. The log is generated so its counts always match the data.

Usage: python src/02_clean_data.py
"""

from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "DataCoSupplyChainDataset.csv"
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"
LOG_PATH = ROOT / "docs" / "cleaning_log.md"

DATE_FORMAT = "%m/%d/%Y %H:%M"
CANCELED = "Shipping canceled"

# Source columns to keep, in output order, with their clean names.
COLUMN_NAMES = {
    "Order Item Id": "order_item_id",
    "Order Id": "order_id",
    "order date (DateOrders)": "order_date",
    "shipping date (DateOrders)": "shipping_date",
    "Days for shipping (real)": "days_shipping_actual",
    "Days for shipment (scheduled)": "days_shipping_scheduled",
    "Shipping Mode": "shipping_mode",
    "Delivery Status": "delivery_status",
    "Late_delivery_risk": "late_delivery_risk",
    "Order Status": "order_status",
    "Type": "payment_type",
    "Customer Id": "customer_id",
    "Customer Segment": "customer_segment",
    "Customer State": "customer_state",
    "Customer Country": "customer_country",
    "Market": "market",
    "Order Region": "order_region",
    "Order Country": "order_country",
    "Order State": "order_state",
    "Order City": "order_city",
    "Department Id": "department_id",
    "Department Name": "department_name",
    "Category Id": "category_id",
    "Category Name": "category_name",
    "Product Card Id": "product_id",
    "Product Name": "product_name",
    "Product Price": "product_price",
    "Order Item Quantity": "order_item_quantity",
    "Sales": "sales",
    "Order Item Discount": "order_item_discount",
    "Order Item Discount Rate": "order_item_discount_rate",
    "Order Item Total": "order_item_total",
    "Order Item Profit Ratio": "order_item_profit_ratio",
    "Order Profit Per Order": "order_item_profit",
}

# Dropped column -> identical column that is kept.
DUPLICATE_OF = {
    "Benefit per order": "Order Profit Per Order",
    "Sales per customer": "Order Item Total",
    "Product Category Id": "Category Id",
    "Order Customer Id": "Customer Id",
    "Order Item Cardprod Id": "Product Card Id",
    "Order Item Product Price": "Product Price",
}

# Dropped column -> reason.
DROPPED = {
    "Customer Email": "Direct PII (masked in the source)",
    "Customer Password": "Direct PII (masked in the source)",
    "Customer Fname": "Direct PII",
    "Customer Lname": "Direct PII",
    "Customer Street": "Direct PII",
    "Customer City": "Indirect PII",
    "Customer Zipcode": "Indirect PII",
    "Latitude": "Indirect PII",
    "Longitude": "Indirect PII",
    "Product Description": "Empty in every row",
    "Product Status": "Same value in every row",
    "Order Zipcode": "Mostly missing",
    "Product Image": "No analytical use",
    **{c: f"Identical to `{kept}`" for c, kept in DUPLICATE_OF.items()},
}

# File bytes 0x80-0x9F are Windows-1252 letters and punctuation, which latin-1
# reads as invisible control characters.
CP1252_REPAIRS = str.maketrans(
    {
        chr(code): bytes([code]).decode("cp1252")
        for code in range(0x80, 0xA0)
        if code not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)  # undefined in cp1252
    }
)


def text_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df if pd.api.types.is_string_dtype(df[c])]


def tidy_text(series: pd.Series) -> pd.Series:
    # Columns repeat few distinct values, so tidy each value once.
    tidy = {v: " ".join(v.translate(CP1252_REPAIRS).split()) for v in series.unique()}
    return series.map(tidy)


def shifted_state_rows(df: pd.DataFrame) -> pd.Series:
    """Rows where the address shifted: zipcode in state, state code in city."""
    return df["Customer State"].str.fullmatch(r"\d{5}")


def validate_raw(df: pd.DataFrame) -> None:
    expected = set(COLUMN_NAMES) | set(DROPPED)
    if set(df.columns) != expected:
        raise ValueError(
            f"Unexpected source columns: {sorted(expected ^ set(df.columns))}"
        )
    if not df["Order Item Id"].is_unique:
        raise ValueError("Order Item Id is not unique")
    shifted = shifted_state_rows(df)
    if not df.loc[shifted, "Customer City"].str.fullmatch("[A-Z]{2}").all():
        raise ValueError("Customer State holds a zipcode that cannot be repaired")


def clean(raw: pd.DataFrame) -> pd.DataFrame:
    validate_raw(raw)
    df = raw[list(COLUMN_NAMES)].copy()

    df["Customer State"] = df["Customer State"].mask(
        shifted_state_rows(raw), raw["Customer City"]
    )
    df = df.rename(columns=COLUMN_NAMES)

    for c in ("order_date", "shipping_date"):
        df[c] = pd.to_datetime(df[c], format=DATE_FORMAT)
    for c in text_columns(df):
        df[c] = tidy_text(df[c])
    # The source stores two-decimal values with float noise (314.6400146).
    for c in df.select_dtypes("float"):
        df[c] = df[c].round(2)

    df["is_canceled"] = (df["delivery_status"] == CANCELED).astype(int)
    df["delay_days"] = df["days_shipping_actual"] - df["days_shipping_scheduled"]
    return df


def build_log(raw: pd.DataFrame, df: pd.DataFrame) -> str:
    kept_text = [c for c in text_columns(raw) if c in COLUMN_NAMES]
    spaces = {
        c: int(raw[c].str.contains(r"^\s|\s$|\s{2,}").sum())
        for c in kept_text
    }
    broken = {c: int(raw[c].str.contains(r"[\x80-\x9f]").sum()) for c in kept_text}
    lost = {c: int(raw[c].str.contains("?", regex=False).sum()) for c in kept_text}
    canceled = int(df["is_canceled"].sum())

    def counts(values: dict[str, int]) -> list[str]:
        return [f"| `{COLUMN_NAMES[c]}` | {n:,} |" for c, n in values.items() if n]

    lines = [
        "# Cleaning Log",
        "",
        "Generated by `src/02_clean_data.py`. Do not edit by hand.",
        "",
        "| | Raw | Clean |",
        "|---|---|---|",
        f"| Rows | {len(raw):,} | {len(df):,} |",
        f"| Columns | {raw.shape[1]} | {df.shape[1]} "
        f"({len(COLUMN_NAMES)} source + {df.shape[1] - len(COLUMN_NAMES)} derived) |",
        f"| Missing values | {int(raw.isna().sum().sum()):,} "
        f"| {int(df.isna().sum().sum()):,} |",
        "",
        f"## 1. Columns dropped ({len(DROPPED)})",
        "",
        "| Column | Reason |",
        "|---|---|",
        *[f"| `{c}` | {reason} |" for c, reason in DROPPED.items()],
        "",
        "## 2. Values corrected",
        "",
        f"**Customer state:** {int(shifted_state_rows(raw).sum())} rows held a zipcode "
        "because the address had shifted by one column. The state code was restored "
        "from `Customer City`.",
        "",
        "**Spaces:** leading, trailing and repeated spaces were removed.",
        "",
        "| Column | Rows changed |",
        "|---|---|",
        *counts(spaces),
        "",
        "**Broken characters:** Windows-1252 characters that latin-1 reads as control "
        "characters were restored.",
        "",
        "| Column | Rows changed |",
        "|---|---|",
        *counts(broken),
        "",
        "**Dates:** both date columns were parsed as month-first (`" + DATE_FORMAT + "`) "
        "and saved in ISO format.",
        "",
        "**Decimals:** money and rate columns were rounded to two decimals to remove "
        "floating-point noise. Effect on totals:",
        "",
        "| Column | Raw total | Clean total |",
        "|---|---|---|",
        *[
            f"| `{COLUMN_NAMES[c]}` | {raw[c].sum():,.2f} "
            f"| {df[COLUMN_NAMES[c]].sum():,.2f} |"
            for c in ("Sales", "Order Item Total", "Order Profit Per Order")
        ],
        "",
        "## 3. Columns added",
        "",
        "| Column | Definition |",
        "|---|---|",
        f"| `is_canceled` | 1 when `delivery_status` is `{CANCELED}` ({canceled:,} rows) |",
        "| `delay_days` | `days_shipping_actual` minus `days_shipping_scheduled` |",
        "",
        "Both are post-order information and must not be used as model features.",
        "",
        "## 4. Known issues left as is",
        "",
        f"- The {canceled:,} canceled rows keep `late_delivery_risk = 0`. Filter on "
        "`is_canceled = 0` for late-rate KPIs.",
        "- Some place names contain `?` where the source lost a letter. The original "
        "cannot be recovered reliably. Rows affected: "
        + (", ".join(f"`{COLUMN_NAMES[c]}` {n:,}" for c, n in lost.items() if n) or "none")
        + ".",
        "- Country names stay in the source language (Spanish).",
        "- `customer_id` is kept for internal joins and must not be exported.",
        "",
        "## 5. Column names",
        "",
        "| Source | Clean |",
        "|---|---|",
        *[f"| `{source}` | `{name}` |" for source, name in COLUMN_NAMES.items()],
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    raw = pd.read_csv(RAW_PATH, encoding="latin-1")
    df = clean(raw)
    CLEAN_PATH.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(CLEAN_PATH, index=False, encoding="utf-8")
    LOG_PATH.write_text(build_log(raw, df), encoding="utf-8")
    print(f"Rows:    {len(raw):,} -> {len(df):,}")
    print(f"Columns: {raw.shape[1]} -> {df.shape[1]}")
    print(f"Wrote {CLEAN_PATH.relative_to(ROOT).as_posix()}")
    print(f"Wrote {LOG_PATH.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
