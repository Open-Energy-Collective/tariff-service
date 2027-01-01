"""v1 is frozen: its bodies are those of 0.14.0, recorded before its code and seed moved.

fixtures/bodies_0_14_0.json holds a digest of every answer for the 143 tariffs of 0.14.0, with
today fixed at RECORDED_ON. Record again only for a value corrected in both versions
(0.15.0: `source_url` of ausnet and sapn, #156):
RECORD_V1_BODIES=1 pytest tests/v1/test_frozen.py, then read the difference.
"""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.main import app
from app.v1.services import tariff_service

BODIES = Path(__file__).parent / "fixtures" / "bodies_0_14_0.json"
RECORDED_ON = datetime(2027, 1, 2, tzinfo=UTC)
# Weekday peak, middle of the day and night, a weekend, a holiday, winter, and a day before any
# version. The last has an offset of its own.
INSTANTS = (
    "2027-01-13T18:00:00", "2027-01-13T12:00:00", "2027-01-13T23:30:00", "2027-01-16T17:00:00",
    "2027-01-26T17:00:00", "2026-07-15T18:30:00", "2020-01-01T00:00:00",
    "2026-10-04T02:30:00%2B10:00",
)  # fmt: skip
RANGES = (
    ("2027-01-11T00:00:00%2B10:00", "2027-01-18T00:00:00%2B10:00"),
    ("2026-09-20T00:00:00%2B10:00", "2026-10-18T00:00:00%2B10:00"),
)
DNSPS = (
    "ausgrid", "ausnet", "citipower", "endeavour", "energex", "ergon", "essential", "evoenergy",
    "jemena", "powercor", "powerwater", "sapn", "united_energy",
)  # fmt: skip
ERRORS = (
    "/api/v1/nothing",
    "/api/v1/tariffs/nobody",
    "/api/v1/tariffs/energex/nothing",
    "/api/v1/calculate/current-rate",
    "/api/v1/calculate/current-rate?dnsp=energex&tariff=3900&datetime=yesterday",
    "/api/v1/calculate/demand-surcharge?dnsp=energex&tariff=3900&peak_demand_kw=lots",
    "/api/v1/calculate/demand-surcharge?dnsp=energex&tariff=8400&peak_demand_kw=4",
    "/api/v1/calculate/demand-windows?dnsp=energex&tariff=3900&start=2027-01-01&end=2027-01-02",
)


def _digest(client, urls: list[str]) -> str:
    digest = hashlib.sha256()
    for url in urls:
        response = client.get(url)
        digest.update(f"{url} {response.status_code}\n".encode() + response.content + b"\n")
    return digest.hexdigest()[:20]


def _answers(client, dnsp: str) -> dict[str, str]:
    codes = [t["code"] for t in client.get(f"/api/v1/tariffs/{dnsp}").json()]
    assert codes
    found = {f"{dnsp} list": _digest(client, [f"/api/v1/tariffs/{dnsp}"])}
    for code in codes:
        detail = f"/api/v1/tariffs/{dnsp}/{code}"
        query = f"dnsp={dnsp}&tariff={code}"
        calculate = "/api/v1/calculate"
        for name, urls in {
            "detail": [detail, f"{detail}/history"],
            "current-rate": [f"{calculate}/current-rate?{query}&datetime={at}" for at in INSTANTS],
            "demand-surcharge": [f"{calculate}/demand-surcharge?{query}&peak_demand_kw=4.5"],
            "demand-windows": [
                f"{calculate}/demand-windows?{query}&start={start}&end={end}"
                for start, end in RANGES
            ],
        }.items():
            found[f"{dnsp}/{code} {name}"] = _digest(client, urls)
    return found


def _check(name: str, found: dict[str, str]) -> None:
    recorded = json.loads(BODIES.read_text()) if BODIES.exists() else {}
    if os.environ.get("RECORD_V1_BODIES"):
        recorded[name] = found
        BODIES.write_text(json.dumps(recorded, indent=1, sort_keys=True) + "\n")
    assert found == recorded[name]


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(tariff_service, "_utcnow", lambda: RECORDED_ON)


@pytest.mark.parametrize("dnsp", DNSPS)
def test_bodies_are_those_of_0_14_0(seed_client, dnsp):
    _check(dnsp, _answers(seed_client, dnsp))


def test_other_bodies_are_those_of_0_14_0(seed_client):
    urls = ["/api/v1/dnsps", "/api/v1/docs/demand-methodology", *ERRORS]
    _check("other", {url: _digest(seed_client, [url]) for url in urls})


def test_every_tariff_of_0_14_0_is_recorded():
    recorded = json.loads(BODIES.read_text())
    tariffs = {key.split()[0] for d in DNSPS for key in recorded[d] if "/" in key}
    assert len(tariffs) == 143


def test_the_rate_limit_body_is_that_of_0_14_0(seed_client):
    app.state.limiter.reset()
    app.state.limiter.enabled = True
    for _ in range(20):
        assert seed_client.get("/api/v1/tariffs/energex").status_code == 200
    response = seed_client.get("/api/v1/tariffs/energex")
    app.state.limiter.reset()
    assert response.status_code == 429
    assert response.json() == {"error": "Rate limit exceeded: 20 per 1 minute"}
