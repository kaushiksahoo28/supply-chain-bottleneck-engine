"""Milestone 4: generate the six portfolio charts in outputs/charts/.

Figures come from the MySQL views, the cleaned CSV and the saved Milestone 3 results,
and every number shown is formatted from that data.

Run src/03_load_mysql.py, src/04_risk_model.py and src/05_impact_simulation.py first.

Usage: python src/06_generate_charts.py
"""

import importlib.util
from decimal import Decimal
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # Draw to files without a display.

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import chi2_contingency

ROOT = Path(__file__).resolve().parents[1]
CHARTS = ROOT / "outputs" / "charts"
SUMMARY = ROOT / "outputs" / "summary"

BLUE = "#257de0"
ORANGE = "#f47230"
GRAY = "#b9bec5"
INK = "#191919"
MUTED = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Segoe UI", "Arial", "DejaVu Sans"],
        "font.size": 11,
        "text.color": INK,
        "axes.edgecolor": AXIS,
        "axes.labelcolor": MUTED,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlesize": 12,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.axisbelow": True,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "legend.frameon": False,
        "figure.facecolor": "white",
    }
)


def load_exporter():
    # The module name starts with a digit, so a normal import is not possible.
    spec = importlib.util.spec_from_file_location(
        "export_powerbi", ROOT / "src" / "07_export_powerbi.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_data() -> dict[str, pd.DataFrame]:
    exporter = load_exporter()
    connection = exporter.connect()
    try:
        data = {
            name.removesuffix(".csv"): exporter.fetch(connection, sql)
            for name, sql in exporter.SUMMARY_EXPORTS.items()
        }
    finally:
        connection.close()
    for df in data.values():  # MySQL returns Decimal, which Matplotlib cannot plot.
        for column in df:
            if isinstance(df[column].iloc[0], Decimal):
                df[column] = df[column].astype(float)
    data["same_day_by_order_hour"] = exporter.same_day_by_order_hour()
    data["model_metrics"] = pd.read_csv(SUMMARY / "model_metrics.csv")
    data["simulation"] = pd.read_csv(SUMMARY / "simulation_scenarios.csv")
    return data


def new_figure(title: str, subtitle: str, height: float, panels=(1, 1), **kwargs):
    """Create a figure with a left-aligned title and takeaway above the panels."""
    fig, axes = plt.subplots(*panels, figsize=(11, height), **kwargs)
    top = 1 - 1.45 / height
    fig.subplots_adjust(left=0.08, right=0.96, top=top, bottom=0.95 / height)
    fig.text(0.03, 1 - 0.42 / height, title, fontsize=17, fontweight="bold", va="center")
    fig.text(0.03, 1 - 0.80 / height, subtitle, fontsize=11.5, color=MUTED, va="center")
    return fig, axes


def finish(fig, name: str, note: str) -> None:
    fig.text(0.03, 0.22 / fig.get_figheight(), note, fontsize=9, color=MUTED, va="center")
    path = CHARTS / name
    fig.savefig(path, dpi=200)
    plt.close(fig)
    print(f"  {path.relative_to(ROOT).as_posix()}")


def bar_labels(ax, bars, labels, horizontal=False, bold=()) -> None:
    for i, (bar, label) in enumerate(zip(bars, labels)):
        weight = "bold" if i in bold else "normal"
        if horizontal:
            position = (bar.get_width(), bar.get_y() + bar.get_height() / 2)
            style = {"xytext": (5, 0), "va": "center"}
        else:
            position = (bar.get_x() + bar.get_width() / 2, bar.get_height())
            style = {"xytext": (0, 4), "ha": "center"}
        ax.annotate(
            label, position, textcoords="offset points", fontsize=10.5, color=INK,
            fontweight=weight, **style,
        )


def hide_value_axis(ax, axis: str) -> None:
    """Every bar carries its value, so the value axis is not needed."""
    if axis == "x":
        ax.set_xticks([])
        ax.spines["bottom"].set_visible(False)
    else:
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)


def shipping_mode_chart(data: dict) -> None:
    modes = data["bottleneck_by_shipping_mode"].sort_values("late_rate_pct", ascending=False)
    first, second = (
        modes.set_index("shipping_mode").loc[m] for m in ("First Class", "Second Class")
    )
    fig, (days, late) = new_figure(
        "First and Second Class break their delivery promise most often",
        f"First Class promises {first.scheduled_days:.0f} day and takes "
        f"{first.avg_actual_days:.2f}. Second Class promises {second.scheduled_days:.0f} "
        f"days and averages {second.avg_actual_days:.2f}.",
        5.8,
        (1, 2),
    )
    x = np.arange(len(modes))
    promised = days.bar(x - 0.19, modes["scheduled_days"], 0.34, color=GRAY, label="Promised")
    actual = days.bar(
        x + 0.19, modes["avg_actual_days"], 0.34, color=BLUE, label="Actual average"
    )
    bar_labels(days, promised, [f"{v:.0f}" for v in modes["scheduled_days"]])
    bar_labels(days, actual, [f"{v:.2f}" for v in modes["avg_actual_days"]])
    days.set_title("Delivery days", pad=14)
    days.set_xlabel("Shipping mode", labelpad=8)
    days.set_ylim(0, 5.3)
    days.legend(loc="upper left", ncols=2, borderaxespad=0, fontsize=10.5)

    colors = [ORANGE if v > 60 else GRAY for v in modes["late_rate_pct"]]
    bars = late.bar(x, modes["late_rate_pct"], 0.5, color=colors)
    bar_labels(late, bars, [f"{v:.2f}%" for v in modes["late_rate_pct"]], bold=(0, 1))
    late.set_title("Orders delivered late (%)", pad=14)
    late.set_xlabel("Shipping mode", labelpad=8)
    late.set_ylim(0, 116)
    for ax in (days, late):
        ax.set_xticks(x, modes["shipping_mode"])
        hide_value_axis(ax, "y")
    finish(
        fig, "01_shipping_mode_bottleneck.png",
        f"{modes['shipped_orders'].sum():,.0f} shipped orders, January 2015 to January 2018. "
        "Canceled orders excluded.",
    )


def noon_cutoff_chart(data: dict) -> None:
    hours = data["same_day_by_order_hour"]
    late = hours["late_rate_pct"]
    before, after = hours[hours["order_hour"] < 12], hours[hours["order_hour"] >= 12]
    fig, ax = new_figure(
        "Same Day delivery depends entirely on ordering before noon",
        f"{100 - before['late_rate_pct'].max():.0f}% of orders placed before 12:00 arrived "
        f"on time. {after['late_rate_pct'].min():.0f}% of orders placed from 12:00 were late.",
        5.4,
    )
    ax.bar(hours["order_hour"], 100 - late, 0.72, color=BLUE, label="On time")
    ax.bar(hours["order_hour"], late, 0.72, bottom=100 - late, color=ORANGE, label="Late")
    ax.axvline(11.5, color=INK, linewidth=1.5, linestyle=(0, (6, 4)))
    ax.set_ylim(0, 118)
    for x, text in (
        (5.5, f"Before noon: {before['shipped_orders'].sum():,} orders, all on time"),
        (17.5, f"From noon: {after['shipped_orders'].sum():,} orders, all late"),
    ):
        ax.text(x, 105, text, ha="center", va="bottom", fontsize=11.5, fontweight="bold")
    ax.set_xticks(range(0, 24, 2), [f"{h:02d}:00" for h in range(0, 24, 2)])
    ax.set_yticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("Hour the order was placed", labelpad=8)
    ax.set_ylabel("Share of Same Day orders")
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1.0), ncols=2, borderaxespad=0)
    finish(
        fig, "02_same_day_noon_cutoff.png",
        f"{hours['shipped_orders'].sum():,} shipped Same Day orders. Canceled orders "
        "excluded. Confirm the cutoff against the real dispatch process.",
    )


def region_chart(data: dict) -> None:
    regions = data["bottleneck_by_market_region"].sort_values("late_rate_pct")
    overall = data["kpi_overview"]["late_rate_pct"].iloc[0]
    on_time = regions["shipped_orders"] - regions["late_orders"]
    p_value = chi2_contingency(np.column_stack([regions["late_orders"], on_time])).pvalue
    fig, ax = new_figure(
        "Late delivery is a problem everywhere, not in a few regions",
        f"Regional late rates run from {regions['late_rate_pct'].min():.1f}% to "
        f"{regions['late_rate_pct'].max():.1f}%. The differences are consistent with "
        f"chance (p = {p_value:.2f}).",
        8.6,
    )
    fig.subplots_adjust(left=0.24)
    y = np.arange(len(regions))
    bars = ax.barh(y, regions["late_rate_pct"], 0.62, color=BLUE)
    # Labels sit at the base of the bars, clear of the overall line near the tips.
    for bar, value in zip(bars, regions["late_rate_pct"]):
        ax.text(
            1, bar.get_y() + bar.get_height() / 2, f"{value:.2f}%", va="center",
            fontsize=10.5, color="white", fontweight="bold",
        )
    ax.plot(
        [overall, overall], [-0.6, len(regions) - 0.4], color=INK, linewidth=1.5,
        linestyle=(0, (6, 4)),
    )
    ax.text(
        overall, len(regions) - 0.3, f"Overall {overall:.2f}%", ha="center", va="bottom",
        fontsize=11, fontweight="bold",
    )
    ax.set_yticks(y, [f"{r.order_region} ({r.market})" for r in regions.itertuples()])
    ax.set_ylim(-0.6, len(regions) + 0.4)
    ax.set_xlim(0, 100)
    ax.set_xticks(range(0, 101, 20), [f"{v}%" for v in range(0, 101, 20)])
    ax.set_xlabel("Share of orders delivered late", labelpad=8)
    finish(
        fig, "03_market_region_late_rates.png",
        f"{regions['shipped_orders'].sum():,.0f} shipped orders. Canceled orders excluded. "
        f"Chi-square test across {len(regions)} regions.",
    )


def model_chart(data: dict) -> None:
    metrics = data["model_metrics"]
    metrics = metrics[metrics["segment"] == "overall"].set_index("model")
    labels = {
        "shipping_mode_only": "Shipping mode only",
        "mode_plus_noon_cutoff": "Mode + noon cutoff",
        "logistic_regression": "Logistic regression",
        "hist_gradient_boosting": "Gradient boosting",
    }
    metrics = metrics.loc[list(labels)]
    gain = (
        metrics.loc["hist_gradient_boosting", "roc_auc"]
        - metrics.loc["mode_plus_noon_cutoff", "roc_auc"]
    )
    importance = pd.read_csv(SUMMARY / "feature_importance.csv")
    features = (importance["model"] == "hist_gradient_boosting").sum()
    fig, axes = new_figure(
        "A simple rule matches the complex models",
        f"Gradient boosting uses {features} features and adds only {gain:.3f} ROC-AUC over a rule "
        "that needs just the shipping mode and order time.",
        5.2,
        (1, 3),
        sharey=True,
    )
    fig.subplots_adjust(left=0.17, top=0.66, bottom=0.12, wspace=0.12)
    y = np.arange(len(metrics))[::-1]
    colors = [BLUE if m == "mode_plus_noon_cutoff" else GRAY for m in metrics.index]
    for ax, column, title in zip(
        axes,
        ("roc_auc", "pr_auc_ties_averaged", "brier"),
        (
            "ROC-AUC\n(higher is better)",
            "PR-AUC, ties averaged\n(higher is better)",
            "Brier score\n(lower is better)",
        ),
    ):
        bars = ax.barh(y, metrics[column], 0.5, color=colors)
        bar_labels(ax, bars, [f"{v:.3f}" for v in metrics[column]], horizontal=True, bold=(1,))
        ax.set_title(title, fontsize=11, pad=8)
        ax.set_xlim(0, metrics[column].max() * 1.22)
        hide_value_axis(ax, "x")
    axes[0].set_yticks(y, labels.values())
    axes[0].get_yticklabels()[1].set(fontweight="bold", color=INK)
    finish(
        fig, "04_model_comparison.png",
        f"{metrics['n_orders'].iloc[0]:,} test orders, July 2017 to January 2018. Blue marks "
        "the recommended model.",
    )


def simulation_chart(data: dict) -> None:
    results = data["simulation"]
    baseline = results["baseline_late_rate_pct"].iloc[0]
    best = results.loc[results["projected_late_rate_pct"].idxmin()]
    names = {
        "A": "A: First Class\n1 to 2 days",
        "B": "B: Second Class\n2 to 4 days",
        "C": "C: A and B\ncombined",
        "D": "D: Standard Class\n4 to 5 days",
    }
    fig, (rate, profit) = new_figure(
        "Promises that match actual performance would cut the late rate most",
        f"Resetting First and Second Class together takes the late rate from {baseline:.2f}% "
        f"to {best['projected_late_rate_pct']:.2f}%, without any order arriving sooner.",
        5.8,
        (1, 2),
        sharey=True,
    )
    fig.subplots_adjust(left=0.17, wspace=0.12)
    y = np.arange(len(results) + 1)[::-1]
    colors = [BLUE if s == best["scenario"] else GRAY for s in results["scenario"]]
    rates = [baseline, *results["projected_late_rate_pct"]]
    bars = rate.barh(y, rates, 0.5, color=[ORANGE, *colors])
    highlight = (0, 1 + list(results["scenario"]).index(best["scenario"]))
    bar_labels(rate, bars, [f"{v:.2f}%" for v in rates], horizontal=True, bold=highlight)
    rate.set_yticks(y, ["Today's promises", *names.values()])
    rate.set_title("Late rate", pad=10)
    rate.set_xlim(0, 70)

    removed = [0, *results["exposed_profit_reduction"]]
    bars = profit.barh(y, removed, 0.5, color=["none", *colors])
    labels = ["Baseline", *[f"{v / 1e6:.2f}M" for v in results["exposed_profit_reduction"]]]
    bar_labels(profit, bars, labels, horizontal=True, bold=highlight[1:])
    profit.set_title("Exposed profit removed", pad=10)
    profit.set_xlim(0, max(removed) * 1.2)
    for ax in (rate, profit):
        hide_value_axis(ax, "x")
    finish(
        fig, "05_sla_simulation_impact.png",
        "SLA exposure reduction, not cost savings: the data has no shipping costs, and "
        "customers' reaction to longer promises is not modeled.",
    )


def monthly_chart(data: dict) -> None:
    trend = data["monthly_late_trend"]
    month = pd.to_datetime(trend["order_month"])
    shift = pd.Timestamp("2017-10-01")
    before = trend[month < shift].iloc[-1]
    last = trend.iloc[-1]
    fig, axes = new_figure(
        "Orders got smaller in October 2017, but the late rate barely moved",
        f"Items per order fell from {before['items_per_order']:.2f} in September 2017 to "
        f"{last['items_per_order']:.2f} by January 2018. The monthly late rate stayed "
        f"between {trend['late_rate_pct'].min():.0f}% and {trend['late_rate_pct'].max():.0f}%.",
        8.2,
        (3, 1),
        sharex=True,
    )
    fig.subplots_adjust(hspace=0.38)
    panels = (
        ("late_rate_pct", "Late rate", 100, [0, 50, 100], "{:.0f}%", "{:.1f}%"),
        ("items_per_order", "Items per order", 4, [0, 2, 4], "{:.0f}", "{:.2f}"),
        ("net_sales_per_order", "Net sales per order", 800, [0, 400, 800], "{:.0f}", "{:.0f}"),
    )
    for ax, (column, title, top, ticks, tick_format, label_format) in zip(axes, panels):
        ax.grid(axis="y", color=GRID, linewidth=1)
        ax.plot(month, trend[column], color=BLUE, linewidth=2, solid_capstyle="round")
        ax.axvline(shift, color=INK, linewidth=1.5, linestyle=(0, (6, 4)))
        ax.plot(month.iloc[-1], last[column], "o", color=BLUE, markersize=8, mec="white", mew=2)
        ax.annotate(
            label_format.format(last[column]), (month.iloc[-1], last[column]),
            xytext=(8, 0), textcoords="offset points", va="center", fontweight="bold",
        )
        ax.set_title(title, pad=8)
        ax.set_ylim(0, top)
        ax.set_yticks(ticks, [tick_format.format(t) for t in ticks])
        ax.spines["left"].set_visible(False)
    axes[0].annotate(
        "October 2017", (shift, 90), xytext=(-6, 0), textcoords="offset points",
        ha="right", va="top", fontsize=10.5, fontweight="bold",
    )
    years = pd.date_range("2015-01-01", "2018-01-01", freq="YS")
    axes[-1].set_xticks(years, [f"January {d.year}" for d in years])
    axes[-1].tick_params(axis="x", pad=10)
    axes[-1].set_xlim(month.iloc[0], pd.Timestamp("2018-03-20"))
    axes[-1].set_xlabel("Order month", labelpad=8)
    finish(
        fig, "06_monthly_trend_oct2017_shift.png",
        f"{trend['shipped_orders'].sum():,.0f} shipped orders. Canceled orders excluded. "
        "Net sales are after discount, in the dataset's currency unit.",
    )


def main() -> None:
    CHARTS.mkdir(parents=True, exist_ok=True)
    data = load_data()
    print("Saved:")
    for draw in (
        shipping_mode_chart, noon_cutoff_chart, region_chart, model_chart,
        simulation_chart, monthly_chart,
    ):
        draw(data)


if __name__ == "__main__":
    main()
