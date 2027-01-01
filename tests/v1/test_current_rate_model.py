"""/calculate/current-rate on the demand model: charges in effect, tariff clock, holidays."""

from datetime import UTC, datetime, timedelta

import pytest

from app.v1.models.tariff import TariffExport
from app.v1.services.rate_calculator import demand_charges_at, export_spans
from app.v1.services.window_match import clock_for, window_applies
from tests.v1.test_demand_windows import MEL, charge, shoulder_rows, tariff_of


def current(client, dnsp: str, code: str, at: str) -> dict:
    response = client.get(
        "/api/v1/calculate/current-rate",
        params={"dnsp": dnsp, "tariff": code, "datetime": at},
    )
    assert response.status_code == 200
    return response.json()


# NASN12, Melbourne: 2026-11-11 is a Wednesday
@pytest.mark.parametrize(
    ("when", "rate", "active"),
    [
        ("2026-11-11T10:00:00+11:00", 2.862, False),
        ("2026-11-11T17:00:00+11:00", 2.862, True),
        ("2026-12-09T17:00:00+11:00", 11.473, True),
    ],
)
def test_nasn12_charge_in_effect(seed_client, when, rate, active):
    body = current(seed_client, "ausnet", "NASN12", when)
    assert body["demand_charges"] == [
        {"period": "peak", "rate": rate, "unit": "kW", "peak_period": "month", "active": active}
    ]
    assert body["in_demand_window"] is active


def test_nasn12_season_boundary(seed_client):
    last_peak = current(seed_client, "ausnet", "NASN12", "2027-03-31T17:00:00+11:00")
    first_off = current(seed_client, "ausnet", "NASN12", "2027-04-01T17:00:00+11:00")
    assert [c["rate"] for c in last_peak["demand_charges"]] == [11.473]
    assert [c["rate"] for c in first_off["demand_charges"]] == [2.862]


def test_a180_07_30_daylight_saving_is_off_peak(seed_client):
    # A180 runs 23:00-07:00 on standard time: 07:30 AEDT is 06:30 standard.
    body = current(seed_client, "jemena", "A180", "2026-11-11T07:30:00+11:00")
    assert (body["period"], body["rate"]) == ("off_peak", 0.04252)
    assert body["demand_charges"] == []


def test_a180_23_30_daylight_saving_is_none(seed_client):
    # 23:30 AEDT is 22:30 standard, before the window opens.
    body = current(seed_client, "jemena", "A180", "2026-11-11T23:30:00+11:00")
    assert (body["period"], body["rate"]) == ("none", None)


def test_a180_winter_unchanged(seed_client):
    morning = current(seed_client, "jemena", "A180", "2026-07-15T07:30:00+10:00")
    night = current(seed_client, "jemena", "A180", "2026-07-15T23:30:00+10:00")
    assert (morning["period"], morning["rate"]) == ("none", None)
    assert (night["period"], night["rate"]) == ("off_peak", 0.04252)


def test_a180_no_offset_is_local_clock(seed_client):
    # No offset reads as Melbourne's clock, 07:30 AEDT, before converting to standard.
    body = current(seed_client, "jemena", "A180", "2026-11-11T07:30:00")
    assert body["period"] == "off_peak"


# Evoenergy states every window in AEST (#68). 2026-11-11 is a Wednesday in daylight
# saving, when Canberra's clock (+11:00) runs one hour ahead of AEST: each bound moves
# one hour later on the clock.
@pytest.mark.parametrize(
    ("code", "clock", "period"),
    [
        ("017", "07:59", "off_peak"),  # 06:59 AEST
        ("017", "08:00", "peak"),  # 07:00 AEST
        ("017", "21:59", "peak"),  # 20:59 AEST
        ("017", "22:00", "off_peak"),  # 21:00 AEST
        ("023", "11:59", "off_peak"),  # 10:59 AEST
        ("023", "12:00", "solar_soak"),  # 11:00 AEST
        ("023", "15:59", "solar_soak"),  # 14:59 AEST
        ("023", "16:00", "off_peak"),  # 15:00 AEST
        ("060", "00:59", "anytime"),  # 23:59 AEST the day before: no bound to move
        ("060", "01:00", "anytime"),
        ("090", "07:59", "off_peak"),
        ("090", "08:00", "peak"),
        ("090", "17:59", "peak"),
        ("090", "18:00", "shoulder"),
        ("090", "22:59", "shoulder"),
        ("090", "23:00", "off_peak"),
        ("101", "07:59", "off_peak"),
        ("101", "08:00", "peak"),
        ("101", "17:59", "peak"),
        ("101", "18:00", "shoulder"),
    ],
)
def test_evoenergy_energy_on_standard_time(seed_client, code, clock, period):
    body = current(seed_client, "evoenergy", code, f"2026-11-11T{clock}:00+11:00")
    assert body["period"] == period


@pytest.mark.parametrize(
    ("code", "clock", "active"),
    [
        ("101", "07:59", {13.2651: False}),
        ("101", "08:00", {13.2651: True}),
        ("101", "17:59", {13.2651: True}),
        ("101", "18:00", {13.2651: False}),
        # 023 in November: low-season peak 17:00-21:00 and off-peak 21:00-09:00 AEST
        ("023", "17:59", {3.9249: False, 0.6228: False}),
        ("023", "18:00", {3.9249: True, 0.6228: False}),
        ("023", "21:59", {3.9249: True, 0.6228: False}),
        ("023", "22:00", {3.9249: False, 0.6228: True}),
        ("023", "09:59", {3.9249: False, 0.6228: True}),
        ("023", "10:00", {3.9249: False, 0.6228: False}),
    ],
)
def test_evoenergy_demand_on_standard_time(seed_client, code, clock, active):
    body = current(seed_client, "evoenergy", code, f"2026-11-11T{clock}:00+11:00")
    assert {c["rate"]: c["active"] for c in body["demand_charges"]} == active
    assert body["in_demand_window"] is any(active.values())


def test_evoenergy_winter_unchanged(seed_client):
    # Out of daylight saving the clock is AEST: 07:00 opens the 101 peak.
    before = current(seed_client, "evoenergy", "101", "2026-07-15T06:59:00+10:00")
    after = current(seed_client, "evoenergy", "101", "2026-07-15T07:00:00+10:00")
    assert (before["period"], before["in_demand_window"]) == ("off_peak", False)
    assert (after["period"], after["in_demand_window"]) == ("peak", True)


def test_christmas_ausgrid_ea302(seed_client):
    body = current(seed_client, "ausgrid", "EA302", "2026-12-25T17:00:00+11:00")
    assert body["period"] == "off_peak"
    assert body["in_demand_window"] is False
    # In season on the holiday, so listed, but its window does not apply.
    assert [c["active"] for c in body["demand_charges"]] == [False]


def test_christmas_powerwater_t5(seed_client):
    body = current(seed_client, "powerwater", "T5", "2026-12-25T17:00:00+09:30")
    assert body["in_demand_window"] is True


def test_melbourne_cup_citipower_not_ausgrid(seed_client):
    at = "2026-11-03T17:00:00+11:00"
    assert current(seed_client, "citipower", "CGTOU", at)["period"] == "off_peak"
    assert current(seed_client, "ausgrid", "EA302", at)["period"] == "peak"


def test_out_of_season_charge_not_listed(seed_client):
    body = current(seed_client, "ausgrid", "EA251", "2027-05-12T17:00:00+10:00")
    assert body["demand_charges"] == []
    assert body["in_demand_window"] is False


def test_sapn_bsr_summer_current_rate_unchanged(seed_client):
    # BSR is standard time (#68); its single anytime rate holds across the daylight saving day.
    # The 11 kWh/day export allowance boundary (00:00 ACST = 01:00 ACDT) is not exposed by the API.
    instants = ("2026-11-11T00:30+10:30", "2026-11-11T01:30+10:30", "2026-07-15T12:00+09:30")
    for instant in instants:
        body = current(seed_client, "sapn", "BSR", instant)
        assert (body["period"], body["rate"]) == ("anytime", 0.1914)


@pytest.mark.parametrize(("hour", "active"), [(18, False), (21, True)])
def test_current_rate_lists_a_group_once(hour, active):
    tariff = tariff_of(*shoulder_rows())
    got = demand_charges_at(tariff, datetime(2026, 10, 20, hour, tzinfo=MEL))
    assert [(c.start, on) for c, on in got] == [("07:00", active)]


def test_billed_only_month_is_listed_never_active():
    tariff = tariff_of(
        charge(
            "17:00", "21:00", 10.0,
            months="[11, 12, 1, 2, 3]",
            billed_months="[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]",
        )
    )
    day = datetime(2027, 6, 15, tzinfo=MEL)
    for hour in range(24):
        got = demand_charges_at(tariff, day + timedelta(hours=hour))
        assert [(c.rate, on) for c, on in got] == [(10.0, False)], hour


def export_in_effect(**values) -> dict:
    fields = (
        "credit_rate",
        "charge_rate",
        "free_threshold_kwh",
        "free_threshold_period",
        "free_threshold_rollover",
    )
    return {field: values.get(field) for field in fields}


CRCER_CHARGE = export_in_effect(
    charge_rate=0.01,
    free_threshold_kwh=1.0,
    free_threshold_period="day",
    free_threshold_rollover="billing_period",
)


@pytest.mark.parametrize(
    ("when", "export"),
    [
        ("2027-01-15T12:30:00+11:00", CRCER_CHARGE),
        ("2027-01-15T18:00:00+11:00", export_in_effect(credit_rate=0.07)),
        # No export charge in July, and outside the credit window.
        ("2027-07-15T12:30:00+10:00", export_in_effect()),
        # Windows are half-open: the charge starts at 11:00 and ends at 16:00.
        ("2027-01-15T10:59:30+11:00", export_in_effect()),
        ("2027-01-15T11:00:00+11:00", CRCER_CHARGE),
        ("2027-01-15T16:00:00+11:00", export_in_effect(credit_rate=0.07)),
    ],
)
def test_current_rate_export_crcer(seed_client, when, export):
    assert current(seed_client, "citipower", "CRCER", when)["export"] == export


def test_current_rate_export_null_without_export_pricing(seed_client):
    body = current(seed_client, "energex", "3900", "2027-01-15T12:30:00+10:00")
    assert body["export"] is None


def test_current_rate_export_outside_the_date_range_is_400(seed_client):
    response = seed_client.get(
        "/api/v1/calculate/current-rate",
        params={"dnsp": "citipower", "tariff": "CRCER", "datetime": "9999-12-31T12:00:00+11:00"},
    )
    assert response.status_code == 400


# Each week holds a Melbourne public holiday: Christmas, and Easter Monday in the week
# daylight saving ends.
@pytest.mark.parametrize(
    "monday",
    [datetime(2026, 12, 21, tzinfo=MEL), datetime(2027, 3, 29, tzinfo=MEL)],
)
@pytest.mark.parametrize(("days", "holidays"), [("weekdays", "excluded"), ("all", None)])
def test_export_spans_match_window_applies(days, holidays, monday):
    tariff = tariff_of()
    row = TariffExport(
        credit_rate=0.07,
        credit_window_start="21:00",
        credit_window_end="07:00",
        charge_rate=0.01,
        charge_window_start="10:00",
        charge_window_end="16:00",
        days=days,
        public_holidays=holidays,
    )
    tariff.exports = [row]
    clock = clock_for(tariff)
    # UTC hours, so a daylight saving change neither skips nor repeats one.
    lo = monday.astimezone(UTC)
    hi = (monday + timedelta(days=7)).astimezone(UTC)
    spans = export_spans(tariff, lo, hi)
    assert [s for s, *_ in spans] == sorted((s for s, *_ in spans), key=datetime.timestamp)
    instant = lo
    while instant < hi:
        for kind, rate, start, end in (
            ("credit", 0.07, "21:00", "07:00"),
            ("charge", 0.01, "10:00", "16:00"),
        ):
            expected = window_applies(start, end, days, holidays, None, clock, instant)
            got = [r for s, e, k, r in spans if k == kind and s <= instant < e]
            assert got == ([rate] if expected else []), (kind, instant)
        instant += timedelta(hours=1)


def test_export_spans_skips_a_missing_rate():
    tariff = tariff_of()
    tariff.exports = [
        TariffExport(charge_window_start="10:00", charge_window_end="16:00", days="all")
    ]
    day = datetime(2027, 1, 15, tzinfo=MEL)
    assert export_spans(tariff, day, day + timedelta(days=1)) == []


def test_export_spans_runs_a_rate_without_a_window_all_day():
    tariff = tariff_of()
    tariff.exports = [
        TariffExport(
            charge_rate=0.01,
            charge_season_months="[1]",
            days="weekdays",
            public_holidays="excluded",
        )
    ]

    def spans(day: datetime) -> list:
        return export_spans(tariff, day, day + timedelta(days=1))

    friday = datetime(2027, 1, 15, tzinfo=MEL)
    assert spans(friday) == [(friday, friday + timedelta(days=1), "charge", 0.01)]
    assert spans(datetime(2027, 1, 16, tzinfo=MEL)) == []  # Saturday
    assert spans(datetime(2027, 1, 26, tzinfo=MEL)) == []  # Australia Day
    assert spans(datetime(2027, 2, 15, tzinfo=MEL)) == []  # outside the season months


@pytest.mark.parametrize("clock", ["12:30", "03:00"])
def test_current_rate_export_sapn_rsr_charges_at_any_time(seed_client, clock):
    body = current(seed_client, "sapn", "RSR", f"2027-01-15T{clock}:00+10:30")
    assert body["export"] == export_in_effect(
        charge_rate=0.0075,
        free_threshold_kwh=11.0,
        free_threshold_period="day",
        free_threshold_rollover="billing_period",
    )


EA029_CHARGE = export_in_effect(
    charge_rate=0.01232,
    free_threshold_kwh=6.85,
    free_threshold_period="day",
    free_threshold_rollover="billing_period",
)


# 2027-01-15 and 2027-04-15 are weekdays.
@pytest.mark.parametrize(
    ("when", "export"),
    [
        ("2027-01-15T12:30:00+11:00", EA029_CHARGE),
        ("2027-01-15T18:00:00+11:00", export_in_effect(credit_rate=0.03855)),
        ("2027-01-15T15:30:00+11:00", export_in_effect()),
        # #104: ES7 section 3.6, the charge and the reward apply every day, all year.
        ("2027-04-15T12:30:00+10:00", EA029_CHARGE),
        ("2027-04-15T18:00:00+10:00", export_in_effect(credit_rate=0.03855)),
        ("2027-10-15T18:00:00+11:00", export_in_effect(credit_rate=0.03855)),
    ],
)
def test_current_rate_export_ausgrid_ea029(seed_client, when, export):
    assert current(seed_client, "ausgrid", "EA029", when)["export"] == export


ENERGEX_96200_CREDIT = export_in_effect(credit_rate=0.12195)
ENERGEX_96200_CHARGE = export_in_effect(charge_rate=0.0221)


# #103: the 2026-27 trial EOI and AER notification windows. Summer is November to March.
@pytest.mark.parametrize(
    ("when", "period", "export"),
    [
        ("2027-01-15T18:00:00+10:00", "peak", ENERGEX_96200_CREDIT),
        ("2027-03-31T18:00:00+10:00", "peak", ENERGEX_96200_CREDIT),
        ("2027-04-01T18:00:00+10:00", "shoulder", export_in_effect()),
        ("2026-10-31T18:00:00+10:00", "shoulder", export_in_effect()),
        ("2026-10-31T12:00:00+10:00", "off_peak", ENERGEX_96200_CHARGE),
        ("2026-11-01T18:00:00+10:00", "peak", ENERGEX_96200_CREDIT),
        ("2026-11-01T12:00:00+10:00", "off_peak", export_in_effect()),
        ("2027-01-15T10:00:00+10:00", "off_peak", export_in_effect()),
        ("2027-01-15T12:00:00+10:00", "off_peak", export_in_effect()),
        ("2027-01-15T16:00:00+10:00", "shoulder", export_in_effect()),
        ("2027-01-15T21:00:00+10:00", "shoulder", export_in_effect()),
        ("2027-01-15T08:30:00+10:00", "shoulder", export_in_effect()),
        ("2027-06-15T12:00:00+10:00", "off_peak", ENERGEX_96200_CHARGE),
        ("2027-06-15T10:30:00+10:00", "off_peak", export_in_effect()),
        ("2027-06-15T13:00:00+10:00", "off_peak", export_in_effect()),
        ("2027-06-15T18:00:00+10:00", "shoulder", export_in_effect()),
        ("2027-06-15T03:00:00+10:00", "shoulder", export_in_effect()),
    ],
)
def test_current_rate_energex_96200(seed_client, when, period, export):
    body = current(seed_client, "energex", "96200", when)
    assert body["period"] == period
    assert body["export"] == export
