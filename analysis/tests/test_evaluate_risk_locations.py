import numpy as np
import pandas as pd
import pytest

import evaluate_risk_locations
from evaluate_risk_locations import day_factors, evaluate_days, evaluate_places, poisson_deviance


def test_place_shares_on_a_hand_computed_example(monkeypatch):
    monkeypatch.setattr(evaluate_risk_locations, "TOP_CELLS", (1,))
    cells = pd.Series(["a", "a", "a", "b", "a", "b", "b", "c"])
    years = pd.Series([2010, 2011, 2012, 2013, 2020, 2020, 2021, 2021])

    row = evaluate_places(cells, years, last_train_year=2019, cell_size=150).iloc[0]

    assert row["predicted_share"] == pytest.approx(1 / 4)  # cell a, the worst one in the past
    assert row["random_share"] == pytest.approx(3 / 8)  # mean of a (1) and b (2) over 4 accidents
    assert row["best_possible_share"] == pytest.approx(2 / 4)  # cell b


def test_day_factors_on_a_hand_computed_example():
    # Two training weeks in one month: 6 accidents on workdays, 3 at weekends, except 9 on the rainy Tuesday
    days = pd.date_range("2018-01-01", periods=21)  # starts on Monday
    daily = pd.Series(np.where(days.day_of_week < 5, 6, 3), index=days)
    daily.iloc[8] = 9
    daily.iloc[14:] = 100  # test week, must not influence the factors
    rain = pd.Series(0.0, index=days)
    rain.iloc[[8, 15]] = 10.0
    rain.iloc[16] = np.nan
    factors = day_factors(daily, np.arange(21) < 14, rain)

    mean = (9 * 6 + 9 + 4 * 3) / 14
    assert factors["weekday"].iloc[14] == pytest.approx(6 / mean)  # Monday
    assert factors["weekday"].iloc[15] == pytest.approx(7.5 / mean)  # Tuesday, mean of 6 and 9
    assert factors["weekday"].iloc[20] == pytest.approx(3 / mean)  # Sunday
    assert factors["weekday x month"].iloc[14] == pytest.approx(6 / mean)  # a single month changes nothing
    # 9 accidents on rainy days where the weekday alone expects 7.5; 66 against 67.5 on the dry ones
    assert factors["weekday x month x rain"].iloc[15] == pytest.approx(7.5 / mean * 9 / 7.5)
    assert factors["weekday x month x rain"].iloc[14] == pytest.approx(6 / mean * 66 / 67.5)
    assert factors["weekday x month x rain"].iloc[16] == pytest.approx(6 / mean)  # unknown rain


def test_poisson_deviance_on_a_hand_computed_example():
    observed, predicted = pd.Series([0, 4]), pd.Series([2.0, 2.0])
    assert poisson_deviance(observed, predicted) == pytest.approx((2 * 2 + 2 * (4 * np.log(2) - 2)) / 2)
    assert poisson_deviance(observed + 1, observed + 1) == pytest.approx(0)


def test_day_evaluation_ignores_the_level_and_splits_days_into_thirds():
    daily = pd.Series([2, 2, 4, 4, 6, 6])
    factors = pd.DataFrame({"same every day": 1.0, "exact": daily / 40})  # right shape, wrong level
    result = evaluate_days(daily, factors).set_index("prediction")
    assert result.loc["same every day", "mean_error"] == pytest.approx(4 / 3)
    assert result.loc["exact", "mean_error"] == pytest.approx(0)
    assert result.loc["exact", "skill"] == pytest.approx(1)
    assert result.loc["exact", ["calm", "average", "busy"]].tolist() == [2, 4, 6]
