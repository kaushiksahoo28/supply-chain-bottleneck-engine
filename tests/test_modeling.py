"""Milestone 3 gate: leakage, split and output checks for the risk model and simulation.

Run src/04_risk_model.py and src/05_impact_simulation.py first. Tests are skipped when
the cleaned CSV is absent, because data/ is git-ignored.
"""

import importlib.util
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
CLEAN_PATH = ROOT / "data" / "processed" / "orders_clean.csv"
METRICS_PATH = ROOT / "outputs" / "summary" / "model_metrics.csv"
SIMULATION_PATH = ROOT / "outputs" / "summary" / "simulation_scenarios.csv"

if not CLEAN_PATH.exists():
    pytest.skip("orders_clean.csv not available", allow_module_level=True)


def load_script(name):
    # Module names start with a digit, so a normal import is not possible.
    spec = importlib.util.spec_from_file_location(name, ROOT / "src" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


risk_model = load_script("04_risk_model")
simulation = load_script("05_impact_simulation")

# Listed here, not imported, so a change in the script cannot weaken the check.
POST_ORDER_COLUMNS = [
    "days_shipping_actual",
    "delay_days",
    "delivery_status",
    "order_status",
    "shipping_date",
    "late_delivery_risk",
    "is_canceled",
]
# Name fragments that would reveal a renamed or derived post-order column.
POST_ORDER_FRAGMENTS = [
    "actual", "delay", "status", "shipping_date", "late", "cancel", "real", "delivered",
]


@pytest.fixture(scope="module")
def items():
    return risk_model.load_items()


@pytest.fixture(scope="module")
def orders(items):
    return risk_model.build_orders(items)


@pytest.fixture(scope="module")
def splits(orders):
    return risk_model.split_orders(orders)


# --- Leakage ---


def test_no_post_order_columns_in_feature_matrix(orders):
    features = list(orders[risk_model.FEATURES].columns)
    assert not set(features) & set(POST_ORDER_COLUMNS)
    leaks = [f for f in features if any(part in f for part in POST_ORDER_FRAGMENTS)]
    assert leaks == []


def test_features_do_not_depend_on_post_order_values(items, orders):
    """Scramble every post-order column. Features must not change at all."""
    scrambled = items.copy()
    for offset, column in enumerate(POST_ORDER_COLUMNS[:-1], start=1):
        values = scrambled[column].iloc[::-1].reset_index(drop=True)
        scrambled[column] = pd.concat(
            [values.iloc[offset:], values.iloc[:offset]], ignore_index=True
        )
    assert not scrambled["delay_days"].equals(items["delay_days"])
    rebuilt = risk_model.build_orders(scrambled)
    pd.testing.assert_frame_equal(
        rebuilt[risk_model.FEATURES], orders[risk_model.FEATURES]
    )


def test_customer_and_order_ids_are_not_features():
    assert [f for f in risk_model.FEATURES if f.endswith("_id")] == []


# --- Population and split ---


def test_one_row_per_shipped_order(items, orders):
    raw = pd.read_csv(CLEAN_PATH, usecols=["order_id", "is_canceled"])
    canceled = set(raw.loc[raw["is_canceled"] == 1, "order_id"])
    assert orders["order_id"].is_unique
    assert len(orders) == 62_897
    assert not canceled & set(orders["order_id"])


def test_canceled_orders_are_in_no_split(splits):
    raw = pd.read_csv(CLEAN_PATH, usecols=["order_id", "is_canceled"])
    canceled = set(raw.loc[raw["is_canceled"] == 1, "order_id"])
    for name, frame in splits.items():
        assert not canceled & set(frame["order_id"]), name


def test_no_order_is_shared_between_splits(orders, splits):
    train, validation, test = (
        set(splits[n]["order_id"]) for n in ("train", "validation", "test")
    )
    assert not train & validation
    assert not train & test
    assert not validation & test
    assert len(train) + len(validation) + len(test) == len(orders)


def test_split_is_chronological(splits):
    assert splits["train"]["order_date"].max() < splits["validation"]["order_date"].min()
    assert splits["validation"]["order_date"].max() < splits["test"]["order_date"].min()


def test_regime_shift_falls_inside_the_test_period(splits):
    segments = risk_model.test_segments(splits["test"])
    before = segments["pre_oct_2017"]
    after = segments["oct_2017_onward"]
    assert len(before) + len(after) == len(segments["overall"])
    assert before["order_date"].max() < pd.Timestamp("2017-10-01")
    assert after["order_date"].min() >= pd.Timestamp("2017-10-01")
    assert before["item_count"].mean() > 2.5
    assert after["item_count"].mean() < 1.1


# --- Model choice ---


@pytest.fixture(scope="module")
def selection(splits):
    return risk_model.select_model(splits)


def test_test_labels_cannot_change_the_chosen_model(orders, splits, selection):
    """Flip every test label. The choice, settings and validation scores must not move."""
    flipped = orders.copy()
    in_test = flipped["order_id"].isin(splits["test"]["order_id"])
    flipped.loc[in_test, "is_late"] = 1 - flipped.loc[in_test, "is_late"]
    changed = risk_model.split_orders(flipped)
    assert (changed["test"]["is_late"] != splits["test"]["is_late"]).all()

    choice, params, validation = risk_model.select_model(changed)
    assert choice == selection[0]
    assert params == selection[1]
    pd.testing.assert_frame_equal(validation, selection[2])


def test_model_choice_works_without_a_test_set(splits, selection):
    history = {name: splits[name] for name in ("train", "validation")}
    assert risk_model.select_model(history)[0] == selection[0]


def test_saved_validation_results_match_a_fresh_run(selection):
    choice, _, validation = selection
    saved = pd.read_csv(risk_model.VALIDATION_PATH).set_index("model")
    assert list(saved.index[saved["chosen"]]) == [choice]
    fresh = validation.set_index("model")
    for column in ("roc_auc", "auc_gain", "auc_gain_low", "auc_gain_high"):
        assert saved[column].to_numpy() == pytest.approx(
            fresh[column].astype(float).to_numpy(), abs=1e-6, nan_ok=True
        )


@pytest.mark.parametrize(
    "gain, spread, accepted", [(0.02, 0.0, True), (0.005, 0.0, False), (0.02, 0.05, False)]
)
def test_rule_needs_a_big_enough_and_certain_gain(gain, spread, accepted):
    names = list(risk_model.MODEL_LABELS)
    auc = dict.fromkeys(names, 0.7) | {names[1]: 0.7 + gain}
    samples = pd.DataFrame({name: [0.7, 0.7] for name in names})
    samples[names[1]] = [0.7 + gain - spread, 0.7 + gain + spread]
    _, steps = risk_model.compare_models(auc, samples)
    assert steps[0]["accepted"] is accepted


# --- Model metrics file ---


@pytest.fixture(scope="module")
def metrics():
    assert METRICS_PATH.exists(), "run src/04_risk_model.py first"
    return pd.read_csv(METRICS_PATH)


def test_every_model_is_scored_on_every_segment(metrics):
    assert not metrics.duplicated(["model", "segment"]).any()
    assert set(metrics["segment"]) == {"overall", "pre_oct_2017", "oct_2017_onward"}
    assert {"shipping_mode_only", "logistic_regression", "hist_gradient_boosting"} <= set(
        metrics["model"]
    )
    assert len(metrics) == metrics["model"].nunique() * 3


def test_metrics_are_within_bounds(metrics):
    rates = [
        "late_rate", "roc_auc", "roc_auc_low", "roc_auc_high", "pr_auc",
        "pr_auc_ties_averaged", "f1",
        "precision", "recall", "brier", "calibration_error",
    ]
    assert metrics[rates].notna().all().all()
    assert ((metrics[rates] >= 0) & (metrics[rates] <= 1)).all().all()
    assert (metrics["roc_auc_low"] <= metrics["roc_auc"]).all()
    assert (metrics["roc_auc"] <= metrics["roc_auc_high"]).all()


def test_confusion_matrix_is_consistent(metrics, splits):
    cells = metrics[["tn", "fp", "fn", "tp"]]
    assert (cells >= 0).all().all()
    assert (cells.sum(axis=1) == metrics["n_orders"]).all()
    assert metrics["recall"].to_numpy() == pytest.approx(
        (metrics["tp"] / (metrics["tp"] + metrics["fn"])).to_numpy(), abs=1e-4
    )
    overall = metrics[metrics["segment"] == "overall"]
    assert (overall["n_orders"] == len(splits["test"])).all()


def test_baseline_probabilities_are_valid_training_late_rates(splits):
    model = risk_model.RateTable(["shipping_mode"])
    model.fit(splits["train"], splits["train"]["is_late"])
    probabilities = model.predict_proba(splits["test"])[:, 1]
    assert ((probabilities >= 0) & (probabilities <= 1)).all()
    first_class = splits["test"]["shipping_mode"] == "First Class"
    assert (probabilities[first_class.to_numpy()] == 1).all()


# --- Simulation ---


@pytest.fixture(scope="module")
def scenarios():
    assert SIMULATION_PATH.exists(), "run src/05_impact_simulation.py first"
    return pd.read_csv(SIMULATION_PATH).set_index("scenario")


def test_simulation_values_are_within_bounds(scenarios):
    assert list(scenarios.index) == ["A", "B", "C", "D"]
    for column in ("baseline_late_rate_pct", "projected_late_rate_pct"):
        assert scenarios[column].between(0, 100).all()
    assert (scenarios["baseline_late_rate_pct"] == 57.31).all()
    assert (scenarios["projected_late_rate_pct"] < 57.31).all()
    assert (scenarios["late_orders_removed"] > 0).all()
    assert (
        scenarios["exposed_sales_reduction"] <= scenarios["baseline_exposed_sales"]
    ).all()
    reduction = scenarios["late_rate_reduction_pp"]
    assert (scenarios["late_rate_reduction_pp_low"] <= reduction).all()
    assert (reduction <= scenarios["late_rate_reduction_pp_high"]).all()


def test_scenario_c_combines_a_and_b(scenarios):
    for column in (
        "late_orders_removed", "exposed_sales_reduction", "exposed_profit_reduction",
    ):
        combined = scenarios.loc["A", column] + scenarios.loc["B", column]
        assert scenarios.loc["C", column] == pytest.approx(combined, abs=0.02)


@pytest.mark.parametrize(
    "scenario, promises",
    [
        ("A", {"First Class": 2}),
        ("B", {"Second Class": 4}),
        ("C", {"First Class": 2, "Second Class": 4}),
        ("D", {"Standard Class": 5}),
    ],
)
def test_projection_matches_independent_recount(scenarios, scenario, promises):
    df = pd.read_csv(CLEAN_PATH)
    df = df[df["is_canceled"] == 0]
    promise = df["shipping_mode"].map(promises).fillna(df["days_shipping_scheduled"])
    late = df[df["days_shipping_actual"] > promise]
    row = scenarios.loc[scenario]
    assert row["projected_late_orders"] == late["order_id"].nunique()
    assert row["projected_exposed_sales"] == pytest.approx(
        late["order_item_total"].sum(), abs=0.01
    )
    assert row["projected_exposed_profit"] == pytest.approx(
        late["order_item_profit"].sum(), abs=0.01
    )


def test_simulation_states_that_it_is_not_a_cost_saving(scenarios):
    assert scenarios["note"].str.contains("not net cost savings").all()


@pytest.fixture(scope="module")
def shipping_hours(items):
    """Hours from order to shipping, one row per shipped order."""
    orders = items.drop_duplicates("order_id")
    hours = (orders["shipping_date"] - orders["order_date"]).dt.total_seconds() / 3600
    return hours.groupby(orders["shipping_mode"])


def test_fixed_shipping_times_explain_noon_cutoff(shipping_hours):
    # The documents say the cutoff is a date-counting effect. This is the evidence.
    assert set(shipping_hours.get_group("Same Day")) == {12}
    assert set(shipping_hours.get_group("First Class")) == {48}


def test_second_and_standard_class_times_are_evenly_spread(shipping_hours):
    for mode in ("Second Class", "Standard Class"):
        shares = shipping_hours.get_group(mode).value_counts(normalize=True)
        assert set(shares.index) == {48, 72, 96, 120, 144}
        assert shares.between(0.19, 0.21).all()
