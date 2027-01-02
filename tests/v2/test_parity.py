"""/api/v2 gives the prices and windows /api/v1 gives, for the 143 tariffs of 0.14.0 (#154).

The two read separate seeds through separate code. The file goes when v1 does.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.main import app
from app.v1.database import Base, get_db
from app.v1.routers import calculate as v1
from app.v1.services import tariff_service
from app.v2 import routes as v2
from seed.v1.build_db import load_seed_files, populate
from tests.v2.conftest import TODAY

PERIODS = {"saver": "solar_soak", "solar_sponge": "solar_soak", "controlled_load": "anytime"}
BLOCK_TARIFFS = {"endeavour/N90", "evoenergy/020", "evoenergy/030"}


def _instants() -> list[str]:
    """Each half hour of seven kinds of day, and both nights the clocks change."""
    days = ["2027-01-13", "2027-01-16", "2027-01-26", "2026-07-15", "2026-07-18", "2026-10-04",
            "2027-04-04"]  # fmt: skip
    return [
        (datetime.fromisoformat(day).replace(tzinfo=UTC) + timedelta(hours=-10, minutes=30 * n))
        .isoformat().replace("+00:00", "Z")
        for day in days for n in range(48)
    ]  # fmt: skip


INSTANTS = _instants()


@pytest.fixture(scope="module")
def v1_engine(tmp_path_factory):
    engine = create_engine(
        f"sqlite:///{tmp_path_factory.mktemp('v1') / 'v1.db'}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        populate(session, load_seed_files())
    return engine


@pytest.fixture
def both(client, v1_engine, monkeypatch) -> TestClient:
    sessions = sessionmaker(bind=v1_engine)

    def database():
        with sessions() as session:
            yield session

    monkeypatch.setattr(tariff_service, "_utcnow", lambda: TODAY)
    app.dependency_overrides[get_db] = database
    yield client
    del app.dependency_overrides[get_db]


SEEDED = [(t["dnsp"], t["code"]) for data in load_seed_files() for t in data["tariffs"]]


def _ask(client, url: str, status: int = 200):
    response = client.get(url)
    assert response.status_code == status, f"{url}: {response.text}"
    return response.json()


def _compare_moment(name: str, at: str, old: dict, new: dict) -> None:
    where = f"{name} at {at}"
    general = [r for r in new["rates"] if r["circuit"] == "general"] or new["rates"]
    if name in BLOCK_TARIFFS:
        assert old["period"] == "none", where
        assert [r["block"]["to_kwh"] is None for r in general] == [False, True], where
    elif old["period"] == "none":
        assert new["rates"] == [], where
    else:
        [rate] = general
        expected = (PERIODS.get(old["period"], old["period"]), old["rate"])
        assert (rate["period"], rate["rate"]) == expected, where

    found = {e["export_type"]: e for e in new["exports"]}
    export = old["export"] or {"credit_rate": None, "charge_rate": None}
    assert found.get("credit", {}).get("rate") == export["credit_rate"], where
    charge = found.get("charge", {})
    assert charge.get("rate") == export["charge_rate"], where
    if charge:
        free = charge["allowance"] or {"kwh": None, "per": None, "rollover": None}
        assert list(free.values()) == [
            export[f"free_threshold_{k}"] for k in ("kwh", "period", "rollover")
        ], where

    assert any(c["active"] for c in new["demand_charges"]) is old["in_demand_window"], where
    terms = ("period", "rate", "unit")
    assert sorted((*(c[t] for t in terms), c["peak_period"]) for c in old["demand_charges"]) == (
        sorted((*(c[t] for t in terms), c["billed_peak"]) for c in new["demand_charges"])
    ), where
    assert {(c["period"], c["rate"]) for c in old["demand_charges"] if c["active"]} == {
        (c["period"], c["rate"]) for c in new["demand_charges"] if c["active"]
    }, where


@pytest.mark.parametrize("part", range(8))
def test_prices_at_every_half_hour(real_store, v1_engine, part):
    """Asked of the endpoints' functions: over HTTP this takes minutes."""
    with Session(v1_engine) as session:
        for dnsp, code in SEEDED[part::8]:
            # Every fifth instant, starting at another for each tariff.
            for at in INSTANTS[SEEDED.index((dnsp, code)) % 5 :: 5]:
                old = v1.current_rate(dnsp, code, at, session).model_dump(mode="json")
                new = v2.get_applied_tariff(dnsp, code, at, real_store).model_dump(mode="json")
                _compare_moment(f"{dnsp}/{code}", at, old, new)


@pytest.mark.parametrize("start", ["2026-09-20", "2027-01-10", "2027-03-20"])
def test_demand_windows(both, start):
    first = datetime.fromisoformat(start).replace(tzinfo=UTC)
    period = f"start={start}T00:00:00Z&end={(first + timedelta(days=28)).date()}T00:00:00Z"
    compared = 0
    for dnsp, code in SEEDED:
        name = f"calculate/demand-windows?dnsp={dnsp}"
        old = _ask(both, f"/api/v1/{name}&tariff={code}&{period}")
        new = _ask(both, f"/api/v2/{name}&code={code}&{period}")
        charges: dict[tuple, list] = {}
        for found in new:
            charge = found["demand_charge"]
            key = (charge["period"], charge["rate"], str(charge["windows"][0]["months"]))
            charges.setdefault(key, []).append({k: found[k] for k in ("start", "end")})
        assert charges == {
            (c["period"], c["rate"], str(c["months"])): c["windows"] for c in old["charges"]
        }, f"{dnsp}/{code}"
        compared += len(new)
    assert compared > 800


def test_demand_cost(both):
    """In a month of the charge v1 prices, its highest of the whole year."""
    priced = 0
    for dnsp, code in SEEDED:
        query = f"dnsp={dnsp}&tariff={code}&peak_demand_kw=4.5"
        response = both.get(f"/api/v1/calculate/demand-surcharge?{query}")
        query = f"dnsp={dnsp}&code={code}&peak_demand=4.5"
        if response.status_code == 400:
            _ask(both, f"/api/v2/calculate/demand-cost?{query}", 400)
            continue
        old = response.json()
        charge = _ask(both, f"/api/v2/tariffs/{dnsp}/{code}")["demand_charges"][0]
        month = (charge["windows"][0]["months"] or [1])[0]
        day = f"{2026 if month > 6 else 2027}-{month:02}-13"
        new = _ask(both, f"/api/v2/calculate/demand-cost?{query}&date={day}")
        assert new["demand_charge"] == charge
        assert (charge["rate"], charge["unit"]) == (old["demand_rate"], old["demand_unit"])
        assert new["peak_demand"] == new["charged_demand"] == old["peak_demand_kw"]
        assert new["monthly_cost"] == old["monthly_demand_charge"]
        assert new["cost_per_kwh"] == old["surcharge_per_kwh"]
        assert new["window_hours_per_month"] == pytest.approx(old["demand_window_hours_per_month"])
        priced += 1
    demand = [t for data in load_seed_files() for t in data["tariffs"] if t["demand_charges"]]
    assert priced == len(demand)


def test_the_lists_hold_the_same_tariffs(both):
    for dnsp in {d for d, _ in SEEDED}:
        old, new = (_ask(both, f"/api/{v}/tariffs/{dnsp}") for v in ("v1", "v2"))
        codes = [t["code"] for t in old]
        assert [t["code"] for t in new if t["code"] in codes] == codes
