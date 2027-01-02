"""seed/check.py: each rule refuses a wrong seed and accepts the one beside it (#153)."""

import json

import pytest

from seed.build_db import main
from seed.check import check_seed, load_seed_files
from tests.v2.seeds import (
    ALL_DAY,
    DNSP,
    FREE,
    at,
    block,
    demand,
    export,
    rate,
    seed_file,
    tariff,
)

PEAK, NIGHT = at("16:00", "21:00"), at("21:00", "07:00")
WEEKDAYS = at("16:00", "21:00", "weekdays", "excluded")
TOU = {"tariff_type": "tou"}
WIN = "rates.1.windows.1."
CONTROLLED = {"tariff_type": "controlled_load"}


def errors(*tariffs: dict, **changes) -> list:
    return check_seed(seed_file(*tariffs, **changes))


def refused(found: list, field: str, text: str) -> None:
    """One error is on `field` and says `text`, and every error names the tariff and file."""
    assert found, "accepted"
    assert all((e.file, e.dnsp, e.code) == ("acme.json", "acme", "T1") for e in found), found
    assert [e for e in found if e.field == field and text in e.message], found


def rates(*rows: dict, **changes) -> dict:
    return tariff(**{**TOU, "rates": list(rows), **changes})


def exports(*rows: dict) -> dict:
    return tariff(exports=list(rows))


def blocks(*sizes, window=ALL_DAY, period="anytime") -> list[dict]:
    """A rate for each block, at one window."""
    return [rate(window, period, block=block(*size)) for size in sizes]


def without(row: dict, key: str) -> dict:
    return {k: v for k, v in row.items() if k != key}


ACCEPTED = {
    "the base": tariff(),
    "a withdrawn tariff": tariff(effective_to="2027-07-01"),
    "notes and verified_by": tariff(notes="x", verified_by="official_price_list"),
    "no supply charge known": tariff(daily_supply_charge=None),
    "timed rates that meet": rates(rate(PEAK, "peak"), rate(NIGHT, "off_peak"),
                                   rate(at("07:00", "16:00"), "shoulder")),
    "a timed rate over an all-day one": rates(rate(PEAK, "peak"), rate(ALL_DAY, "off_peak")),
    "the same hours in other months": rates(
        rate(at("16:00", "21:00", months=[11, 12, 1]), "peak"),
        rate(at("16:00", "21:00", months=[2, 3]), "shoulder")),
    "the same hours on other days": rates(
        rate(WEEKDAYS, "peak"), rate(at("16:00", "21:00", "weekends", "included"), "off_peak")),
    "the same hours on two circuits": rates(
        rate(PEAK, "peak"), rate(PEAK, "anytime", circuit="controlled_load"), rate(), ),
    "all day on two circuits": tariff(rates=[rate(), rate(circuit="controlled_load")]),
    "blocks at the same hours": tariff(rates=[
        rate(block=block(0, 60)), rate(block=block(60, None))]),
    "blocks in any order": tariff(rates=blocks((90, None), (0, 60), (60, 90))),
    "one block that is open": tariff(rates=blocks((0, None))),
    "blocks in two timed windows, each from zero": rates(
        *blocks((0, 10), (10, None), window=PEAK, period="peak"),
        *blocks((0, 60), (60, None), window=NIGHT, period="off_peak")),
    "timed blocks over an all-day rate": rates(
        *blocks((0, 10), (10, None), window=PEAK, period="peak"), rate(ALL_DAY, "off_peak")),
    "a timed and an all-day window in one rate": rates(
        rate([ALL_DAY, at("10:00", "14:00")], "off_peak"), rate(PEAK, "peak")),
    "a credit and a charge at other hours": exports(
        export("credit", PEAK), export("charge", at("10:00", "14:00"), allowance=FREE)),
    "a credit and a charge at the same hours": exports(
        export("credit", PEAK), export("charge", PEAK)),
    "two credits in other months": exports(
        export("credit", at("16:00", "21:00", months=[1])),
        export("credit", at("16:00", "21:00", months=[2]))),
    "one all-day credit": exports(export("credit")),
    "one charge in two windows": tariff(
        tariff_type="demand",
        demand_charges=[demand([WEEKDAYS, at("16:00", "20:00", "weekends", "included")])]),
    "two charges of other periods": tariff(
        tariff_type="demand",
        demand_charges=[demand(PEAK), demand(at("10:00", "14:00"), 2.0, "off_peak")]),
    "a threshold on a daily peak": tariff(
        tariff_type="demand", demand_charges=[demand(PEAK, 0.3, billed_peak="day", above=8.5)]),
    "a minimum": tariff(
        tariff_type="demand",
        demand_charges=[demand(PEAK, billed_peak="rolling_12_months", minimum=60)]),
    "a monthly and a 12-month peak": tariff(
        tariff_type="demand", demand_charges=[
            demand(PEAK), demand(at("10:00", "14:00"), 2.0, "off_peak",
                                 billed_peak="rolling_12_months")]),
    "billed in more months than measured": tariff(
        tariff_type="demand",
        demand_charges=[demand(at("16:00", "21:00", months=[1, 2]), billed_months=[1, 2, 3])]),
}  # fmt: skip


@pytest.mark.parametrize("seed", ACCEPTED.values(), ids=ACCEPTED)
def test_accepted(seed):
    assert errors(seed) == []


REFUSED = {
    # Shape: unknown keys, missing keys, free text in an enum, and wrong types.
    "unknown tariff key": (tariff(rats=[]), "rats", "not permitted"),
    "unknown rate key": (tariff(rates=[rate() | {"season": "all"}]), "rates.1.season", "not perm"),
    "unknown allowance key": (
        exports(export("charge", PEAK, allowance=FREE | {"kw": 1})), "exports.1.allowance.kw",
        "not permitted"),
    "missing tariff key": (without(tariff(), "source_url"), "source_url", "required"),
    "missing version": (without(tariff(), "version"), "version", "required"),
    "version 0": (tariff(version=0), "version", "greater than or equal to 1"),
    "a version that is not whole": (tariff(version=1.5), "version", "integer"),
    "missing rate key": (tariff(rates=[without(rate(), "windows")]), "rates.1.windows", "required"),
    "no window": (tariff(rates=[rate([])]), "rates.1.windows", "at least 1"),
    "tariff_type": (tariff(tariff_type="tou_export"), "tariff_type", "'tou'"),
    "tariff_class": (tariff(tariff_class="homes"), "tariff_class", "'residential'"),
    "time_basis": (tariff(time_basis="AEST"), "time_basis", "'standard'"),
    "circuit": (tariff(rates=[rate(circuit="hot water")]), "rates.1.circuit", "'general'"),
    "rate period": (tariff(rates=[rate(period="saver")]), "rates.1.period", "'solar_soak'"),
    "days": (tariff(rates=[rate(at(None, None, "monday"))]), WIN + "days", "'weekdays'"),
    "public_holidays": (
        tariff(rates=[rate(at(None, None, "weekdays", "yes"))]), WIN + "public_holidays",
        "'calendar'"),
    "demand unit": (
        tariff(demand_charges=[demand(PEAK, unit="MW")]), "demand_charges.1.unit", "'kVA'"),
    "measurement_method": (
        tariff(demand_charges=[demand(PEAK, measurement_method="avg")]),
        "demand_charges.1.measurement_method", "'30min_avg'"),
    "billed_peak": (
        tariff(demand_charges=[demand(PEAK, billed_peak="year")]),
        "demand_charges.1.billed_peak", "'month'"),
    "export_type": (exports(export("reward")), "exports.1.export_type", "'credit'"),
    "allowance per": (
        exports(export("charge", PEAK, allowance=FREE | {"per": "month"})),
        "exports.1.allowance.per", "'quarter'"),
    "allowance rollover": (
        exports(export("charge", PEAK, allowance=FREE | {"rollover": "yes"})),
        "exports.1.allowance.rollover", "'none'"),
    "a rate that is text": (tariff(rates=[rate(price="abc")]), "rates.1.rate", "number"),
    "a rate that is numeric text": (tariff(rates=[rate(price="0.1")]), "rates.1.rate", "number"),
    "a negative rate": (tariff(rates=[rate(price=-0.1)]), "rates.1.rate", "greater than"),
    "an infinite rate": (tariff(rates=[rate(price=float("inf"))]), "rates.1.rate", "finite"),
    "a rate that is not a number": (
        tariff(rates=[rate(price=float("nan"))]), "rates.1.rate", "finite"),
    "an empty time": (tariff(rates=[rate(at("16:00", ""))]), WIN + "end", "pattern"),
    "a time past midnight": (tariff(rates=[rate(at("16:00", "24:00"))]), WIN + "end", "pattern"),
    "an empty name": (tariff(name=""), "name", "empty"),
    "a null section": (tariff(rates=None), "rates", "array"),
    "a row that is not an object": (tariff(rates=["peak"]), "rates.1", "object"),
    "months that are not a list": (tariff(rates=[rate(at(None, None, months=7))]),
                                   WIN + "months", "array"),
    "no months": (tariff(rates=[rate(at(None, None, months=[]))]), WIN + "months", "at least 1"),
    "month 13": (tariff(rates=[rate(at(None, None, months=[13]))]), WIN + "months.1", "12"),
    "a month twice": (tariff(rates=[rate(at(None, None, months=[1, 1]))]), WIN + "months",
                      "twice"),
    "a date that is not one": (tariff(effective_from="2026-13-01"), "effective_from", "date"),
    "last_verified without an offset": (
        tariff(last_verified="2026-07-20T00:00:00"), "last_verified", "timezone"),
    # When a price applies.
    "start without end": (tariff(rates=[rate(at("16:00", None))]), WIN + "end", "start"),
    "end without start": (tariff(rates=[rate(at(None, "16:00"))]), WIN + "start", "end"),
    "start equal to end": (
        tariff(rates=[rate(at("00:00", "00:00"))]), WIN + "start", "All day"),
    "holidays when every day": (
        tariff(rates=[rate(at(None, None, "all", "excluded"))]), WIN + "public_holidays",
        "every day"),
    "no holidays on weekdays": (
        tariff(rates=[rate(at(None, None, "weekdays"))]), WIN + "public_holidays", "needs"),
    # One price for each circuit.
    "timed rates that overlap": (
        rates(rate(PEAK, "peak"), rate(at("20:00", "22:00"), "shoulder")), "rates.2", "overlaps"),
    "overlap after midnight": (
        rates(rate(NIGHT, "off_peak"), rate(at("06:00", "09:00"), "peak")), "rates.2", "overlaps"),
    "overlap in one month": (
        rates(rate(at("16:00", "21:00", months=[1, 2]), "peak"),
              rate(at("16:00", "21:00", months=[2, 3]), "shoulder")), "rates.2", "overlaps"),
    "overlap on a holiday only": (
        rates(rate(at("16:00", "21:00", "weekdays", "calendar"), "peak"),
              rate(at("16:00", "21:00", "weekends", "included"), "off_peak")),
        "rates.2", "overlaps"),
    "two all-day rates": (tariff(rates=[rate(), rate(period="peak")]), "rates.2", "overlaps"),
    "one block twice": (
        tariff(rates=[rate(block=block(0, None)), rate(block=block(0, None))]), "rates.2",
        "overlaps"),
    # The blocks at one time run from zero, each from where the last ends, and the last is open.
    "a gap between blocks": (
        tariff(rates=blocks((0, 60), (70, None))), "rates.2.block.from_kwh", "60"),
    "blocks that overlap": (
        tariff(rates=blocks((0, 60), (50, None))), "rates.2.block.from_kwh", "60"),
    "a gap, listed out of order": (
        tariff(rates=blocks((70, None), (0, 60))), "rates.1.block.from_kwh", "60"),
    "a first block not from zero": (
        tariff(rates=blocks((10, 60), (60, None))), "rates.1.block.from_kwh", "0"),
    "no open last block": (
        tariff(rates=blocks((0, 60), (60, 90))), "rates.2.block.to_kwh", "null"),
    "an open block that is not the last": (
        tariff(rates=blocks((0, None), (60, None))), "rates.1.block.to_kwh", "60"),
    "blocks counted over two periods": (
        tariff(rates=blocks((0, 60), (60, None, "quarter"))), "rates.2.block.per", "day"),
    "a block that ends where it starts": (
        tariff(rates=blocks((0, 60), (60, 60), (60, None))), "rates.2.block.to_kwh", "above"),
    "a block that ends before it starts": (
        tariff(rates=blocks((0, 60), (60, 50), (50, None))), "rates.2.block.to_kwh", "above"),
    "a block beside a rate with none": (
        tariff(rates=[*blocks((0, None)), rate()]), "rates.2", "overlaps"),
    "blocks that share only some hours": (
        rates(*blocks((0, 60), (60, None), window=PEAK, period="peak"),
              *blocks((0, 30), (30, None), window=at("20:00", "22:00"), period="shoulder")),
        "rates.3", "overlaps"),
    "a negative metering charge": (
        tariff(daily_metering_charge=-0.1), "daily_metering_charge", "greater than or equal to 0"),
    "a price that overlaps itself": (
        rates(rate([PEAK, at("20:00", "22:00")], "peak"), rate()), "rates.1.windows.2", "overlaps"),
    # Exports.
    "two credits at once": (
        exports(export("credit", PEAK), export("credit", at("20:00", "22:00"))), "exports.2",
        "overlaps"),
    "two charges at once": (
        exports(export("charge", PEAK), export("charge", at("20:00", "22:00"))), "exports.2",
        "overlaps"),
    "an all-day credit beside a charge": (
        exports(export("credit"), export("charge", PEAK)), "exports.1", "all day"),
    "an all-day charge beside a credit": (
        exports(export("credit", PEAK), export("charge")), "exports.2", "all day"),
    "an allowance on a credit": (
        exports(export("credit", PEAK, allowance=FREE)), "exports.1.allowance", "credit"),
    # Demand charges, as 0.14.0.
    "one charge with two rates": (
        tariff(tariff_type="demand", demand_charges=[
            demand(WEEKDAYS), demand(at("10:00", "14:00", "weekends", "included"), 6.0)]),
        "demand_charges.2", "one charge"),
    "one charge with two sets of months": (
        tariff(tariff_type="demand", demand_charges=[
            demand([at("16:00", "21:00", months=[1]), at("10:00", "14:00", months=[2])])]),
        "demand_charges.1.windows.2.months", "same months"),
    "an active demand charge": (
        tariff(tariff_type="demand", demand_charges=[demand(PEAK, active=True)]),
        "demand_charges.1.active", "null"),
    "two units": (
        tariff(tariff_type="demand", demand_charges=[
            demand(PEAK), demand(at("10:00", "14:00"), 2.0, "off_peak", unit="kVA")]),
        "demand_charges", "units"),
    "a minimum with a threshold": (
        tariff(tariff_type="demand", demand_charges=[demand(PEAK, above=8.5, minimum=60)]),
        "demand_charges.1.minimum", "above"),
    "a daily peak beside a monthly one": (
        tariff(tariff_type="demand", demand_charges=[
            demand(PEAK), demand(at("10:00", "14:00"), 0.3, "off_peak", billed_peak="day")]),
        "demand_charges", "billed_peak"),
    "a measured month not billed": (
        tariff(tariff_type="demand", demand_charges=[demand(PEAK, billed_months=[1, 2])]),
        "demand_charges.1.billed_months", "3, 4"),
    # The label follows the prices.
    "flat that is time of use": (
        tariff(rates=[rate(PEAK, "peak"), rate(ALL_DAY, "off_peak")]), "tariff_type", "'tou'"),
    "an undeclared distributor": (tariff(), "dnsp", "not declared"),
    "a last version that ends before it starts": (
        tariff(effective_to="2026-06-30"), "effective_to", "2026-07-01"),
    "a last version that ends the day it starts": (
        tariff(effective_to="2026-07-01"), "effective_to", "2026-07-01"),
}  # fmt: skip


@pytest.mark.parametrize(("seed", "field", "text"), REFUSED.values(), ids=REFUSED)
def test_refused(seed, field, text, request):
    other = [DNSP | {"code": "other"}]
    changes = {"dnsps": other} if "undeclared" in request.node.name else {}
    refused(errors(seed, **changes), field, text)


PEAK_RATE, OFF = rate(PEAK, "peak"), rate(ALL_DAY, "off_peak")
CL = rate(circuit="controlled_load")
TYPES = {
    "export": {"rates": [], "exports": [export("credit")]},
    "controlled_load": {"rates": [CL]},
    "demand": {"demand_charges": [demand(PEAK)]},
    "tou_demand": {"rates": [PEAK_RATE, OFF], "demand_charges": [demand(PEAK)]},
    "flat": {},
    "tou": {"rates": [PEAK_RATE, OFF]},
}


@pytest.mark.parametrize("given", TYPES)
@pytest.mark.parametrize("actual", TYPES)
def test_tariff_type_is_the_one_the_prices_give(actual, given):
    found = errors(tariff(**TYPES[actual], tariff_type=given))
    if given == actual:
        assert found == []
    else:
        refused(found, "tariff_type", f"'{actual}'")


def test_a_second_circuit_does_not_change_the_type():
    assert errors(tariff(rates=[rate(), CL])) == []
    assert errors(rates(PEAK_RATE, OFF, CL)) == []


NEXT = {"version": 2, "effective_from": "2027-07-01"}


def test_an_omitted_end_is_the_next_versions_start():
    assert errors(tariff(), tariff(**NEXT)) == []
    assert errors(tariff(effective_to="2027-07-01"), tariff(**NEXT)) == []


@pytest.mark.parametrize("end", ["2027-06-30", "2026-07-01", "2026-01-01"])
def test_a_version_that_does_not_meet_the_next_is_refused(end):
    refused(errors(tariff(effective_to=end), tariff(**NEXT)), "effective_to", "2026-07-01")


@pytest.mark.parametrize("numbers", [(2, 3), (1, 1), (1, 3), (2, 1)], ids=str)
def test_versions_count_from_1_in_date_order(numbers):
    first, second = numbers
    found = errors(tariff(version=first), tariff(**NEXT | {"version": second}))
    wrong = [(given, n) for n, given in enumerate(numbers, start=1) if given != n]
    assert [(e.field, e.message) for e in found] == [
        ("version", f"is {given}, and must be {n}: versions count from 1 by effective_from")
        for given, n in wrong
    ]


def test_the_order_of_versions_in_the_file_does_not_matter():
    assert errors(tariff(**NEXT), tariff()) == []


def test_the_last_of_two_versions_can_end():
    assert errors(tariff(), tariff(**NEXT, effective_to="2027-10-01")) == []


def test_two_versions_from_one_day_are_refused():
    refused(errors(tariff(), tariff()), "effective_from", "twice")


DNSP_REFUSED = {
    "unknown key": (DNSP | {"abn": "1"}, "abn"),
    "missing key": (without(DNSP, "name"), "name"),
    "empty name": (DNSP | {"name": ""}, "name"),
    "unknown state": (DNSP | {"state": "Qld"}, "state"),
    "unknown timezone": (DNSP | {"timezone": "Australia/Nowhere"}, "timezone"),
    "empty timezone": (DNSP | {"timezone": ""}, "timezone"),
    "a path as a timezone": (DNSP | {"timezone": "../etc"}, "timezone"),
}


@pytest.mark.parametrize(("dnsp", "field"), DNSP_REFUSED.values(), ids=DNSP_REFUSED)
def test_a_distributor_is_checked(dnsp, field):
    found = errors(dnsps=[dnsp])
    assert [(e.dnsp, e.code, e.field) for e in found] == [("acme", None, field)], found


def test_a_distributor_declared_twice_is_refused():
    assert [e.field for e in errors(dnsps=[DNSP, DNSP])] == ["code"]


@pytest.mark.parametrize(
    ("change", "field"),
    [({"tarifs": []}, "tarifs"), ({"tariffs": None}, "tariffs"), ({"tariffs": {}}, "tariffs"),
     ({"dnsps": None}, "dnsps"), ({"tariffs": ["T1"]}, "tariffs"), ({"dnsps": [1]}, "dnsps")],
)  # fmt: skip
def test_the_file_itself_is_checked(change, field):
    found = check_seed([seed_file()[0] | change])
    assert [(e.file, e.field) for e in found] == [("acme.json", field)], found


def test_a_wrong_tariff_does_not_hide_another():
    good, bad, last = tariff(code="A"), tariff(code="B", name=""), tariff(code="C", rates=None)
    assert [e.code for e in errors(good, bad, last)] == ["B", "C"]


def _folder(tmp_path, text: str):
    (tmp_path / "x.json").write_text(text, encoding="utf-8")
    return tmp_path


@pytest.mark.parametrize("text", ["{", "[]", '"x"', "null"])
def test_a_file_that_is_not_a_seed_is_reported(tmp_path, text):
    found = check_seed(load_seed_files(_folder(tmp_path, text)))
    assert [e.file for e in found] == ["x.json"]


def test_check_lists_every_error_and_fails(tmp_path, capsys):
    data = {"metadata": {}, "dnsps": [DNSP], "tariffs": [tariff(name=""), tariff(code="T2")]}
    assert main(["--check", "--seed-dir", str(_folder(tmp_path, json.dumps(data)))]) == 1
    out = capsys.readouterr().out
    assert "x.json: acme/T1 name: " in out
    assert "Seed check: 1 error" in out


def test_github_output_is_escaped(tmp_path, capsys, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    (tmp_path / "seed").mkdir()
    data = {"dnsps": [DNSP], "tariffs": [tariff(code="a|b\n::error::c", name="")]}
    folder = _folder(tmp_path / "seed", json.dumps(data))
    assert main(["--check", "--github", "--seed-dir", str(folder)]) == 1
    notes = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::")]
    assert len(notes) == 1
    assert notes[0].startswith("::error file=seed/x.json,title=acme/a|b%0A%3A%3Aerror%3A%3Ac::")
    assert "a\\|b ::error::c" in summary.read_text()


def test_the_real_seed_has_no_error():
    assert check_seed(load_seed_files()) == []
