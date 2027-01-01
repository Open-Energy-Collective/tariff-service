"""The /api/v2 endpoints (#154)."""

import json
from pathlib import Path

import pytest
import yaml

from app.main import app
from app.v2.store import Store
from seed.build_db import build_v2
from tests.v2.seeds import DNSP, at, demand, rate, seed_file, tariff

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = yaml.safe_load((ROOT / "docs" / "spec" / "openapi.yaml").read_text(encoding="utf-8"))
CALCULATE = "/api/v2/calculate"


def example(path: str, name: str, status: str = "200"):
    response = CONTRACT["paths"][path]["get"]["responses"][status]
    return response["content"]["application/json"]["examples"][name]["value"]


def get(client, path: str, **params):
    response = client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def current(client, dnsp: str, code: str, when: str) -> dict:
    return get(client, f"{CALCULATE}/current-rate", dnsp=dnsp, tariff=code, datetime=when)


# ── The contract's own examples ──


def test_health(client):
    expected = example("/api/v2/health", "up")
    assert get(client, "/api/v2/health") == expected


def test_detail_is_the_contracts_example(client):
    found = get(client, "/api/v2/tariffs/energex/3900")
    assert found == example("/api/v2/tariffs/{dnsp}/{code}", "demand")


def test_current_rate_is_the_contracts_example(client):
    found = current(client, "energex", "3900", "2027-01-13T17:00:00+10:00")
    assert found == example(f"{CALCULATE}/current-rate", "demand_window")


def test_surcharge_is_the_contracts_example(client):
    found = get(client, f"{CALCULATE}/demand-surcharge", dnsp="energex", tariff="3900",
                peak_demand=4.5)  # fmt: skip
    assert found == example(f"{CALCULATE}/demand-surcharge", "energex")


def test_windows_are_the_contracts_example(client):
    found = get(client, f"{CALCULATE}/demand-windows", dnsp="energex", tariff="3900",
                start="2027-01-13T00:00:00+10:00", end="2027-01-15T00:00:00+10:00")  # fmt: skip
    assert found == example(f"{CALCULATE}/demand-windows", "two_days")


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
    [n73] = [t for t in found if t["code"] == "N73"]
    assert n73 == next(
        t for t in example("/api/v2/tariffs/{dnsp}", "endeavour") if t["code"] == "N73"
    )


@pytest.fixture
def made_up(client_for, tmp_path):
    def make(*tariffs: dict):
        path = tmp_path / "v2.db"
        build_v2(path, seed_file(*tariffs, dnsps=[DNSP]))
        return client_for(Store(path))

    return make


def test_detail_is_todays_version_and_history_is_all(made_up):
    client = made_up(tariff(name="Now"), tariff(name="Next", effective_from="2027-07-01"))
    assert get(client, "/api/v2/tariffs/acme/T1")["name"] == "Now"
    history = get(client, "/api/v2/tariffs/acme/T1/history")
    assert [t["name"] for t in history] == ["Next", "Now"]


# ── What applies now ──


def test_a_circuit_that_is_off_is_left_out(client):
    assert current(client, "ausnet", "NEE30", "2027-01-13T12:00:00")["rates"] == []


def test_a_block_tariff_gives_every_block(client):
    found = current(client, "endeavour", "N90", "2027-01-13T12:00:00")["rates"]
    assert [r["period"] for r in found] == ["block_1", "block_2"]


def test_every_billed_charge_is_listed_and_only_the_open_one_is_active(client):
    found = current(client, "energex", "7200", "2027-01-16T14:00:00+10:00")["demand_charges"]
    assert len(found) == 4
    assert [c["rate"] for c in found] == sorted((c["rate"] for c in found), reverse=True)
    active = [(c["period"], c["days"]) for c in found if c["active"]]
    assert active == [("shoulder", "weekends")]


def test_a_charge_is_listed_in_its_billed_months_only(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("16:00", "21:00", months=[1]), 5.0, billed_months=[1, 2]),
    ]))  # fmt: skip

    def listed(when: str) -> list[bool]:
        return [c["active"] for c in current(client, "acme", "T1", when)["demand_charges"]]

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
        return [r["rate"] for r in current(client, "acme", "T1", when)["rates"]]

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
    assert current(client, "ausgrid", "EA025", sent)["datetime"] == answered


def test_the_version_is_the_one_of_the_local_date(made_up):
    client = made_up(tariff(), tariff(effective_from="2027-07-01", rates=[rate(price=0.9)]))

    def price(when: str) -> float:
        return current(client, "acme", "T1", when)["rates"][0]["rate"]

    assert price("2027-06-30T13:59:00Z") == 0.1
    assert price("2027-06-30T14:00:00Z") == 0.9


# ── Peak demand ──


def test_surcharge_uses_the_highest_charge_and_all_its_windows(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("10:00", "14:00"), 2.0, "off_peak"),
        demand(at("16:00", "20:00", "weekdays", "excluded"), 6.0),
        demand(at("16:00", "18:00", "weekends", "included"), 6.0),
    ]))  # fmt: skip
    found = get(client, f"{CALCULATE}/demand-surcharge", dnsp="acme", tariff="T1", peak_demand=3)
    hours = 4 * 30 * 5 / 7 + 2 * 30 * 2 / 7
    assert found["window_hours_per_month"] == pytest.approx(hours)
    assert found["surcharge_per_kwh"] == round(6 / hours, 5)
    assert (found["rate"], found["monthly_charge"]) == (6.0, 18.0)


def test_no_demand_costs_nothing(client):
    found = get(client, f"{CALCULATE}/demand-surcharge", dnsp="energex", tariff="3900",
                peak_demand=0)  # fmt: skip
    assert (found["monthly_charge"], found["surcharge_per_kwh"]) == (0, 0)


def windows(client, start: str, end: str, code: str = "T1", dnsp: str = "acme") -> dict:
    return get(client, f"{CALCULATE}/demand-windows", dnsp=dnsp, tariff=code, start=start, end=end)


def test_overlapping_charges_keep_their_own_windows(made_up):
    client = made_up(tariff(tariff_type="demand", demand_charges=[
        demand(at("16:00", "21:00"), 5.0), demand(at("15:00", "17:00"), 2.0, "off_peak"),
    ]))  # fmt: skip
    found = windows(client, "2027-01-13T00:00:00+11:00", "2027-01-14T00:00:00+11:00")
    day = "2027-01-13T"
    assert found["windows"] == [
        {"start": f"{day}15:00:00+11:00", "end": f"{day}16:00:00+11:00", "rate": 2.0},
        {"start": f"{day}16:00:00+11:00", "end": f"{day}21:00:00+11:00", "rate": 5.0},
    ]
    assert [(c["rate"], c["windows"]) for c in found["charges"]] == [
        (5.0, [{"start": f"{day}16:00:00+11:00", "end": f"{day}21:00:00+11:00"}]),
        (2.0, [{"start": f"{day}15:00:00+11:00", "end": f"{day}17:00:00+11:00"}]),
    ]


def test_a_window_is_cut_to_the_range_and_runs_past_midnight(made_up):
    client = made_up(
        tariff(tariff_type="demand", demand_charges=[demand(at("22:00", "02:00"))])
    )
    found = windows(client, "2027-01-13T23:00:00+11:00", "2027-01-14T01:00:00+11:00")
    [span] = found["charges"][0]["windows"]
    assert (span["start"], span["end"]) == (found["start"], found["end"])


def test_a_charge_that_changes_with_the_version_is_listed_for_each(made_up):
    def version(start: str, price: float) -> dict:
        return tariff(tariff_type="demand", effective_from=start, demand_charges=[
            demand(at("16:00", "21:00"), price),
            demand(at("10:00", "14:00"), 2.0, "off_peak"),
        ])  # fmt: skip

    client = made_up(version("2026-07-01", 5.0), version("2027-07-01", 6.0))
    found = windows(client, "2027-06-30T00:00:00+10:00", "2027-07-02T00:00:00+10:00")
    listed = [(c["rate"], len(c["windows"])) for c in found["charges"]]
    assert listed == [(6.0, 1), (5.0, 1), (2.0, 2)]


def test_a_tariff_with_no_demand_charge_has_no_windows(client):
    found = windows(client, "2027-01-13T00:00:00+10:00", "2027-01-14T00:00:00+10:00", "6900",
                    "energex")  # fmt: skip
    assert (found["windows"], found["charges"]) == ([], [])


def test_thirty_one_days_across_a_daylight_saving_change(client):
    found = windows(client, "2026-09-20T00:00:00+10:00", "2026-10-21T00:00:00+10:00", "EA116",
                    "ausgrid")  # fmt: skip
    assert found["start"] == "2026-09-20T00:00:00+10:00"
    assert found["end"] == "2026-10-21T01:00:00+11:00"


# ── Errors: one shape ──

RATE = f"{CALCULATE}/current-rate?dnsp=energex&tariff=3900"
SURCHARGE = f"{CALCULATE}/demand-surcharge?dnsp=energex"
WINDOWS = f"{CALCULATE}/demand-windows?dnsp=energex&tariff=3900"
DAY = "start=2027-01-13T00:00:00Z"
ERRORS = {
    "no such path": ("/api/v2/nothing", 404, "Not Found"),
    "no such distributor": ("/api/v2/tariffs/nobody", 404, "'nobody'"),
    "no such tariff": (
        "/api/v2/tariffs/energex/X1", 404, "Tariff 'X1' not found for DNSP 'energex'"),
    "no history": ("/api/v2/tariffs/energex/X1/history", 404, "'X1'"),
    "no such tariff now": (f"{RATE}1&datetime=2027-01-13", 404, "'39001'"),
    "no such tariff to price": (f"{SURCHARGE}&tariff=X1&peak_demand=1", 404, "'X1'"),
    "no such tariff in the range": (f"{WINDOWS}1&{DAY}&end=2027-01-14T00:00:00Z", 404, "'39001'"),
    "before the first version": (f"{RATE}&datetime=2020-01-01", 404, "2020-01-01"),
    "a day in the range before the first version": (
        f"{WINDOWS}&start=2026-06-30T00:00:00Z&end=2026-07-03T00:00:00Z", 404, "2026-06-30"),
    "missing": (RATE, 400, "datetime: "),
    "two missing": (f"{CALCULATE}/current-rate?dnsp=energex", 400, "tariff: "),
    "unreadable": (
        f"{RATE}&datetime=yesterday", 400, "datetime: 'yesterday' is not an ISO 8601 datetime"),
    "empty": (f"{RATE}&datetime=", 400, "datetime: "),
    "before the calendar": (f"{RATE}&datetime=0001-01-01T00:00:00%2B14:00", 400, "datetime: "),
    "after the calendar": (f"{RATE}&datetime=9999-12-31T23:59:59-10:00", 400, "datetime: "),
    "text for a number": (f"{SURCHARGE}&tariff=3900&peak_demand=lots", 400, "peak_demand: "),
    "negative": (f"{SURCHARGE}&tariff=3900&peak_demand=-1", 400, "peak_demand: "),
    "nan": (f"{SURCHARGE}&tariff=3900&peak_demand=nan", 400, "peak_demand: "),
    "inf": (f"{SURCHARGE}&tariff=3900&peak_demand=inf", 400, "peak_demand: "),
    "too large to price": (
        f"{SURCHARGE}&tariff=3900&peak_demand=1.7e308", 400, "peak_demand: "),
    "no demand charge": (f"{SURCHARGE}&tariff=6900&peak_demand=1", 400, "no demand charge"),
    "no offset": (
        f"{WINDOWS}&start=2027-01-13T00:00:00&end=2027-01-14T00:00:00Z", 400, "start: "),
    "end before start": (f"{WINDOWS}&{DAY}&end=2027-01-12T00:00:00Z", 400, "end: "),
    "no range": (f"{WINDOWS}&{DAY}&end=2027-01-13T00:00:00Z", 400, "end: "),
    "over 31 days": (f"{WINDOWS}&{DAY}&end=2027-02-13T00:00:01Z", 400, "31 days"),
    "a range at the end of the calendar": (
        f"{WINDOWS}&start=9999-12-30T00:00:00Z&end=9999-12-31T23:00:00Z", 400, "start: "),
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
        f"{CALCULATE}/current-rate", params={"dnsp": dnsp, "tariff": code, "datetime": when}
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
