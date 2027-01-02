"""The /api/v2 endpoints (#154)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from app.main import app
from app.v2 import clock
from tests.v2.seeds import at, demand, rate, tariff

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = yaml.safe_load((ROOT / "docs" / "spec" / "openapi.yaml").read_text(encoding="utf-8"))
CALCULATE = "/api/v2/calculate"


def example(path: str, status: str = "200"):
    response = CONTRACT["paths"][path]["get"]["responses"][status]
    return response["content"]["application/json"]["example"]


def get(client, path: str, **params):
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def applied(client, dnsp: str, code: str, when: str) -> dict:
    return get(client, f"{CALCULATE}/applied-tariff", dnsp=dnsp, code=code, datetime=when)


# ── The contract's own examples ──


def _asked(path: str) -> dict:
    """The example of each parameter: what the page sends when a reader tries it."""
    found = {}
    for given in CONTRACT["paths"][path]["get"].get("parameters", []):
        name = given.get("$ref", "").rsplit("/", 1)[-1]
        parameter = CONTRACT["components"]["parameters"][name] if name else given
        found[parameter["name"]] = parameter["example"]
    return found


@pytest.mark.parametrize(
    "path",
    ["/api/v2/health", "/api/v2/tariffs/{dnsp}/{code}", f"{CALCULATE}/applied-tariff",
     f"{CALCULATE}/demand-cost", f"{CALCULATE}/demand-windows"],
)  # fmt: skip
def test_the_contracts_example_is_the_live_answer(client, path):
    asked = _asked(path)
    in_path = [name for name in asked if f"{{{name}}}" in path]
    url = path.format(**{name: asked.pop(name) for name in in_path})
    found, expected = get(client, url, **asked), example(path)
    assert found == expected


@pytest.mark.parametrize(
    ("when", "period", "rate"),
    [("2027-01-13T17:30:00", "off_peak", 0.07386), ("2027-07-14T17:30:00", "peak", 0.19084)],
)
def test_the_worked_example_of_applied_tariff(client, when, period, rate):
    """Evoenergy 017 at 5:30 pm in Canberra, in daylight saving time and out of it."""
    [found] = applied(client, "evoenergy", "017", when)["rates"]
    assert (found["period"], found["rate"]) == (period, rate)


def test_the_worked_example_of_demand_cost(client):
    """A 4.5 kW peak on Energex 3900."""
    found = cost(client, "energex", "3900", 4.5)
    names = ("monthly_cost", "window_hours_per_month", "cost_per_kwh")
    assert [found[name] for name in names] == [31.5, 150, 0.04667]


def test_the_worked_example_of_demand_windows(client):
    """Endeavour N72 from 22 to 27 January 2027: not the weekend, nor Australia Day."""
    found = windows(client, "2027-01-22T00:00:00", "2027-01-28T00:00:00", "N72", "endeavour")
    assert [(w["start"], w["end"]) for w in found] == [
        (f"2027-01-{day}T16:00:00+11:00", f"2027-01-{day}T20:00:00+11:00") for day in (22, 25, 27)
    ]


@pytest.mark.parametrize("path", ["/api/v2/dnsps", "/api/v2/tariffs/{dnsp}"])
def test_the_contracts_list_examples_are_entries_of_the_live_list(client, path):
    expected = example(path)
    codes = {entry["code"] for entry in expected}
    found = get(client, path.format(**_asked(path)))
    assert [entry for entry in found if entry["code"] in codes] == expected


def test_the_newest_version_of_the_history_example_is_the_live_one(client):
    """The older one shows the shape. No seeded tariff has two versions yet: the live one is 1."""
    newest, older = example("/api/v2/tariffs/{dnsp}/{code}/history")
    assert (newest["version"], older["version"]) == (2, 1)
    assert get(client, "/api/v2/tariffs/ausnet/NEE11/history") == [newest | {"version": 1}]


def test_each_version_has_its_number(made_up):
    """In the list, the tariff and its history, and it is the one in effect that is listed."""
    client = made_up(
        tariff(effective_from="2025-07-01"), tariff(version=2, effective_from="2026-07-01")
    )
    path = "/api/v2/tariffs/acme"
    assert [entry["version"] for entry in get(client, path)] == [2]
    assert get(client, f"{path}/T1")["version"] == 2
    assert [entry["version"] for entry in get(client, f"{path}/T1/history")] == [2, 1]


# ── Lists ──


def test_distributors_are_by_code_and_count_their_list(client):
    found = get(client, "/api/v2/dnsps")
    assert len(found) == 13
    assert [d["code"] for d in found] == sorted(d["code"] for d in found)
    for dnsp in found:
        assert dnsp["tariff_count"] == len(get(client, f"/api/v2/tariffs/{dnsp['code']}"))


def test_the_list_is_summaries_by_code(client):
    found = get(client, "/api/v2/tariffs/endeavour")
    assert [t["code"] for t in found] == sorted(t["code"] for t in found)
    for entry in found:
        detail = get(client, f"/api/v2/tariffs/endeavour/{entry['code']}")
        assert entry == {name: detail[name] for name in entry}
        assert "rates" not in entry


def test_detail_is_todays_version_and_history_is_all(made_up):
    client = made_up(
        tariff(name="Now"), tariff(name="Next", version=2, effective_from="2027-07-01")
    )
    assert get(client, "/api/v2/tariffs/acme/T1")["name"] == "Now"
    history = get(client, "/api/v2/tariffs/acme/T1/history")
    assert [t["name"] for t in history] == ["Next", "Now"]


# ── What applies now ──


def test_a_circuit_that_is_off_is_left_out(client):
    assert applied(client, "ausnet", "NEE30", "2027-01-13T12:00:00")["rates"] == []


def test_a_block_tariff_gives_every_block(client):
    found = applied(client, "endeavour", "N90", "2027-01-13T12:00:00")["rates"]
    assert [(r["period"], r["block"]) for r in found] == [
        ("anytime", {"from_kwh": 0, "to_kwh": 30000, "per": "quarter"}),
        ("anytime", {"from_kwh": 30000, "to_kwh": None, "per": "quarter"}),
    ]


def test_every_billed_charge_is_listed_and_only_the_open_one_is_active(client):
    found = applied(client, "energex", "7200", "2027-01-16T14:00:00+10:00")["demand_charges"]
    assert [(c["period"], c["active"]) for c in found] == [("peak", False), ("shoulder", True)]
    assert {w["days"] for w in found[1]["windows"]} == {"weekdays", "weekends"}


def test_active_is_answered_for_a_moment_only(client):
    detail = get(client, "/api/v2/tariffs/energex/3900")["demand_charges"]
    assert [c["active"] for c in detail] == [None]


def test_a_rate_with_a_timed_and_an_all_day_window(made_up):
    """Only its timed window beats another all-day rate."""
    client = made_up(tariff(tariff_type="tou", rates=[
        rate([at(None, None, months=[1]), at("10:00", "14:00", months=[2])], "off_peak", 0.1),
        rate(at(None, None, months=[2]), "shoulder", 0.2),
        rate(at("16:00", "21:00"), "peak", 0.3),
    ]))  # fmt: skip

    def prices(when: str) -> list[float]:
        return [r["rate"] for r in applied(client, "acme", "T1", when)["rates"]]

    assert prices("2027-01-13T12:00:00") == [0.1]
    assert prices("2027-01-13T17:00:00") == [0.3]
    assert prices("2027-02-10T12:00:00") == [0.1]
    assert prices("2027-02-10T15:00:00") == [0.2]


def test_a_charge_is_listed_in_its_billed_months_only(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("16:00", "21:00", months=[1]), 5.0, billed_months=[1, 2]),
    ]))  # fmt: skip

    def listed(when: str) -> list[bool]:
        return [c["active"] for c in applied(client, "acme", "T1", when)["demand_charges"]]

    assert listed("2027-01-13T17:00:00") == [True]
    assert listed("2027-02-10T17:00:00") == [False]
    assert listed("2027-03-10T17:00:00") == []


def test_a_timed_rate_beats_the_all_day_rate_of_its_own_circuit_only(made_up):
    client = made_up(tariff(tariff_type="tou", rates=[
        rate(price=0.2, period="off_peak"),
        rate(at("16:00", "21:00"), "peak", 0.3),
        rate(price=0.05, circuit="controlled_load"),
    ]))  # fmt: skip

    def prices(when: str) -> list[float]:
        return [r["rate"] for r in applied(client, "acme", "T1", when)["rates"]]

    assert prices("2027-01-13T17:00:00") == [0.3, 0.05]
    assert prices("2027-01-13T12:00:00") == [0.2, 0.05]


@pytest.mark.parametrize(
    ("sent", "answered"),
    [
        ("2027-01-13T17:00:00", "2027-01-13T17:00:00+11:00"),
        ("2027-01-13T06:00:00Z", "2027-01-13T17:00:00+11:00"),
        ("2027-01-13T16:00:00+10:00", "2027-01-13T17:00:00+11:00"),
        # A `+` sent as it is arrives as a space.
        ("2027-01-13T16:00:00 10:00", "2027-01-13T17:00:00+11:00"),
        ("2027-01-13 17:00", "2027-01-13T17:00:00+11:00"),
        ("2027-01-13", "2027-01-13T00:00:00+11:00"),
    ],
)
def test_datetime_is_answered_in_the_distributors_offset(client, sent, answered):
    assert applied(client, "ausgrid", "EA025", sent)["datetime"] == answered


def test_the_version_is_the_one_of_the_local_date(made_up):
    client = made_up(
        tariff(), tariff(version=2, effective_from="2027-07-01", rates=[rate(price=0.9)])
    )

    def price(when: str) -> float:
        return applied(client, "acme", "T1", when)["rates"][0]["rate"]

    assert price("2027-06-30T13:59:00Z") == 0.1
    assert price("2027-06-30T14:00:00Z") == 0.9


# ── Peak demand ──


def cost(client, dnsp: str, code: str, peak: float, day: str | None = None) -> dict:
    sent = {"date": day} if day else {}
    return get(client, f"{CALCULATE}/demand-cost", dnsp=dnsp, code=code, peak_demand=peak, **sent)


def test_the_cost_uses_the_highest_charge_and_all_its_windows(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("10:00", "14:00"), 2.0, "off_peak"),
        demand([at("16:00", "20:00", "weekdays", "excluded"),
                at("16:00", "18:00", "weekends", "included")], 6.0),
    ]))  # fmt: skip
    found = cost(client, "acme", "T1", 3)
    hours = 4 * 30 * 5 / 7 + 2 * 30 * 2 / 7
    assert found["window_hours_per_month"] == pytest.approx(hours)
    assert found["cost_per_kwh"] == round(6 / hours, 5)
    assert (found["demand_charge"]["rate"], found["monthly_cost"]) == (6.0, 18.0)


def test_no_demand_costs_nothing(client):
    found = cost(client, "energex", "3900", 0)
    assert (found["monthly_cost"], found["cost_per_kwh"]) == (0, 0)


@pytest.mark.parametrize(
    ("day", "rate"), [("2027-01-13", 11.473), ("2026-07-14", 2.862), ("2026-12-01", 11.473)]
)
def test_the_cost_is_the_charge_of_the_month(client, day, rate):
    """AusNet NASN12 prices December to March apart from the rest of the year."""
    found = cost(client, "ausnet", "NASN12", 10, day)
    assert (found["date"], found["demand_charge"]["rate"]) == (day, rate)
    assert found["monthly_cost"] == round(rate * 10, 2)


def test_a_charge_billed_in_a_month_it_does_not_measure(client):
    """SA Power Networks LBAD measures November to March and bills all year."""
    january, july = (cost(client, "sapn", "LBAD", 50, d) for d in ("2027-01-13", "2026-07-13"))
    assert january["monthly_cost"] == july["monthly_cost"] == 511.2
    assert january["window_hours_per_month"] == july["window_hours_per_month"] > 0


DAILY = {"price": 0.295562, "billed_peak": "day", "above": 8.5}
CONTRACT_60 = {"price": 6.5, "billed_peak": "rolling_12_months", "minimum": 60}


@pytest.mark.parametrize(
    ("charge", "peak", "charged", "monthly", "per_kwh"),
    [
        (DAILY, 10.5, 2.0, 17.73, 0.01232), (DAILY, 8.6, 0.1, 0.89, 0.01232),
        (DAILY, 8.5, 0, 0, 0), (DAILY, 0, 0, 0, 0),
        (CONTRACT_60, 45, 60, 390.0, 0.00903), (CONTRACT_60, 0, 60, 390.0, 0.00903),
        (CONTRACT_60, 75, 75, 487.5, 0.00903),
    ],
)  # fmt: skip
def test_a_threshold_a_minimum_and_a_daily_peak(made_up, charge, peak, charged, monthly, per_kwh):
    priced = demand(at(None, None), **charge)
    client = made_up(tariff(tariff_type="demand", demand_charges=[priced]))
    found = cost(client, "acme", "T1", peak)
    names = ("peak_demand", "charged_demand", "monthly_cost", "cost_per_kwh")
    assert [found[name] for name in names] == [peak, charged, monthly, per_kwh]
    assert found["window_hours_per_month"] == 720
    assert found["demand_charge"]["rate"] == charge["price"]


def test_a_month_with_no_demand_charge_costs_nothing(client):
    """Ausgrid EA111 has no demand charge in April."""
    found = cost(client, "ausgrid", "EA111", 5, "2027-04-13")
    assert found["demand_charge"] is None
    names = ("charged_demand", "monthly_cost", "window_hours_per_month", "cost_per_kwh")
    assert [found[name] for name in names] == [0, 0, 0, 0]


def test_the_cost_is_todays_when_no_date_is_sent(made_up, monkeypatch):
    """Today on the distributor's date: 14:00 UTC on 31 January is 1 February in Sydney."""
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("16:00", "21:00", months=[1]), 5.0),
        demand(at("16:00", "21:00", months=[2]), 2.0),
    ]))  # fmt: skip
    monkeypatch.setattr(clock, "utcnow", lambda: datetime(2027, 1, 31, 14, tzinfo=UTC))
    found = cost(client, "acme", "T1", 1)
    assert (found["date"], found["monthly_cost"]) == ("2027-02-01", 2.0)


def windows(client, start: str, end: str, code: str = "T1", dnsp: str = "acme") -> list[dict]:
    return get(client, f"{CALCULATE}/demand-windows", dnsp=dnsp, code=code, start=start, end=end)


def _spans(found: list[dict]) -> list[tuple]:
    return [(w["start"], w["end"], w["demand_charge"]["rate"]) for w in found]


def test_overlapping_charges_keep_their_own_windows(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("16:00", "21:00"), 5.0), demand(at("15:00", "17:00"), 2.0, "off_peak"),
    ]))  # fmt: skip
    found = windows(client, "2027-01-13T00:00:00+11:00", "2027-01-14T00:00:00+11:00")
    day = "2027-01-13T"
    assert _spans(found) == [
        (f"{day}15:00:00+11:00", f"{day}17:00:00+11:00", 2.0),
        (f"{day}16:00:00+11:00", f"{day}21:00:00+11:00", 5.0),
    ]
    assert [w["demand_charge"]["active"] for w in found] == [None, None]


def test_windows_that_start_together_are_highest_rate_first(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("16:00", "18:00"), 2.0, "off_peak"), demand(at("16:00", "21:00"), 5.0),
    ]))  # fmt: skip
    found = windows(client, "2027-01-13T00:00:00+11:00", "2027-01-15T00:00:00+11:00")
    assert [(start[8:10], price) for start, _, price in _spans(found)] == [
        ("13", 5.0), ("13", 2.0), ("14", 5.0), ("14", 2.0),
    ]  # fmt: skip


def test_a_window_is_cut_to_the_range_and_runs_past_midnight(made_up):
    client = made_up(
        tariff(tariff_type="demand", demand_charges=[demand(at("22:00", "02:00"))])
    )
    start, end = "2027-01-13T23:00:00+11:00", "2027-01-14T01:00:00+11:00"
    assert _spans(windows(client, start, end)) == [(start, end, 5.0)]


def test_windows_of_one_charge_that_touch_are_one(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand([at("16:00", "00:00"), at("00:00", "02:00")]),
    ]))  # fmt: skip
    found = windows(client, "2027-01-13T12:00:00+11:00", "2027-01-14T12:00:00+11:00")
    assert _spans(found) == [("2027-01-13T16:00:00+11:00", "2027-01-14T02:00:00+11:00", 5.0)]


def test_a_range_with_no_offset_is_the_distributors_time(client):
    """Across the night daylight saving starts in Sydney, 4 October 2026."""
    sent = ("2026-10-02T12:00:00", "2026-10-06T12:00:00")
    plain = windows(client, *sent, "EA302", "ausgrid")
    assert plain == windows(client, f"{sent[0]}+10:00", f"{sent[1]}+11:00", "EA302", "ausgrid")
    assert plain


def test_a_charge_that_changes_with_the_version_keeps_each_versions_price(made_up):
    def version(number: int, start: str, price: float) -> dict:
        changes = {"version": number, "effective_from": start, "tariff_type": "demand"}
        return tariff(**changes, demand_charges=[
            demand(at(None, None), price), demand(at("10:00", "14:00"), 2.0, "off_peak"),
        ])  # fmt: skip

    client = made_up(version(1, "2026-07-01", 5.0), version(2, "2027-07-01", 6.0))
    found = windows(client, "2027-06-30T00:00:00", "2027-07-02T00:00:00")
    midnight = "2027-07-01T00:00:00+10:00"
    assert [span for span in _spans(found) if span[2] != 2.0] == [
        ("2027-06-30T00:00:00+10:00", midnight, 5.0), (midnight, "2027-07-02T00:00:00+10:00", 6.0),
    ]  # fmt: skip
    assert len(found) == 4


def test_a_tariff_with_no_demand_charge_has_no_windows(client):
    found = windows(client, "2027-01-13T00:00:00+10:00", "2027-01-14T00:00:00+10:00", "6900",
                    "energex")  # fmt: skip
    assert found == []


def test_thirty_one_days_across_a_daylight_saving_change(client):
    found = windows(client, "2026-09-20T00:00:00+10:00", "2026-10-21T00:00:00+10:00", "EA302",
                    "ausgrid")  # fmt: skip
    assert found[0]["start"].endswith("+10:00")
    assert found[-1]["start"].endswith("+11:00")


# ── Errors: one shape ──

RATE = f"{CALCULATE}/applied-tariff?dnsp=energex&code=3900"
COST = f"{CALCULATE}/demand-cost?dnsp=energex"
WINDOWS = f"{CALCULATE}/demand-windows?dnsp=energex&code=3900"
DAY = "start=2027-01-13T00:00:00Z"
ERRORS = {
    "no such path": ("/api/v2/nothing", 404, "Not Found"),
    "no such distributor": ("/api/v2/tariffs/nobody", 404, "'nobody'"),
    "no such tariff": (
        "/api/v2/tariffs/energex/X1", 404, "Tariff 'X1' not found for DNSP 'energex'"),
    "no history": ("/api/v2/tariffs/energex/X1/history", 404, "'X1'"),
    "no such tariff now": (f"{RATE}1&datetime=2027-01-13", 404, "'39001'"),
    "no such tariff to price": (f"{COST}&code=X1&peak_demand=1", 404, "'X1'"),
    "no such tariff in the range": (f"{WINDOWS}1&{DAY}&end=2027-01-14T00:00:00Z", 404, "'39001'"),
    "before the first version": (f"{RATE}&datetime=2020-01-01", 404, "2020-01-01"),
    "a day in the range before the first version": (
        f"{WINDOWS}&start=2026-06-30T00:00:00Z&end=2026-07-03T00:00:00Z", 404, "2026-06-30"),
    "missing": (RATE, 400, "datetime: "),
    "two missing": (f"{CALCULATE}/applied-tariff?dnsp=energex", 400, "code: "),
    "unreadable": (
        f"{RATE}&datetime=yesterday", 400, "datetime: 'yesterday' is not an ISO 8601 datetime"),
    "empty": (f"{RATE}&datetime=", 400, "datetime: "),
    "before the calendar": (f"{RATE}&datetime=0001-01-01T00:00:00%2B14:00", 400, "datetime: "),
    "after the calendar": (f"{RATE}&datetime=9999-12-31T23:59:59-10:00", 400, "datetime: "),
    "text for a number": (f"{COST}&code=3900&peak_demand=lots", 400, "peak_demand: "),
    "negative": (f"{COST}&code=3900&peak_demand=-1", 400, "peak_demand: "),
    "nan": (f"{COST}&code=3900&peak_demand=nan", 400, "peak_demand: "),
    "inf": (f"{COST}&code=3900&peak_demand=inf", 400, "peak_demand: "),
    "too large to price": (
        f"{COST}&code=3900&peak_demand=1.7e308", 400, "peak_demand: "),
    "no demand charge": (f"{COST}&code=6900&peak_demand=1", 400, "no demand charge"),
    "a tariff parameter, as on v1": (
        f"{CALCULATE}/applied-tariff?dnsp=energex&tariff=3900&datetime=2027-01-13", 400, "code: "),
    "v1's current-rate": (f"{CALCULATE}/current-rate", 404, "Not Found"),
    "v1's demand-surcharge": (f"{CALCULATE}/demand-surcharge", 404, "Not Found"),
    "a date that is not one": (
        f"{COST}&code=3900&peak_demand=1&date=2027-02-30", 400,
        "date: '2027-02-30' is not a date, YYYY-MM-DD"),
    "a date with a time": (
        f"{COST}&code=3900&peak_demand=1&date=2027-01-13T00:00:00", 400, "date: "),
    "a date in another form": (f"{COST}&code=3900&peak_demand=1&date=20270113", 400, "date: "),
    "an empty date": (f"{COST}&code=3900&peak_demand=1&date=", 400, "date: "),
    "a date before the first version": (
        f"{COST}&code=3900&peak_demand=1&date=2020-01-01", 404, "2020-01-01"),
    "end before start": (f"{WINDOWS}&{DAY}&end=2027-01-12T00:00:00Z", 400, "end: "),
    "no range": (f"{WINDOWS}&{DAY}&end=2027-01-13T00:00:00Z", 400, "end: "),
    "over 31 days": (f"{WINDOWS}&{DAY}&end=2027-02-13T00:00:01Z", 400, "31 days"),
    "a range at the end of the calendar": (
        f"{WINDOWS}&start=9999-12-30T00:00:00Z&end=9999-12-31T23:00:00Z", 400, "end: "),
    "a range at the start of the calendar": (
        f"{WINDOWS}&start=0001-01-01T00:00:00%2B10:00&end=0001-01-02T00:00:00%2B10:00", 400,
        "start: "),
}  # fmt: skip


def _is_error(response, status: int, text: str) -> None:
    assert response.status_code == status, response.text
    body = response.json()
    assert list(body) == ["detail"]
    assert isinstance(body["detail"], str)
    assert text in body["detail"]


@pytest.mark.parametrize(("url", "status", "text"), ERRORS.values(), ids=ERRORS)
def test_an_error_has_one_text_detail(client, url, status, text):
    _is_error(client.get(url), status, text)


@pytest.mark.parametrize("when", ["9999-12-31T23:59:59", "9999-12-31T12:00:00Z", "9999-12-31"])
@pytest.mark.parametrize("name", ["energex/3900", "ausgrid/EA116", "evoenergy/025", "sapn/RTOU"])
def test_the_last_day_of_the_calendar_does_not_fail(client, name, when):
    dnsp, code = name.split("/")
    response = client.get(
        f"{CALCULATE}/applied-tariff", params={"dnsp": dnsp, "code": code, "datetime": when}
    )
    assert response.status_code in (200, 400), response.text


def test_a_wrong_method_is_an_error_of_the_same_shape(client):
    _is_error(client.post("/api/v2/dnsps"), 405, "Method Not Allowed")


def test_the_21st_request_in_a_minute_is_refused(client, monkeypatch):
    app.state.limiter.reset()
    monkeypatch.setattr(app.state.limiter, "enabled", True)
    for _ in range(20):
        assert client.get("/api/v2/tariffs/energex").status_code == 200
    refused = client.get("/api/v2/tariffs/energex")
    other = client.get("/api/v2/tariffs/ausgrid")
    app.state.limiter.reset()
    _is_error(refused, 429, "Rate limit exceeded: 20 per 1 minute")
    assert 0 <= int(refused.headers["retry-after"]) <= 60
    assert other.status_code == 200, "another path has its own count"


@pytest.mark.parametrize(
    ("path", "body"),
    [("/api/v2/health", '{"detail":"Internal server error"}'),
     ("/api/v1/health", "Internal Server Error")],
)  # fmt: skip
def test_a_failure_of_the_service_has_its_versions_shape(client, monkeypatch, path, body):
    from fastapi.testclient import TestClient

    def fails(*args, **kwargs):
        raise RuntimeError("secret detail")

    [route] = [r for r in app.routes if r.path == path]
    monkeypatch.setattr(route.dependant, "call", fails)
    response = TestClient(app, raise_server_exceptions=False).get(path)
    assert (response.status_code, response.text) == (500, body)
    assert ("deprecation" in response.headers) is path.startswith("/api/v1/")


# ── The document ──


def test_openapi_json_is_the_contract(client):
    assert client.get("/openapi.json").json() == json.loads(json.dumps(CONTRACT, default=str))


def test_docs_show_it(client):
    page = client.get("/docs")
    assert page.status_code == 200
    assert "'/openapi.json'" in page.text


def test_docs_add_the_model_links_and_sections_to_the_viewer(client):
    """docs.js reads `ui`, which the viewer's own script sets, so it has to come after it."""
    page = client.get("/docs").text
    script = (ROOT / "app" / "v2" / "docs.js").read_text(encoding="utf-8")
    assert "</script" not in script
    assert 0 < page.index("const ui = SwaggerUIBundle(") < page.index(script)
    assert "ui.specSelectors" in script


@pytest.mark.parametrize("path", ["/docs", "/openapi.json"])
def test_a_reader_never_sees_an_old_contract(client, path):
    assert client.get(path).headers["cache-control"] == "no-cache"


# ── A withdrawn tariff (#122) ──


@pytest.fixture
def withdrawn(made_up, monkeypatch):
    """T1 ends on 1 March 2027, which is today in Sydney. T2 goes on."""
    monkeypatch.setattr(clock, "utcnow", lambda: datetime(2027, 2, 28, 14, tzinfo=UTC))
    priced = {"tariff_type": "demand", "demand_charges": [demand(at("16:00", "21:00"), 5.0)]}
    return made_up(tariff(effective_to="2027-03-01", **priced), tariff(code="T2"))


def test_a_withdrawn_tariff_leaves_the_lists_and_keeps_its_history(withdrawn):
    assert [entry["code"] for entry in get(withdrawn, "/api/v2/tariffs/acme")] == ["T2"]
    assert get(withdrawn, "/api/v2/dnsps")[0]["tariff_count"] == 1
    assert withdrawn.get("/api/v2/tariffs/acme/T1").status_code == 404
    [version] = get(withdrawn, "/api/v2/tariffs/acme/T1/history")
    assert version["effective_to"] == "2027-03-01"


def test_a_withdrawn_tariff_is_priced_up_to_its_last_day(withdrawn):
    asked = {"dnsp": "acme", "code": "T1"}
    last, gone = "2027-02-28T17:00:00", "2027-03-01T00:00:00"
    assert applied(withdrawn, "acme", "T1", last)["rates"]
    assert cost(withdrawn, "acme", "T1", 2, "2027-02-28")["monthly_cost"] == 10
    assert len(windows(withdrawn, "2027-02-27T00:00:00", gone)) == 2
    for path, sent in [
        ("applied-tariff", {"datetime": gone}),
        ("demand-cost", {"peak_demand": 2}),
        ("demand-windows", {"start": last, "end": "2027-03-01T01:00:00"}),
    ]:
        response = withdrawn.get(f"{CALCULATE}/{path}", params=asked | sent)
        assert response.status_code == 404, path
        assert response.json()["detail"] == "Tariff 'T1' has no version in effect on 2027-03-01"
