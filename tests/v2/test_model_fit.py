"""The tariffs the model could not hold before 0.15.0, with their 2026-27 prices (#114, #161).

None is seeded yet: this shows each fits, and is priced as its price list says. Prices exclude GST.
Each amount was worked out by hand from the price list. Sources are under knowledge/documents/.
"""

import pytest

from tests.v2.seeds import at, block, demand, rate, tariff
from tests.v2.test_routes import applied, cost

ACT = {"code": "evoenergy", "name": "Evoenergy", "state": "ACT", "timezone": "Australia/Sydney"}
VIC = {"code": "jemena", "name": "Jemena", "state": "VIC", "timezone": "Australia/Melbourne"}
NSW = {"code": "essential", "name": "Essential Energy", "state": "NSW",
       "timezone": "Australia/Sydney"}  # fmt: skip
TAS = {"code": "tasnetworks", "name": "TasNetworks", "state": "TAS",
       "timezone": "Australia/Hobart"}  # fmt: skip
BUSINESS = {"tariff_class": "business"}


def weekdays(start: str, end: str) -> dict:
    return at(start, end, "weekdays", "included")


# evoenergy/2026-10-21-schedule-of-charges-2026-27: 040 General Network, times in AEST.
EVO_040 = tariff(
    dnsp="evoenergy", code="040", **BUSINESS, time_basis="standard",
    daily_supply_charge=0.73453, daily_metering_charge=0.1836,
    rates=[rate(price=0.16713, block=block(0, 330)), rate(price=0.1937, block=block(330, None))],
)  # fmt: skip

# jemena/2026-10-21-network-tariff-schedule-2026-27: A270, local time, 60 kW minimum.
JEMENA_A270 = tariff(
    dnsp="jemena", code="A270", **BUSINESS, tariff_type="tou_demand",
    daily_supply_charge=round(532.556 / 365, 5),
    rates=[rate(at("07:00", "23:00"), "peak", 0.11015), rate(at(None, None), "off_peak", 0.03748)],
    demand_charges=[demand(at(None, None), 77.889 / 12, "anytime",
                           billed_peak="rolling_12_months", minimum=60)],
)  # fmt: skip


def essential(code: str, supply: float, peak: float, shoulder: float, off_peak: float, **changes):
    """essential-energy/2026-10-21-price-list-explanatory-notes-2026-27, pages 2 and 7: basic
    meters, on Summer Time."""
    return tariff(
        dnsp="essential", code=code, tariff_type="tou", time_basis="summer_time",
        daily_supply_charge=supply, daily_metering_charge=0.17353,
        rates=[
            rate([weekdays("07:00", "09:00"), weekdays("17:00", "20:00")], "peak", peak),
            rate([weekdays("09:00", "17:00"), weekdays("20:00", "22:00")], "shoulder", shoulder),
            rate(at(None, None), "off_peak", off_peak),
        ], **changes,
    )  # fmt: skip


BLNT2AU = essential("BLNT2AU", 2.20487, 0.216514, 0.169328, 0.090349, **BUSINESS)
BLNT3AU = essential("BLNT3AU", 1.29687, 0.20547, 0.159751, 0.064301)


def tas_windows(evening: str) -> tuple[list[dict], list[dict]]:
    """tasnetworks/2026-12-23-network-tariff-application-guide-2024-29, sections 5.1.2.2, 5.1.3.2,
    5.2.2.2 and 5.2.3.2: (peak, off-peak), in AEST."""

    def on(start: str, end: str) -> dict:
        return at(start, end, "weekdays", "calendar")

    peak = [on("07:00", "10:00"), on("16:00", evening)]
    return peak, [on("10:00", "16:00"), on(evening, "07:00"),
                  at(None, None, "weekends", "calendar")]  # fmt: skip


def tas_demand(code: str, supply: float, peak: float, off_peak: float, **changes) -> dict:
    """aer/2026-12-23-consolidated-stakeholder-report-2026-27: demand in c/kW/day, x 30 / 100."""
    at_peak, at_off_peak = tas_windows("21:00")
    method = {"measurement_method": "30min_avg_top4_days"}
    return tariff(
        dnsp="tasnetworks", code=code, tariff_type="demand", time_basis="standard",
        daily_supply_charge=supply, rates=[],
        demand_charges=[
            demand(at_peak, round(peak * 30 / 100, 5), **method),
            demand(at_off_peak, round(off_peak * 30 / 100, 5), "off_peak", **method),
        ], **changes,
    )  # fmt: skip


TAS87 = tas_demand("TAS87", 0.81954, 34.772, 11.579)
TAS88 = tas_demand("TAS88", 1.06569, 80.837, 26.919, **BUSINESS)
TAS98 = tas_demand("TAS98", 1.06569, 80.837, 26.919, **BUSINESS)
# A "super off-peak" from midnight to 4 am, and each day's demand above 8.5 kW.
TAS97 = tariff(
    dnsp="tasnetworks", code="TAS97", tariff_type="tou_demand", time_basis="standard",
    daily_supply_charge=0.80544,
    rates=[
        rate(tas_windows("22:00")[0], "peak", 0.20853),
        rate(at("00:00", "04:00"), "off_peak", 0.00104265),
        rate(at(None, None), "off_peak", 0.0312795),
    ],
    demand_charges=[demand(at(None, None), 0.295562, "anytime", billed_peak="day", above=8.5)],
)  # fmt: skip


@pytest.fixture
def fitted(made_up):
    """Building it runs the seed check on every one."""
    return made_up(EVO_040, JEMENA_A270, BLNT2AU, BLNT3AU, TAS87, TAS88, TAS97, TAS98,
                   dnsps=[ACT, VIC, NSW, TAS])  # fmt: skip


@pytest.mark.parametrize("when", ["2027-01-13T03:00:00", "2027-07-14T18:00:00"])
def test_every_block_of_evoenergy_040_is_given(fitted, when):
    found = applied(fitted, "evoenergy", "040", when)["rates"]
    assert [(r["rate"], r["block"]["from_kwh"], r["block"]["to_kwh"]) for r in found] == [
        (0.16713, 0, 330), (0.1937, 330, None),
    ]  # fmt: skip


def test_jemena_a270_bills_at_least_60_kw(fitted):
    found = cost(fitted, "jemena", "A270", 45)
    assert found["charged_demand"] == 60
    assert found["monthly_cost"] == pytest.approx(389.45, abs=0.01)


@pytest.mark.parametrize(
    ("code", "peak", "off_peak"), [("BLNT2AU", 0.216514, 0.090349), ("BLNT3AU", 0.20547, 0.064301)]
)
def test_a_basic_essential_meter_keeps_summer_time(fitted, code, peak, off_peak):
    """Two Mondays: daylight saving starts on 4 October 2026, and Summer Time on 25 October."""
    for day, expected in [("2026-10-12", off_peak), ("2026-10-26", peak)]:
        [found] = applied(fitted, "essential", code, f"{day}T07:30:00")["rates"]
        assert found["rate"] == expected, day


@pytest.mark.parametrize("code", ["TAS87", "TAS88", "TAS98"])
def test_one_tasnetworks_demand_charge_measures_at_any_time(fitted, code):
    for day in ("2027-01-13", "2027-01-16", "2027-01-26", "2027-07-14"):
        for hour in range(24):
            when = f"{day}T{hour:02}:30:00+10:00"
            charges = applied(fitted, "tasnetworks", code, when)["demand_charges"]
            weekday = day != "2027-01-16"
            peak = weekday and (7 <= hour < 10 or 16 <= hour < 21)
            assert [c["active"] for c in charges] == [peak, not peak], when


@pytest.mark.parametrize(
    ("code", "demand_kw", "monthly_cost", "rates"),
    [("TAS87", 7.25, 75.63, [10.4316, 3.4737]), ("TAS88", 10, 242.51, [24.2511, 8.0757]),
     ("TAS98", 10, 242.51, [24.2511, 8.0757])],
)  # fmt: skip
def test_a_tasnetworks_demand_charge_costs_its_daily_rate_for_30_days(
    fitted, code, demand_kw, monthly_cost, rates
):
    """TAS87: 34.772 c x 30 days x 7.25 kW is $75.63, for the peak charge alone."""
    assert cost(fitted, "tasnetworks", code, demand_kw)["monthly_cost"] == monthly_cost
    charges = applied(fitted, "tasnetworks", code, "2027-01-13T08:00:00")["demand_charges"]
    assert [c["rate"] for c in charges] == rates


@pytest.mark.parametrize(
    ("when", "price"),
    [("2027-07-14T02:00:00", 0.00104265), ("2027-07-14T08:00:00", 0.20853),
     ("2027-07-14T21:30:00", 0.20853), ("2027-07-14T12:00:00", 0.0312795),
     ("2027-07-17T08:00:00", 0.0312795), ("2027-07-17T02:00:00", 0.00104265)],
)  # fmt: skip
def test_tas97_has_three_rates(fitted, when, price):
    assert [r["rate"] for r in applied(fitted, "tasnetworks", "TAS97", when)["rates"]] == [price]


def test_tas97_bills_each_days_demand_above_8_5_kw(fitted):
    found = cost(fitted, "tasnetworks", "TAS97", 10.5)
    assert (found["charged_demand"], found["monthly_cost"]) == (2.0, 17.73)
