"""Small defects the 0.15.0 reviews found: each test failed before its fix (#153, #154)."""

import pytest

from app.v1 import wiring
from app.v2 import holidays
from seed import build_db
from seed.check import check_seed
from tests.v2.seeds import seed_file, tariff
from tests.v2.test_routes import CALCULATE, current, get


def test_a_negative_zero_is_given_back_as_zero(client):
    found = get(client, f"{CALCULATE}/demand-surcharge", dnsp="energex", tariff="3900",
                peak_demand="-0.0")  # fmt: skip
    assert str(found["peak_demand"]) == str(found["monthly_charge"]) == "0.0"


def test_a_time_the_clock_skips_is_given_back_as_the_time_it_shows(client):
    """02:30 does not exist in Sydney on 4 October 2026: the clock goes from 02:00 to 03:00."""
    found = current(client, "ausgrid", "EA025", "2026-10-04T02:30:00")
    assert found["datetime"] == "2026-10-04T03:30:00+11:00"


def test_an_error_gives_back_an_unencoded_plus_as_a_plus(client):
    query = "dnsp=energex&tariff=3900&datetime=0001-01-01T00:00:00+14:00"
    response = client.get(f"{CALCULATE}/current-rate?{query}")
    assert response.status_code == 400
    assert "'0001-01-01T00:00:00+14:00'" in response.json()["detail"]


@pytest.mark.parametrize(
    ("wrong", "field"),
    [
        (tariff(rates=[], tariff_type="export"), None),
        (tariff(daily_supply_charge=-5), "daily_supply_charge"),
    ],
)
def test_the_seed_check_refuses(wrong, field):
    [error] = check_seed(seed_file(wrong))
    assert (error.code, error.field) == ("T1", field)


def test_a_failed_build_gives_each_error_on_one_line(tmp_path):
    with pytest.raises(ValueError, match="acme") as failed:
        build_db.build_v2(tmp_path / "v2.db", seed_file(tariff(code="T1\n::error::x", name="")))
    assert not any(line.startswith("::") for line in str(failed.value).splitlines())


def test_the_holiday_cache_has_a_limit():
    assert holidays._holidays_for.cache_info().maxsize


def test_v1s_document_is_built_once():
    assert wiring.document() is wiring.document()
