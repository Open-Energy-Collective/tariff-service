"""Endeavour N61 and AusNet NEE19 and NAST17, which only the v2 shape can hold (#147).

Checked against knowledge/documents/endeavour-energy/2026-10-21-network-price-list-2026-27.md
(sections 4.1.1, 6.1 and 6.2, and the NUOS table) and
knowledge/documents/ausnet/2026-12-24-network-tariff-schedule-2026-27.md (sheet Network 2026-27).
"""

import pytest

from tests.v2.test_routes import CALCULATE, CONTRACT, current, get

DETAIL = CONTRACT["paths"]["/api/v2/tariffs/{dnsp}/{code}"]["get"]
MOMENT = CONTRACT["paths"][f"{CALCULATE}/current-rate"]["get"]


def _examples(operation: dict) -> dict:
    return operation["responses"]["200"]["content"]["application/json"]["examples"]


@pytest.mark.parametrize("example", _examples(DETAIL))
def test_the_contracts_tariffs_are_the_live_ones(client, example):
    expected = _examples(DETAIL)[example]["value"]
    assert get(client, f"/api/v2/tariffs/{expected['dnsp']}/{expected['code']}") == expected


def test_the_contracts_distributors_are_the_live_ones(client):
    live = get(client, "/api/v2/dnsps")
    expected = _examples(CONTRACT["paths"]["/api/v2/dnsps"]["get"])["two"]["value"]
    assert [d for d in live if d["code"] in {e["code"] for e in expected}] == expected


@pytest.mark.parametrize("example", _examples(MOMENT))
def test_the_contracts_moments_are_the_live_ones(client, example):
    expected = _examples(MOMENT)[example]["value"]
    found = current(client, expected["dnsp"], expected["tariff"], expected["datetime"])
    assert found == expected


def test_the_newest_version_of_the_history_example_is_the_live_one(client):
    history = CONTRACT["paths"]["/api/v2/tariffs/{dnsp}/{code}/history"]["get"]
    newest = _examples(history)["two_versions"]["value"][0]
    assert get(client, "/api/v2/tariffs/ausnet/NEE11/history") == [newest]


@pytest.mark.parametrize(
    ("when", "kind", "rate"),
    [
        ("2027-01-13T17:00:00+11:00", "credit", 0.11713),  # a Wednesday in the high season
        ("2027-07-14T17:00:00+10:00", "credit", 0.0347),  # a Wednesday in the low season
        ("2027-01-26T17:00:00+11:00", None, None),  # Australia Day
        ("2027-01-16T17:00:00+11:00", None, None),  # a Saturday
        ("2027-01-16T12:00:00+11:00", "charge", 0.0186),  # a Saturday at noon
        ("2027-01-26T12:00:00+11:00", "charge", 0.0186),
        ("2027-01-13T14:00:00+11:00", None, None),
    ],
)
def test_endeavour_n61(client, when, kind, rate):
    found = current(client, "endeavour", "N61", when)
    assert (found["rates"], found["demand_charges"]) == ([], [])
    assert [(e["kind"], e["rate"]) for e in found["exports"]] == ([(kind, rate)] if kind else [])
    for export in found["exports"]:
        free = {"kwh": 730, "per": "quarter", "rollover": "none"} if kind == "charge" else None
        assert export["allowance"] == free


@pytest.mark.parametrize(
    ("code", "hour", "period", "rate"),
    [("NEE19", 3, "anytime", 0.1343), ("NEE19", 18, "anytime", 0.1343),
     ("NAST17", 12, "solar_soak", 0.01), ("NAST17", 18, "peak", 0.26956),
     ("NAST17", 23, "off_peak", 0.0533)],
)  # fmt: skip
def test_ausnet_prices_two_circuits(client, code, hour, period, rate):
    found = current(client, "ausnet", code, f"2027-01-13T{hour:02}:00:00")["rates"]
    assert [(r["circuit"], r["period"], r["rate"]) for r in found] == [
        ("general", period, rate), ("controlled_load", "anytime", 0.049),
    ]  # fmt: skip


@pytest.mark.parametrize("name", ["endeavour/N61", "ausnet/NEE19", "ausnet/NAST17"])
def test_they_are_not_on_v1(client, name):
    assert client.get(f"/api/v2/tariffs/{name}").status_code == 200
    from seed.v1.build_db import load_seed_files

    assert name not in {f"{t['dnsp']}/{t['code']}" for d in load_seed_files() for t in d["tariffs"]}
