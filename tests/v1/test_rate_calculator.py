"""Unit tests for app/services/rate_calculator.py's period-matching helpers.
No DB fixture needed -- these take primitive args directly."""

from datetime import time

import pytest

from app.v1.models.tariff import TariffDemandCharge
from app.v1.services.rate_calculator import calculate_demand_surcharge, is_season_match
from app.v1.services.window_match import is_in_time_window
from tests.v1.test_demand_windows import shoulder_rows, tariff_of


def test_is_in_time_window_normal_span():
    assert is_in_time_window(time(17, 0), time(16, 0), time(21, 0)) is True
    assert is_in_time_window(time(15, 0), time(16, 0), time(21, 0)) is False
    assert is_in_time_window(time(21, 0), time(16, 0), time(21, 0)) is False  # end exclusive


def test_is_in_time_window_overnight_span():
    assert is_in_time_window(time(23, 0), time(21, 0), time(6, 0)) is True
    assert is_in_time_window(time(3, 0), time(21, 0), time(6, 0)) is True
    assert is_in_time_window(time(12, 0), time(21, 0), time(6, 0)) is False


def test_is_in_time_window_catchall_start_equals_end():
    assert is_in_time_window(time(3, 0), time(0, 0), time(0, 0)) is True


def test_is_season_match_none_means_all_months():
    assert is_season_match(None, 6) is True


def test_is_season_match_within_and_outside_season():
    import json

    months = json.dumps([12, 1, 2, 3])
    assert is_season_match(months, 1) is True
    assert is_season_match(months, 6) is False


def _demand(days: str) -> TariffDemandCharge:
    return TariffDemandCharge(
        period="peak",
        unit="kW",
        peak_period="month",
        rate=7.0,
        start="17:00",
        end="20:00",
        measurement_method="30min_avg",
        days=days,
    )


def test_demand_surcharge_weekday_window_counts_weekdays_only():
    """A weekday-only window runs 5/7 of a 30-day month (#33)."""
    surcharge, monthly, hours = calculate_demand_surcharge([_demand("weekdays")], 4.0)
    assert hours == pytest.approx(3 * 30 * 5 / 7)
    assert monthly == pytest.approx(28.0)
    assert surcharge == pytest.approx(7.0 / (3 * 30 * 5 / 7))


def test_demand_surcharge_weekend_window_counts_weekends_only():
    _, _, hours = calculate_demand_surcharge([_demand("weekends")], 4.0)
    assert hours == pytest.approx(3 * 30 * 2 / 7)


def test_demand_surcharge_is_monthly_charge_per_kwh_at_peak():
    """surcharge = monthly charge / (peak kW x window hours), the documented contract."""
    surcharge, monthly, hours = calculate_demand_surcharge([_demand("all")], 4.0)
    assert hours == 90.0
    assert surcharge == pytest.approx(monthly / (4.0 * hours))


def test_demand_surcharge_zero_peak_is_zero():
    surcharge, monthly, _ = calculate_demand_surcharge([_demand("all")], 0.0)
    assert (surcharge, monthly) == (0.0, 0.0)


def test_surcharge_window_hours_sum_across_group():
    surcharge, monthly, hours = calculate_demand_surcharge(shoulder_rows(), 5.0)
    assert hours == pytest.approx(12 * 30 * 5 / 7)
    assert monthly == pytest.approx(20.0)
    assert surcharge == pytest.approx(4.0 / (12 * 30 * 5 / 7))


def test_demand_surcharge_endpoint_reads_the_whole_group(client, monkeypatch):
    tariff = tariff_of(*shoulder_rows())
    monkeypatch.setattr("app.v1.routers.calculate.get_tariff_detail", lambda *a, **k: tariff)
    response = client.get(
        "/api/v1/calculate/demand-surcharge",
        params={"dnsp": "d", "tariff": "T", "peak_demand_kw": 5.0},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["demand_window_hours_per_month"] == pytest.approx(12 * 30 * 5 / 7)
    assert body["monthly_demand_charge"] == 20.0
