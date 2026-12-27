"""Milestone 1, Part A: audit the raw DataCo supply chain dataset.

Reads the raw CSV without modifying it and writes a text report.
Sample values of PII columns are masked because the report is version controlled.

Usage: python src/01_data_audit.py
"""

from itertools import combinations
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_PATH = ROOT / "data" / "raw" / "DataCoSupplyChainDataset.csv"
REPORT_PATH = ROOT / "docs" / "milestone1_audit_summary.txt"

ORDER_DATE = "order date (DateOrders)"
SHIP_DATE = "shipping date (DateOrders)"
DATE_FORMAT = "%m/%d/%Y %H:%M"
VALUE_COUNT_COLUMNS = [
    "Delivery Status",
    "Late_delivery_risk",
    "Order Status",
    "Shipping Mode",
]

# PII cannot be detected reliably from values, so it is listed by hand.
DIRECT_PII = [
    "Customer Email",
    "Customer Fname",
    "Customer Lname",
    "Customer Password",
    "Customer Street",
]
INDIRECT_PII = [
    "Customer Id",
    "Order Customer Id",
    "Customer City",
    "Customer Zipcode",
    "Latitude",
    "Longitude",
]
# Repeated filler characters (XXXX, ----) or common "no value" words.
PLACEHOLDER_PATTERN = r"(?i)([x*#?._-])\1{2,}|n/?a|null|none|unknown|tbd|-|\?"


def section(title: str) -> str:
    return f"\n{'=' * 78}\n{title}\n{'=' * 78}"


def pct(count: int, total: int) -> str:
    return f"{count / total * 100:.2f}%"


def text_columns(df: pd.DataFrame) -> list[str]:
    return [c for c in df if pd.api.types.is_string_dtype(df[c])]


def sample_value(series: pd.Series) -> str:
    if series.name in DIRECT_PII + INDIRECT_PII:
        return "[masked: PII]"
    values = series.dropna()
    if values.empty:
        return "[no values]"
    text = str(values.iloc[0])
    return text if len(text) <= 45 else text[:42] + "..."


def placeholder_counts(df: pd.DataFrame) -> dict[str, int]:
    counts = {
        c: int(df[c].dropna().str.strip().str.fullmatch(PLACEHOLDER_PATTERN).sum())
        for c in text_columns(df)
    }
    return {c: n for c, n in counts.items() if n}


def whitespace_counts(df: pd.DataFrame) -> dict[str, int]:
    counts = {}
    for c in text_columns(df):
        values = df[c].dropna()
        counts[c] = int((values != values.str.strip()).sum())
    return {c: n for c, n in counts.items() if n}


def identical_columns(df: pd.DataFrame) -> list[tuple[str, str]]:
    return [(a, b) for a, b in combinations(df.columns, 2) if df[a].equals(df[b])]


def shape_section(df: pd.DataFrame) -> list[str]:
    duplicates = int(df.duplicated().sum())
    return [
        section("1. SHAPE AND DUPLICATES"),
        f"Rows:                  {len(df):,}",
        f"Columns:               {df.shape[1]}",
        f"Exact duplicate rows:  {duplicates:,} ({pct(duplicates, len(df))})",
        f"Distinct Order Id:     {df['Order Id'].nunique():,}",
        f"Distinct Order Item Id: {df['Order Item Id'].nunique():,}",
    ]


def missing_section(df: pd.DataFrame) -> list[str]:
    missing = df.isna().sum()
    missing = missing[missing > 0].sort_values(ascending=False)
    lines = [section("2. MISSING VALUES")]
    lines += [f"{c:<32}{n:>10,}{pct(n, len(df)):>10}" for c, n in missing.items()]
    lines.append(f"All other columns ({df.shape[1] - len(missing)}) are complete.")
    return lines


def profile_section(df: pd.DataFrame) -> list[str]:
    lines = [
        section("3. COLUMN PROFILE (unique counts exclude nulls)"),
        f"{'Column':<32}{'Dtype':<10}{'Unique':>9}  Sample",
        "-" * 78,
    ]
    for c in df:
        lines.append(
            f"{c:<32}{str(df[c].dtype):<10}{df[c].nunique():>9,}  {sample_value(df[c])}"
        )
    return lines


def date_section(df: pd.DataFrame) -> list[str]:
    lines = [section(f"4. DATE PARSEABILITY (strict format {DATE_FORMAT})")]
    parsed = {}
    for c in (ORDER_DATE, SHIP_DATE):
        dates = pd.to_datetime(df[c], format=DATE_FORMAT, errors="coerce")
        parsed[c] = dates
        ok = int(dates.notna().sum())
        failed = df.loc[dates.isna() & df[c].notna(), c]
        lines += [
            c,
            f"  Parsed:  {ok:,} of {len(df):,} ({pct(ok, len(df))})",
            f"  Failed:  {len(failed):,}  {failed.head(3).tolist() or ''}".rstrip(),
            f"  Range:   {dates.min()} to {dates.max()}",
            f"  Samples: {df[c].drop_duplicates().head(3).tolist()}",
        ]
    both = parsed[ORDER_DATE].notna() & parsed[SHIP_DATE].notna()
    gap = parsed[SHIP_DATE][both] - parsed[ORDER_DATE][both]
    # The dataset counts calendar days, not elapsed 24-hour periods.
    calendar_days = (
        parsed[SHIP_DATE][both].dt.normalize() - parsed[ORDER_DATE][both].dt.normalize()
    ).dt.days
    mismatch = int((calendar_days != df.loc[both, "Days for shipping (real)"]).sum())
    lines += [
        f"Shipped before ordered: {int((gap < pd.Timedelta(0)).sum()):,} rows",
        "Calendar days between the dates differ from 'Days for shipping (real)': "
        f"{mismatch:,} rows",
    ]
    return lines


def value_count_section(df: pd.DataFrame) -> list[str]:
    lines = [section("5. VALUE COUNTS")]
    for c in VALUE_COUNT_COLUMNS:
        lines.append(c)
        for value, n in df[c].value_counts(dropna=False).items():
            lines.append(f"  {value!s:<30}{n:>10,}{pct(n, len(df)):>10}")
    lines.append("Delivery Status by Late_delivery_risk")
    table = pd.crosstab(df["Delivery Status"], df["Late_delivery_risk"])
    lines += ["  " + line for line in table.to_string().splitlines()]
    return lines


def flag_section(df: pd.DataFrame) -> list[str]:
    all_null = [c for c in df if df[c].isna().all()]
    constant = [c for c in df if df[c].nunique() == 1]
    lines = [section("6. FLAGGED COLUMNS")]
    lines += [f"[DIRECT PII]    {c}" for c in DIRECT_PII]
    lines += [f"[INDIRECT PII]  {c}" for c in INDIRECT_PII]
    lines += [
        f"[PLACEHOLDER]   {c}: {n:,} rows ({pct(n, len(df))})"
        for c, n in placeholder_counts(df).items()
    ]
    lines += [f"[ALL NULL]      {c}" for c in all_null]
    lines += [f"[CONSTANT]      {c}: one value in every row" for c in constant]
    return lines


def quality_section(df: pd.DataFrame) -> list[str]:
    lines = [section("7. OTHER QUALITY NOTES")]
    lines.append("Columns with identical values in every row:")
    lines += [f"  {a}  =  {b}" for a, b in identical_columns(df)] or ["  none"]
    lines.append("Text columns with leading or trailing spaces:")
    lines += [f"  {c}: {n:,} rows" for c, n in whitespace_counts(df).items()] or [
        "  none"
    ]
    return lines


def build_report(df: pd.DataFrame) -> str:
    lines = [
        "MILESTONE 1, PART A: DATA AUDIT",
        f"Source: {RAW_PATH.relative_to(ROOT).as_posix()} (latin-1)",
    ]
    for build in (
        shape_section,
        missing_section,
        profile_section,
        date_section,
        value_count_section,
        flag_section,
        quality_section,
    ):
        lines += build(df)
    return "\n".join(lines) + "\n"


def main() -> None:
    df = pd.read_csv(RAW_PATH, encoding="latin-1")
    report = build_report(df)
    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text(report, encoding="utf-8")
    print("\n".join(shape_section(df) + missing_section(df) + flag_section(df)))
    print(f"\nFull report: {REPORT_PATH.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
