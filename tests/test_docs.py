"""Milestone 5 gate: document links resolve and headline figures match saved results."""

import re
from pathlib import Path
from urllib.parse import unquote

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = ROOT / "outputs" / "summary"
README = ROOT / "README.md"
KPI_SPEC = ROOT / "docs" / "KPI_SPEC.md"
MEMO = SUMMARY / "executive_memo.md"
CHARTS = sorted((ROOT / "outputs" / "charts").glob("*.png"))

LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")


def relative_links() -> list[tuple[Path, str]]:
    return [
        (document, target)
        for document in (README, KPI_SPEC, MEMO)
        for target in LINK.findall(document.read_text(encoding="utf-8"))
        if not re.match(r"[a-z]+:|#", target)
    ]


@pytest.mark.parametrize(
    "document, target", relative_links(), ids=lambda v: v.name if isinstance(v, Path) else v
)
def test_relative_link_resolves(document, target):
    path = (document.parent / unquote(target.split("#")[0])).resolve()
    assert path.is_file()
    # Windows ignores case but GitHub does not, so compare the real file name.
    assert path.name in {p.name for p in path.parent.iterdir()}


def test_readme_embeds_every_chart():
    text = README.read_text(encoding="utf-8")
    assert len(CHARTS) == 6
    for chart in CHARTS:
        assert f"](outputs/charts/{chart.name})" in text


def test_readme_names_every_script():
    text = README.read_text(encoding="utf-8")
    for script in (ROOT / "src").glob("*.py"):
        assert f"python src/{script.name}" in text


def test_kpi_spec_covers_every_view():
    sql = (ROOT / "sql" / "02_bottleneck_views.sql").read_text(encoding="utf-8")
    text = KPI_SPEC.read_text(encoding="utf-8")
    views = re.findall(r"CREATE OR REPLACE VIEW (\w+)", sql)
    assert len(views) == 9
    for view in views:
        assert f"`{view}`" in text


def millions(value: float) -> str:
    return f"{value / 1e6:.2f}M"


@pytest.fixture(scope="module")
def kpi():
    return pd.read_csv(SUMMARY / "kpi_overview.csv").iloc[0]


@pytest.fixture(scope="module")
def modes():
    return pd.read_csv(SUMMARY / "bottleneck_by_shipping_mode.csv")


@pytest.mark.parametrize("document", [README, KPI_SPEC], ids=lambda p: p.name)
def test_headline_figures(document, kpi):
    text = document.read_text(encoding="utf-8")
    for figure in (
        f"{kpi['late_rate_pct']:.2f}%",
        f"{kpi['shipped_orders']:,.0f}",
        millions(kpi["exposed_net_sales"]),
        millions(kpi["shipped_net_sales"]),
        millions(kpi["exposed_profit"]),
    ):
        assert figure in text, figure


def test_kpi_spec_figures(kpi, modes):
    text = KPI_SPEC.read_text(encoding="utf-8")
    expected = [
        f"{kpi['late_orders']:,.0f} ÷ {kpi['shipped_orders']:,.0f}",
        f"{kpi['canceled_rate_pct']:.2f}%",
        f"{kpi['canceled_orders']:,.0f} ÷ {kpi['total_orders']:,.0f}",
        f"{kpi['exposed_sales_share_pct']:.2f}%",
    ]
    expected += [
        f"| {r.shipping_mode} | {r.scheduled_days} | {r.avg_actual_days:.2f} "
        f"| {r.avg_delay_days:.2f} | {r.delay_variance:.2f} | {r.late_rate_pct:.2f}% |"
        for r in modes.itertuples()
    ]
    expected += [
        f"| {r.projected_late_rate_pct:.2f}% | {r.late_orders_removed:,} "
        f"| {millions(r.exposed_sales_reduction)} | {millions(r.exposed_profit_reduction)} |"
        for r in pd.read_csv(SUMMARY / "simulation_scenarios.csv").itertuples()
    ]
    assert [e for e in expected if e not in text] == []


@pytest.mark.parametrize("document", [README, MEMO], ids=lambda p: p.name)
def test_second_class_options(document, modes):
    text = " ".join(document.read_text(encoding="utf-8").split())
    days = modes.set_index("shipping_mode")
    promise = pd.read_csv(SUMMARY / "simulation_scenarios.csv").set_index("scenario")
    assert "to 4 days" in promise.loc["B", "description"]
    assert days.loc["Standard Class", "scheduled_days"] == 4
    second, standard = (
        f"{days.loc[mode, 'avg_actual_days']:.2f}" for mode in ("Second Class", "Standard Class")
    )
    assert f"({second} days against {standard})" in text
    assert re.search(r"merge.*reprice.*faster", text, re.I)
    assert "no shipping costs or fees" in text


def test_next_steps_are_in_the_same_order_everywhere():
    """README, memo and dashboard must give the same four steps in the same order."""
    note = (
        ROOT / "dashboard" / "DeliveryBottleneck.Report" / "definition" / "pages" / "fix"
        / "visuals" / "note" / "visual.json"
    )
    steps = {
        README: ["Check the timing data", "Audit carrier", "Pilot First Class at 2 days",
                 "Decide what to do with Second Class"],
        note: ["check timing data", "audit carriers", "pilot First Class at 2 days",
               "decide on Second Class"],
    }
    steps[MEMO] = steps[README]
    for document, names in steps.items():
        text = document.read_text(encoding="utf-8")
        start = text.index("ext steps") if document != note else 0
        found = [text.find(name, start) for name in names]
        assert -1 not in found, document.name
        assert found == sorted(found), document.name


def test_timing_warning_is_near_the_top_of_the_readme():
    text = README.read_text(encoding="utf-8")
    assert text.index("may be simulated") < text.index("## Dashboard")


def test_readme_findings(modes):
    text = README.read_text(encoding="utf-8")
    late = modes.set_index("shipping_mode")["late_rate_pct"]
    regions = pd.read_csv(SUMMARY / "bottleneck_by_market_region.csv")["late_rate_pct"]
    trend = pd.read_csv(SUMMARY / "monthly_late_trend.csv").set_index("order_month")
    hours = pd.read_csv(SUMMARY / "same_day_by_order_hour.csv")
    metrics = pd.read_csv(SUMMARY / "model_metrics.csv")
    validation = pd.read_csv(SUMMARY / "model_validation.csv").set_index("model")
    auc = metrics[metrics["segment"] == "overall"].set_index("model")["roc_auc"]
    scenarios = pd.read_csv(SUMMARY / "simulation_scenarios.csv").set_index("scenario")
    expected = [
        f"{late['First Class']:.2f}% late",
        f"{late['Second Class']:.2f}% late",
        f"from {regions.min():.1f}% to {regions.max():.1f}%",
        f"from {trend.loc['2017-09', 'items_per_order']:.2f} in September "
        f"to {trend.loc['2017-10', 'items_per_order']:.2f} in October",
        f"All {hours.loc[hours['order_hour'] < 12, 'shipped_orders'].sum():,} orders",
        f"all {hours.loc[hours['order_hour'] >= 12, 'shipped_orders'].sum():,} placed",
        f"added only {validation.loc['hist_gradient_boosting', 'auc_gain']:.3f} ROC-AUC",
        f"{auc['mode_plus_noon_cutoff']:.3f} against {auc['hist_gradient_boosting']:.3f}",
        f"to {scenarios.loc['C', 'projected_late_rate_pct']:.2f}%",
    ]
    assert [e for e in expected if e not in text] == []


def test_text_never_claims_to_know_arrival():
    """The data ends at the shipping date, so nothing may say an order arrived late."""
    claim = re.compile(r"(arriv\w*|deliver\w*)\s+(late|sooner|faster)", re.I)
    pages = ROOT / "dashboard" / "DeliveryBottleneck.Report" / "definition" / "pages"
    files = [
        README, KPI_SPEC, MEMO,
        ROOT / "src" / "05_impact_simulation.py", ROOT / "src" / "06_generate_charts.py",
        *pages.rglob("*.json"),
    ]
    assert len(files) > 20
    found = {f.name: m.group() for f in files if (m := claim.search(f.read_text("utf-8")))}
    assert found == {}


def test_late_is_defined_in_readme_and_kpi_spec():
    for document in (README, KPI_SPEC):
        text = " ".join(document.read_text(encoding="utf-8").split())
        assert text.count("The data has no arrival dates") == 1, document.name
