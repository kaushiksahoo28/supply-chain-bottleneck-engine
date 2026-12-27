"""Milestone 3: pre-shipment late-delivery risk model.

Goal: score the chance that an order ships late, using only information known when the
order is placed. Success criterion: a more complex model is recommended only if it
beats a simpler one by at least Config.min_auc_gain ROC-AUC on the validation period, with
a 95% bootstrap interval above zero. The test period plays no part in the choice. It is used
only afterwards, to report final scores.

Writes model_validation.csv, model_metrics.csv and feature_importance.csv in
outputs/summary/, and docs/milestone3_modeling_summary.md.

Usage: python src/04_risk_model.py
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    precision_recall_fscore_support,
    roc_auc_score,
)
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

ROOT = Path(__file__).resolve().parents[1]
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"
VALIDATION_PATH = ROOT / "outputs" / "summary" / "model_validation.csv"
METRICS_PATH = ROOT / "outputs" / "summary" / "model_metrics.csv"
IMPORTANCE_PATH = ROOT / "outputs" / "summary" / "feature_importance.csv"
REPORT_PATH = ROOT / "docs" / "milestone3_modeling_summary.md"


@dataclass(frozen=True)
class Config:
    seed: int = 42
    validation_start: str = "2017-01-01"
    test_start: str = "2017-07-01"
    regime_shift: str = "2017-10-01"
    threshold: float = 0.5
    min_auc_gain: float = 0.01
    bootstrap_rounds: int = 300


CONFIG = Config()

# The only source columns that may reach the model: all are known at order time.
SOURCE_COLUMNS = [
    "order_id", "order_item_id", "order_date", "shipping_mode", "market",
    "order_region", "order_country", "customer_segment", "payment_type",
    "department_name", "category_id", "order_item_quantity", "sales",
    "order_item_discount", "order_item_total", "order_item_profit",
]
TARGET = "late_delivery_risk"

# Scheduled days are left out because each shipping mode has exactly one value.
CATEGORICAL = [
    "shipping_mode", "market", "order_region", "order_country", "customer_segment",
    "payment_type", "main_department", "main_category",
]
NUMERIC = [
    "same_day_after_noon", "order_hour", "order_day_of_week", "order_month",
    "item_count", "total_quantity", "category_count", "net_sales", "discount_rate",
    "profit_margin",
]
FEATURES = CATEGORICAL + NUMERIC

# Simplest first. The recommendation walks up this list.
MODEL_LABELS = {
    "shipping_mode_only": "Shipping mode only",
    "mode_plus_noon_cutoff": "Shipping mode + Same Day noon cutoff",
    "logistic_regression": "Logistic regression (all features)",
    "hist_gradient_boosting": "Gradient boosting (all features)",
}
SEGMENT_LABELS = {
    "overall": "Overall",
    "pre_oct_2017": "Before October 2017",
    "oct_2017_onward": "October 2017 onward",
}


class RateTable:
    """Predicts the training late rate of each group."""

    def __init__(self, keys: list[str]):
        self.keys = keys

    def fit(self, x: pd.DataFrame, y: pd.Series) -> "RateTable":
        self.rates_ = y.groupby([x[k] for k in self.keys]).mean().rename("rate")
        self.overall_ = y.mean()
        return self

    def predict_proba(self, x: pd.DataFrame) -> np.ndarray:
        late = x[self.keys].join(self.rates_, on=self.keys)["rate"]
        late = late.fillna(self.overall_).to_numpy()
        return np.column_stack([1 - late, late])


def load_items() -> pd.DataFrame:
    """Shipped order items only. Cancellation filters rows and is never a feature."""
    items = pd.read_csv(CLEAN_PATH, parse_dates=["order_date", "shipping_date"])
    return items[items["is_canceled"] == 0].reset_index(drop=True)


def build_orders(items: pd.DataFrame) -> pd.DataFrame:
    """One row per order: order_id, order_date, FEATURES and the is_late target."""
    known = items[SOURCE_COLUMNS]  # Post-order columns are out of reach from here on.
    # The main item is the one with the highest net sales.
    ranked = known.sort_values(
        ["order_id", "order_item_total", "order_item_id"], ascending=[True, False, True]
    )
    grouped = ranked.groupby("order_id")
    orders = grouped[
        ["order_date", "shipping_mode", "market", "order_region", "order_country",
         "customer_segment", "payment_type"]
    ].first()
    orders["main_department"] = grouped["department_name"].first()
    orders["main_category"] = grouped["category_id"].first().astype(str)
    orders["order_hour"] = orders["order_date"].dt.hour
    orders["order_day_of_week"] = orders["order_date"].dt.day_of_week
    orders["order_month"] = orders["order_date"].dt.month
    orders["same_day_after_noon"] = (
        (orders["shipping_mode"] == "Same Day") & (orders["order_hour"] >= 12)
    ).astype(int)
    orders["item_count"] = grouped.size()
    orders["total_quantity"] = grouped["order_item_quantity"].sum()
    orders["category_count"] = grouped["category_id"].nunique()
    orders["net_sales"] = grouped["order_item_total"].sum()
    orders["discount_rate"] = (
        grouped["order_item_discount"].sum() / grouped["sales"].sum()
    )
    orders["profit_margin"] = grouped["order_item_profit"].sum() / orders["net_sales"]
    orders["is_late"] = items.groupby("order_id")[TARGET].first()
    return orders.reset_index()[["order_id", "order_date", *FEATURES, "is_late"]]


def split_orders(orders: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Chronological split.

    Leakage audit: does training contain information about a test order? No. Each order
    is one row, every training order was placed before every test order, and encoders,
    scalers and late rates are fitted on training rows only.
    """
    date = orders["order_date"]
    return {
        "train": orders[date < CONFIG.validation_start],
        "validation": orders[
            (date >= CONFIG.validation_start) & (date < CONFIG.test_start)
        ],
        "test": orders[date >= CONFIG.test_start],
    }


def test_segments(test: pd.DataFrame) -> dict[str, pd.DataFrame]:
    before = test["order_date"] < CONFIG.regime_shift
    return {
        "overall": test,
        "pre_oct_2017": test[before],
        "oct_2017_onward": test[~before],
    }


test_segments.__test__ = False  # Stops pytest from collecting it if imported.


def logistic_model(**params):
    encoder = ColumnTransformer(
        [
            (
                "category",
                OneHotEncoder(min_frequency=50, handle_unknown="infrequent_if_exist"),
                CATEGORICAL,
            ),
            ("number", StandardScaler(), NUMERIC),
        ],
        verbose_feature_names_out=False,
    )
    return make_pipeline(encoder, LogisticRegression(max_iter=2_000, **params))


def boosting_model(**params):
    encoder = ColumnTransformer(
        [
            (
                "category",
                OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1),
                CATEGORICAL,
            ),
            ("number", "passthrough", NUMERIC),
        ]
    )
    return make_pipeline(
        encoder,
        HistGradientBoostingClassifier(
            categorical_features=list(range(len(CATEGORICAL))),
            learning_rate=0.05,
            min_samples_leaf=100,
            early_stopping=False,
            random_state=CONFIG.seed,
            **params,
        ),
    )


LOGISTIC_GRID = [{"alpha": a} for a in (1000.0, 100.0, 10.0, 1.0, 0.1)]
BOOSTING_GRID = [
    {"max_leaf_nodes": leaves, "max_iter": rounds}
    for leaves in (4, 8, 16)
    for rounds in (50, 150)
]


def late_probability(model, x: pd.DataFrame) -> np.ndarray:
    return model.predict_proba(x[FEATURES])[:, 1]


def tune(build, grid: list[dict], splits: dict) -> dict:
    """Pick the settings with the best validation ROC-AUC. The test set is not used."""
    train, validation = splits["train"], splits["validation"]

    def score(params: dict) -> float:
        model = build(**params).fit(train[FEATURES], train["is_late"])
        return roc_auc_score(validation["is_late"], late_probability(model, validation))

    return max(grid, key=score)


def fit_models(params: dict, history: pd.DataFrame) -> dict:
    """Fit every model on the given orders."""
    models = {
        "shipping_mode_only": RateTable(["shipping_mode"]),
        "mode_plus_noon_cutoff": RateTable(["shipping_mode", "same_day_after_noon"]),
        "logistic_regression": logistic_model(**params["logistic_regression"]),
        "hist_gradient_boosting": boosting_model(**params["hist_gradient_boosting"]),
    }
    for model in models.values():
        model.fit(history[FEATURES], history["is_late"])
    return models


def calibration_error(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    """Average gap between predicted and observed late rate, weighted by bin size."""
    index = np.minimum((p * bins).astype(int), bins - 1)
    gaps = [
        abs(p[index == b].mean() - y[index == b].mean()) * (index == b).mean()
        for b in np.unique(index)
    ]
    return float(sum(gaps))


def pr_auc_ties_averaged(y: np.ndarray, p: np.ndarray, rounds: int = 20) -> float:
    """PR-AUC with tied scores put in random order, averaged over several orders.

    Average precision treats a block of tied scores as one step, which understates
    models that give only a few distinct scores.
    """
    rng = np.random.default_rng(CONFIG.seed)
    values = []
    for _ in range(rounds):
        rank = np.empty(len(p))
        rank[np.lexsort((rng.random(len(p)), p))] = np.arange(len(p))
        values.append(average_precision_score(y, rank))
    return float(np.mean(values))


def bootstrap_auc(y: np.ndarray, scores: dict[str, np.ndarray]) -> pd.DataFrame:
    """ROC-AUC of each model on the same resampled orders, one row per round."""
    rng = np.random.default_rng(CONFIG.seed)
    rounds = []
    for _ in range(CONFIG.bootstrap_rounds):
        pick = rng.integers(0, len(y), len(y))
        rounds.append({m: roc_auc_score(y[pick], p[pick]) for m, p in scores.items()})
    return pd.DataFrame(rounds)


def evaluate(models: dict, test: pd.DataFrame) -> pd.DataFrame:
    """Final test scores of the refitted models."""
    rows = []
    for segment, frame in test_segments(test).items():
        y = frame["is_late"].to_numpy()
        scores = {m: late_probability(model, frame) for m, model in models.items()}
        samples = bootstrap_auc(y, scores)
        for name, p in scores.items():
            predicted = (p >= CONFIG.threshold).astype(int)
            precision, recall, f1, _ = precision_recall_fscore_support(
                y, predicted, average="binary", zero_division=0
            )
            tn, fp, fn, tp = confusion_matrix(y, predicted, labels=[0, 1]).ravel()
            gain = samples[name] - samples["shipping_mode_only"]
            auc = roc_auc_score(y, p)
            rows.append(
                {
                    "model": name,
                    "segment": segment,
                    "n_orders": len(y),
                    "late_rate": y.mean(),
                    "roc_auc": auc,
                    "roc_auc_low": samples[name].quantile(0.025),
                    "roc_auc_high": samples[name].quantile(0.975),
                    "auc_gain_vs_mode_only": auc
                    - roc_auc_score(y, scores["shipping_mode_only"]),
                    "auc_gain_low": gain.quantile(0.025),
                    "auc_gain_high": gain.quantile(0.975),
                    "pr_auc": average_precision_score(y, p),
                    "pr_auc_ties_averaged": pr_auc_ties_averaged(y, p),
                    "f1": f1,
                    "precision": precision,
                    "recall": recall,
                    "brier": brier_score_loss(y, p),
                    "calibration_error": calibration_error(y, p),
                    "tn": tn,
                    "fp": fp,
                    "fn": fn,
                    "tp": tp,
                }
            )
    return pd.DataFrame(rows)


def compare_models(auc: dict[str, float], samples: pd.DataFrame) -> tuple[str, list]:
    """Move to a more complex model only when it clearly beats the current choice."""
    names = list(MODEL_LABELS)
    choice, steps = names[0], []
    for challenger in names[1:]:
        gain = samples[challenger] - samples[choice]
        step = {
            "challenger": challenger,
            "current": choice,
            "gain": auc[challenger] - auc[choice],
            "low": gain.quantile(0.025),
            "high": gain.quantile(0.975),
        }
        step["accepted"] = bool(step["gain"] >= CONFIG.min_auc_gain and step["low"] > 0)
        steps.append(step)
        if step["accepted"]:
            choice = challenger
    return choice, steps


def select_model(splits: dict) -> tuple[str, dict, pd.DataFrame]:
    """Tune and choose a model: fit on train only, compare on validation only.

    Returns the chosen model, the tuned settings and the validation comparison.
    """
    train, validation = splits["train"], splits["validation"]
    params = {
        "logistic_regression": tune(logistic_model, LOGISTIC_GRID, splits),
        "hist_gradient_boosting": tune(boosting_model, BOOSTING_GRID, splits),
    }
    models = fit_models(params, train)
    y = validation["is_late"].to_numpy()
    scores = {m: late_probability(model, validation) for m, model in models.items()}
    samples = bootstrap_auc(y, scores)
    auc = {m: roc_auc_score(y, p) for m, p in scores.items()}
    choice, steps = compare_models(auc, samples)

    by_challenger = {s["challenger"]: s for s in steps}
    rows = []
    for name in MODEL_LABELS:
        step = by_challenger.get(name, {})
        rows.append(
            {
                "model": name,
                "n_orders": len(y),
                "roc_auc": auc[name],
                "roc_auc_low": samples[name].quantile(0.025),
                "roc_auc_high": samples[name].quantile(0.975),
                "compared_with": step.get("current", ""),
                "auc_gain": step.get("gain"),
                "auc_gain_low": step.get("low"),
                "auc_gain_high": step.get("high"),
                "accepted": step.get("accepted", ""),
                "chosen": name == choice,
            }
        )
    return choice, params, pd.DataFrame(rows)


def importance_table(models: dict, test: pd.DataFrame) -> pd.DataFrame:
    logistic = models["logistic_regression"]
    coefficients = pd.DataFrame(
        {
            "model": "logistic_regression",
            "measure": "coefficient",
            "feature": logistic[0].get_feature_names_out(),
            "value": logistic[-1].coef_[0],
        }
    )
    result = permutation_importance(
        models["hist_gradient_boosting"],
        test[FEATURES],
        test["is_late"],
        scoring="roc_auc",
        n_repeats=5,
        random_state=CONFIG.seed,
    )
    permutation = pd.DataFrame(
        {
            "model": "hist_gradient_boosting",
            "measure": "roc_auc_drop_when_shuffled",
            "feature": FEATURES,
            "value": result.importances_mean,
        }
    )
    table = pd.concat([permutation, coefficients], ignore_index=True)
    order = table["value"].abs().sort_values(ascending=False).index
    return table.loc[order].sort_values("model", kind="stable").reset_index(drop=True)


def metric_rows(metrics: pd.DataFrame, segment: str) -> list[str]:
    rows = []
    for r in metrics[metrics["segment"] == segment].itertuples():
        rows.append(
            f"| {MODEL_LABELS[r.model]} | {r.roc_auc:.4f} ({r.roc_auc_low:.4f} to "
            f"{r.roc_auc_high:.4f}) | {r.pr_auc:.4f} | {r.pr_auc_ties_averaged:.4f} "
            f"| {r.f1:.4f} | {r.precision:.4f} "
            f"| {r.recall:.4f} | {r.brier:.4f} |"
        )
    return rows


def build_report(
    splits: dict,
    metrics: pd.DataFrame,
    importance: pd.DataFrame,
    params: dict,
    choice: str,
    validation: pd.DataFrame,
    models: dict,
) -> str:
    overall = metrics[metrics["segment"] == "overall"].set_index("model")
    test = splits["test"]
    y = test["is_late"]
    always_late_f1 = 2 * y.mean() / (1 + y.mean())
    segments = test_segments(test)

    lines = [
        "# Milestone 3: Late-Delivery Risk Model",
        "",
        "Generated by `src/04_risk_model.py`. Do not edit by hand.",
        "",
        "## Recommendation",
        "",
        f"**Use: {MODEL_LABELS[choice]}.** It was chosen on the validation period and scores "
        f"{overall.loc[choice, 'roc_auc']:.4f} ROC-AUC on the test period.",
        "",
        "## How the model was chosen",
        "",
        "1. Every model was fitted on the training period only.",
        "2. The models were compared on the validation period, simplest first. A more complex "
        f"model is chosen only if it adds at least {CONFIG.min_auc_gain:.2f} ROC-AUC and the "
        "95% bootstrap interval of the gain is above zero.",
        "3. Every model was then refitted on train + validation and scored on the test period. "
        "The test period had no part in the choice. `tests/test_modeling.py` flips every test "
        "label and checks that the same model is chosen.",
        "",
        f"Validation comparison ({validation['n_orders'].iloc[0]:,} orders):",
        "",
        "| Model | Validation ROC-AUC (95% interval) | Compared with "
        "| ROC-AUC gain (95% interval) | Accepted |",
        "|---|---|---|---|---|",
        *[
            f"| {MODEL_LABELS[r.model]} | {r.roc_auc:.4f} ({r.roc_auc_low:.4f} to "
            f"{r.roc_auc_high:.4f}) | "
            + (
                f"{MODEL_LABELS[r.compared_with]} | {r.auc_gain:+.4f} "
                f"({r.auc_gain_low:+.4f} to {r.auc_gain_high:+.4f}) "
                f"| {'Yes' if r.accepted else 'No'} |"
                if r.compared_with
                else "Starting point | | |"
            )
            for r in validation.itertuples()
        ],
        "",
        "Logistic regression and gradient boosting also had their settings tuned on this "
        "period, which slightly favors them.",
        "",
        "## Data and split",
        "",
        "One row per order, canceled orders excluded.",
        "",
        "| Split | Orders | Order dates | Late rate | Items per order |",
        "|---|---|---|---|---|",
        *[
            f"| {name.capitalize()} | {len(f):,} | {f['order_date'].min():%Y-%m-%d} to "
            f"{f['order_date'].max():%Y-%m-%d} | {f['is_late'].mean():.2%} "
            f"| {f['item_count'].mean():.2f} |"
            for name, f in splits.items()
        ],
        "",
        "Chosen settings: "
        + "; ".join(
            f"{MODEL_LABELS[m]}: " + ", ".join(f"`{k}={v}`" for k, v in p.items())
            for m, p in params.items()
        )
        + ".",
        "",
        "## Features and leakage control",
        "",
        "Features: " + ", ".join(f"`{f}`" for f in FEATURES) + ".",
        "",
        "- Features are built from an allowlist of columns known when the order is placed. "
        "`tests/test_modeling.py` scrambles every post-order column and checks that no "
        "feature changes.",
        "- Scheduled days are left out because each shipping mode has exactly one value.",
        "- `profit_margin` assumes that the product cost is known when the order is placed.",
        "- `same_day_after_noon` came from the training period: Same Day orders placed "
        "before noon were on time, and those placed from noon were late. Every Same Day order "
        "ships exactly 12 hours after it is placed, so from noon it ships on the next calendar "
        "day, which counts as late.",
        "",
        "## Test results",
        "",
        "Final scores after refitting on train + validation. They describe the models and did "
        "not affect the choice.",
        "",
        f"Precision, recall and F1 use a {CONFIG.threshold} threshold. ROC-AUC is the "
        "main metric because it does not depend on a threshold. Brackets show 95% "
        "bootstrap intervals.",
    ]
    for segment, label in SEGMENT_LABELS.items():
        frame = segments[segment]
        lines += [
            "",
            f"### {label} ({len(frame):,} orders, {frame['is_late'].mean():.2%} late, "
            f"{frame['item_count'].mean():.2f} items per order)",
            "",
            "| Model | ROC-AUC | PR-AUC | PR-AUC, ties averaged | F1 | Precision | Recall "
            "| Brier |",
            "|---|---|---|---|---|---|---|---|",
            *metric_rows(metrics, segment),
        ]
    lines += [
        "",
        "**Compare models on the ties-averaged PR-AUC.** The two shipping-mode models give "
        "only a few distinct scores, and the standard PR-AUC understates such models.",
        "",
        f"For reference, calling every test order late gives an F1 of {always_late_f1:.4f}, "
        "so F1 alone is a poor guide here.",
        "",
        "### Confusion matrices, overall",
        "",
        "| Model | On time, predicted on time | On time, predicted late "
        "| Late, predicted on time | Late, predicted late |",
        "|---|---|---|---|---|",
        *[
            f"| {MODEL_LABELS[m]} | {r.tn:,} | {r.fp:,} | {r.fn:,} | {r.tp:,} |"
            for m, r in overall.iterrows()
        ],
        "",
        "## Calibration",
        "",
        "Calibration error is the average gap between predicted and observed late rates.",
        "",
        "| Model | " + " | ".join(SEGMENT_LABELS.values()) + " |",
        "|---|---|---|---|",
    ]
    errors = metrics.pivot(index="model", columns="segment", values="calibration_error")
    lines += [
        f"| {label} | " + " | ".join(f"{errors.loc[m, s]:.4f}" for s in SEGMENT_LABELS) + " |"
        for m, label in MODEL_LABELS.items()
    ]
    check = pd.DataFrame(
        {
            "mode": test["shipping_mode"],
            "after_noon": test["same_day_after_noon"],
            "predicted": late_probability(models[choice], test),
            "observed": y,
        }
    )
    table = check.groupby(["mode", "after_noon"]).agg(
        orders=("observed", "size"),
        predicted=("predicted", "mean"),
        observed=("observed", "mean"),
    )
    lines += [
        "",
        f"Predicted and observed late rates for the recommended model ({MODEL_LABELS[choice]}):",
        "",
        "| Shipping mode | Test orders | Predicted | Observed |",
        "|---|---|---|---|",
    ]
    for (mode, after_noon), r in table.iterrows():
        suffix = ""
        if mode == "Same Day":
            suffix = ", from noon" if after_noon else ", before noon"
        lines.append(
            f"| {mode}{suffix} | {r.orders:,.0f} | {r.predicted:.1%} | {r.observed:.1%} |"
        )
    within = {
        mode: roc_auc_score(
            y[test["shipping_mode"] == mode],
            late_probability(
                models["hist_gradient_boosting"], test[test["shipping_mode"] == mode]
            ),
        )
        for mode in ("Second Class", "Standard Class")
    }
    lines += [
        "",
        "## Signal left within a shipping mode",
        "",
        "ROC-AUC of gradient boosting on test orders of one mode, where 0.5 is guessing: "
        + ", ".join(f"{mode} {auc:.4f}" for mode, auc in within.items())
        + ".",
        "",
        "## What drives the models",
        "",
        "Full tables are in `outputs/summary/feature_importance.csv`.",
        "",
        "| Gradient boosting feature | ROC-AUC lost when shuffled |",
        "|---|---|",
        *[
            f"| `{r.feature}` | {r.value:.4f} |"
            for r in importance[importance["model"] == "hist_gradient_boosting"]
            .head(6)
            .itertuples()
        ],
        "",
        "| Logistic regression term | Coefficient |",
        "|---|---|",
        *[
            f"| `{r.feature}` | {r.value:+.3f} |"
            for r in importance[importance["model"] == "logistic_regression"]
            .head(6)
            .itertuples()
        ],
        "",
        "Numeric terms are standardized, so their coefficients are per standard deviation.",
        "",
        "## Limits",
        "",
        "- Future cancellations are unknown when an order is scored. The model estimates "
        "late risk for orders that do ship.",
        "- The noon cutoff is a result of counting calendar days, not evidence of a dispatch "
        "cutoff.",
        "- Shipping times are unusually regular: exactly 12 hours for Same Day, 48 hours for "
        "First Class, and 2, 3, 4, 5 or 6 whole days in almost equal shares for Second and "
        "Standard Class. The data may be simulated or simplified, so test the model on real "
        "shipment timestamps before relying on it.",
        "- Telling late orders from on-time ones within Second Class or Standard Class "
        "would need other data, such as carrier, warehouse or stock information.",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    splits = split_orders(build_orders(load_items()))
    choice, params, validation = select_model(splits)

    # The choice is final from here on. Only now is the test period used.
    models = fit_models(params, pd.concat([splits["train"], splits["validation"]]))
    metrics = evaluate(models, splits["test"])
    importance = importance_table(models, splits["test"])

    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    validation.round(6).to_csv(VALIDATION_PATH, index=False)
    metrics.round(6).to_csv(METRICS_PATH, index=False)
    importance.round(6).to_csv(IMPORTANCE_PATH, index=False)
    report = build_report(splits, metrics, importance, params, choice, validation, models)
    REPORT_PATH.write_text(report, encoding="utf-8")

    shown = ["model", "segment", "roc_auc", "pr_auc", "pr_auc_ties_averaged", "f1",
             "precision", "recall", "brier"]
    print(metrics[shown].round(4).to_string(index=False))
    print(f"\nRecommended: {MODEL_LABELS[choice]}")
    for path in (VALIDATION_PATH, METRICS_PATH, IMPORTANCE_PATH, REPORT_PATH):
        print(f"Wrote {path.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
