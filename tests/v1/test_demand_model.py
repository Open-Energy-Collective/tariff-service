"""The demand charge model, time basis and expected price end date (#31, #56, #61).

The 0.8.0 fixture holds every tariff's `demand` object and the methodology response, captured
before the model changed. The AusNet off-season rate is from
knowledge/documents/ausnet/2026-10-21-network-tariff-schedule-2026-27.md (structure 15).
"""

import copy
import json
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.v1.database import Base, get_db
from app.v1.models.tariff import Dnsp, Tariff, TariffDemandCharge, TariffExport, TariffRate
from app.v1.routers.docs import described_tariff, measurement_explanation, season_explanation
from seed.v1.build_db import (
    MEASUREMENT_METHODS,
    load_seed_files,
    populate,
    validate_tariff_fields,
)

FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "demand_0_8_0.json").read_text(encoding="utf-8")
)


def seeded(session: Session, dnsp: str, code: str) -> Tariff:
    return session.execute(
        select(Tariff).join(Dnsp).where(Dnsp.code == dnsp, Tariff.code == code)
    ).scalar_one()


def test_demand_object_matches_0_8_0_for_every_tariff(seed_client):
    """0.9.0 adds `unit` to `demand` (#71); every 0.8.0 field is unchanged.

    Exceptions from 0.12.0 (#70): Jemena A230 serves `30min_max`, was `rolling_12month_max`,
    and SAPN LBAD serves `daily_window_avg`, was `30min_max`.
    """
    assert len(FIXTURE["demand"]) == 102
    for key, expected in FIXTURE["demand"].items():
        demand = seed_client.get(f"/api/v1/tariffs/{key}").json()["demand"]
        if expected is None:
            assert demand is None, key
            continue
        assert demand["unit"] in ("kW", "kVA"), key
        if key == "sapn/LBAD":
            expected = {**expected, "measurement_method": "daily_window_avg"}
        if key == "jemena/A230":
            expected = {**expected, "measurement_method": "30min_max"}
        assert {k: v for k, v in demand.items() if k != "unit"} == expected, key


def test_demand_methodology_matches_0_8_0(seed_client):
    """0.9.0 sets `rate_unit` from the tariff's demand unit (#71); the rest is unchanged.

    Exceptions from 0.11.0 (#76): `tariff_code` and `rate_units` are new and skipped; the
    `sapn` entry is skipped, since it now describes LBAD (covered by
    test_methodology_names_the_described_tariff); the `ausgrid` `calculation_example` is
    skipped, since it now describes EA111. From 0.12.0 (#70) the `jemena` entry, which
    describes A230, serves `30min_max`, was `rolling_12month_max`, and so has that method's
    `measurement_explanation` for a rolling 12-month peak, was null. From 0.14.0 (#100) the
    description covers a rolling 12-month peak, and the `ausnet` entry explains
    `monthly_peak`, was null. The `ergon` entry is new (#106) and skipped. From 0.15.0 (#156) the
    `ausnet` `source_url` opens the price list, was a link to the home page.
    """
    body = seed_client.get("/api/v1/docs/demand-methodology").json()
    body["dnsps"] = [d for d in body["dnsps"] if d["dnsp_code"] != "ergon"]
    expected = FIXTURE["methodology"]
    assert {k: v for k, v in body.items() if k not in ("dnsps", "description")} == {
        k: v for k, v in expected.items() if k not in ("dnsps", "description")
    }
    assert body["description"] == expected["description"].replace(
        "measured in kW", "measured in kW or kVA, as each tariff states"
    ).replace(
        "reducing peak usage — the single highest draw during the billing period determines "
        "the charge.",
        "reducing peak usage. The highest demand in the period each tariff measures, the "
        "billing month or the last 12 months, determines the charge.",
    )
    assert len(body["dnsps"]) == len(expected["dnsps"])
    for got, want in zip(body["dnsps"], expected["dnsps"], strict=True):
        if got["dnsp_code"] == "sapn":
            continue
        assert got["rate_unit"] in ("$/kW/month", "$/kVA/month"), got["dnsp_code"]
        skip = ("rate_unit", "measurement_explanation", "window", "tariff_code", "rate_units")
        if got["dnsp_code"] == "ausgrid":
            skip += ("calculation_example",)
        if got["dnsp_code"] == "jemena":
            want = {
                **want,
                "measurement_method": "30min_max",
                "measurement_explanation": ROLLING_30MIN_MAX,
            }
        if got["dnsp_code"] == "ausnet":
            assert "Network%20Tariff%20Schedule%202026-27" in got["source_url"]
            want = {**want, "source_url": got["source_url"]}
        assert {k: v for k, v in got.items() if k not in skip} == {
            k: v for k, v in want.items() if k not in skip
        }
        if got["dnsp_code"] == "ausnet":
            want = {**want, "measurement_explanation": MONTHLY_PEAK}
        text = want["measurement_explanation"]
        if got["rate_unit"] == "$/kVA/month" and text is not None:
            text = text.replace("power draw (kW)", "apparent power (kVA)")
        assert got["measurement_explanation"] == text, got["dnsp_code"]
        window = want["window"]
        if got["dnsp_code"] == "evoenergy":
            window = window.replace("(local time)", "(AEST, standard time)")
        assert got["window"] == window, got["dnsp_code"]


def test_methodology_window_names_the_tariff_time_basis(seed_client):
    """A standard-time tariff says so; a local-time tariff keeps "(local time)" (#68)."""
    by_code = {
        d["dnsp_code"]: d
        for d in seed_client.get("/api/v1/docs/demand-methodology").json()["dnsps"]
    }
    assert by_code["evoenergy"]["window"].endswith("(AEST, standard time)")
    for code in ("energex", "ausgrid"):
        assert by_code[code]["window"].endswith("(local time)"), code


def _charge(rate: float, start: str) -> TariffDemandCharge:
    return TariffDemandCharge(
        period="peak",
        rate=rate,
        unit="kW",
        start=start,
        end="21:00",
        days="all",
        measurement_method="30min_max",
        peak_period="month",
    )


def test_demand_object_is_highest_rate_charge_tie_to_earliest_start():
    low = _charge(2.0, "07:00")
    high_late = _charge(9.0, "17:00")
    high_early = _charge(9.0, "15:00")
    # Distinct periods: rows sharing period and months are one charge (#70).
    low.period, high_late.period, high_early.period = "off_peak", "shoulder", "peak"
    assert Tariff(demand_charges=[low, high_late, high_early]).demand is high_early
    assert Tariff(demand_charges=[]).demand is None


def test_nasn12_has_both_seasons(seed_session):
    charges = {
        tuple(sorted(json.loads(c.months))): c
        for c in seeded(seed_session, "ausnet", "NASN12").demand_charges
    }
    assert set(charges) == {(1, 2, 3, 12), (4, 5, 6, 7, 8, 9, 10, 11)}
    assert charges[(1, 2, 3, 12)].rate == 11.473
    off_season = charges[(4, 5, 6, 7, 8, 9, 10, 11)]
    assert off_season.rate == 2.862
    assert (off_season.start, off_season.end, off_season.days) == ("15:00", "21:00", "weekdays")
    assert (off_season.unit, off_season.peak_period) == ("kW", "month")


def test_standard_time_tariffs(seed_session):
    # Jemena A180, SAPN BSR, CL and OPCL (ACST) and every Evoenergy tariff state standard
    # time (#68).
    tariffs = seed_session.execute(select(Tariff).join(Dnsp)).scalars().all()
    standard = sorted((t.dnsp.code, t.code) for t in tariffs if t.time_basis == "standard")
    assert standard == [
        ("evoenergy", "010"),
        ("evoenergy", "015"),
        ("evoenergy", "017"),
        ("evoenergy", "020"),
        ("evoenergy", "023"),
        ("evoenergy", "025"),
        ("evoenergy", "030"),
        ("evoenergy", "060"),
        ("evoenergy", "065"),
        ("evoenergy", "070"),
        ("evoenergy", "090"),
        ("evoenergy", "101"),
        ("jemena", "A180"),
        ("sapn", "BSR"),
        ("sapn", "CL"),
        ("sapn", "OPCL"),
    ]
    assert {t.time_basis for t in tariffs} == {"local", "standard"}


def test_prices_expected_until_on_every_last_version(seed_session):
    tariffs = seed_session.execute(select(Tariff)).scalars().all()
    last: dict[tuple[int, str], Tariff] = {}
    for tariff in sorted(tariffs, key=lambda t: t.effective_from):
        last[(tariff.dnsp_id, tariff.code)] = tariff
    assert len(last) == 143
    assert {t.prices_expected_until for t in last.values()} == {"2027-07-01"}


def test_demand_charge_period_follows_the_window(seed_session):
    charges = seed_session.execute(select(TariffDemandCharge)).scalars().all()
    assert charges
    for charge in charges:
        if charge.start == charge.end and charge.days == "all":
            assert charge.period == "anytime"
        else:
            assert charge.period in ("peak", "shoulder", "off_peak")


@pytest.mark.parametrize(
    ("dnsp", "code", "expected"),
    [("ausgrid", "EA302", "excluded"), ("powerwater", "T5", "included"), ("sapn", "RTOU", None)],
)
def test_public_holidays_on_weekday_windows(seed_session, dnsp, code, expected):
    tariff = seeded(seed_session, dnsp, code)
    rows = [*tariff.rates, *tariff.demand_charges]
    weekday = [r for r in rows if r.days == "weekdays"]
    assert all(r.days != "all" or r.public_holidays is None for r in rows)
    if expected is None:
        assert all(r.public_holidays == "included" for r in weekday)
    else:
        assert weekday and {r.public_holidays for r in weekday} == {expected}


@pytest.mark.parametrize(
    ("dnsp", "code", "rollover"),
    [
        ("sapn", "RSR", "billing_period"),
        ("sapn", "SBTOU", "billing_period_like_days"),
        ("ausnet", "RCER11", "none"),
    ],
)
def test_export_free_threshold_fields(seed_session, dnsp, code, rollover):
    (export,) = seeded(seed_session, dnsp, code).exports
    assert (export.free_threshold_period, export.free_threshold_rollover) == ("day", rollover)


def test_export_with_no_threshold_has_no_threshold_fields(seed_session):
    (export,) = seeded(seed_session, "jemena", "A10E").exports
    assert (export.free_threshold_period, export.free_threshold_rollover) == (None, None)


VALID_SEED = {
    "dnsps": [{"code": "x", "name": "X", "state": "QLD", "timezone": "Australia/Brisbane"}],
    "tariffs": [
        {
            "dnsp": "x",
            "code": "T",
            "name": "T",
            "tariff_type": "tou_demand",
            "tariff_class": "residential",
            "effective_from": "2026-07-01",
            "time_basis": "local",
            "prices_expected_until": "2027-07-01",
            "rates": [
                {
                    "period_name": "peak",
                    "rate": 0.1,
                    "start_time": "16:00",
                    "end_time": "21:00",
                    "days": "weekdays",
                    "public_holidays": "excluded",
                }
            ],
            "demand_charges": [
                {
                    "period": "peak",
                    "rate": 5.0,
                    "unit": "kW",
                    "start": "16:00",
                    "end": "21:00",
                    "days": "weekdays",
                    "public_holidays": "excluded",
                    "months": None,
                    "measurement_method": "30min_avg",
                    "peak_period": "month",
                }
            ],
            "exports": [
                {
                    "charge_rate": 0.01,
                    "free_threshold_kwh": 1.0,
                    "free_threshold_period": "day",
                    "free_threshold_rollover": "none",
                    "days": "all",
                }
            ],
        }
    ],
}


def _without(section: str, field: str):
    def mutate(tariff: dict) -> None:
        del tariff[section][0][field]

    return mutate


def _set(section: str, field: str, value: str):
    def mutate(tariff: dict) -> None:
        tariff[section][0][field] = value

    return mutate


def _no_time_basis(tariff: dict) -> None:
    del tariff["time_basis"]


def _mixed_units(tariff: dict) -> None:
    tariff["demand_charges"].append({**tariff["demand_charges"][0], "unit": "kVA"})


REJECTED = [
    (_no_time_basis, "time_basis"),
    (_without("rates", "public_holidays"), "public_holidays"),
    (_without("demand_charges", "public_holidays"), "public_holidays"),
    (_set("rates", "days", "fortnightly"), "fortnightly"),
    (_set("demand_charges", "days", "fortnightly"), "fortnightly"),
    (_set("exports", "days", "fortnightly"), "fortnightly"),
    (_mixed_units, "kVA"),
    (_without("exports", "free_threshold_period"), "free_threshold_period"),
]


def _seed(mutation=None) -> dict:
    seed = copy.deepcopy(VALID_SEED)
    if mutation:
        mutation(seed["tariffs"][0])
    return seed


def test_seed_load_accepts_a_valid_seed():
    validate_tariff_fields([_seed()])


@pytest.mark.parametrize(("mutation", "message"), REJECTED)
def test_seed_load_rejects(mutation, message):
    with pytest.raises(ValueError, match=f"x/T.*{message}"):
        validate_tariff_fields([_seed(mutation)])


@pytest.mark.parametrize(("mutation", "message"), REJECTED)
def test_populate_applies_the_field_checks(mutation, message):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session, pytest.raises(ValueError, match=f"x/T.*{message}"):
        populate(session, [_seed(mutation)])


def test_new_columns_exist():
    assert {"public_holidays"} <= set(TariffRate.__table__.columns.keys())
    assert {
        "public_holidays", "free_threshold_period", "free_threshold_rollover",
        "charge_season_months",
    } <= set(
        TariffExport.__table__.columns.keys()
    )


# ── Demand unit on the compatibility outputs (#71) ──
# Essential BLND1AR is priced per kVA, Energex 7200 per kW, Energex 8400 has no demand charge
# (seed/essential.json, seed/energex.json; checked against knowledge/documents/essential/ and
# knowledge/documents/energex/ under #62).

UNIT_CASES = [
    ("essential", "BLND1AR", "kVA", 5.1925, 25.96),
    ("energex", "7200", "kW", 15.459, 77.30),
]


@pytest.mark.parametrize(("dnsp", "code", "unit", "rate", "monthly"), UNIT_CASES)
def test_demand_object_states_its_charge_unit(seed_client, dnsp, code, unit, rate, monthly):
    body = seed_client.get(f"/api/v1/tariffs/{dnsp}/{code}").json()
    assert body["demand"]["rate"] == rate
    assert body["demand"]["unit"] == unit
    assert body["demand_charges"][0]["unit"] == unit


@pytest.mark.parametrize(("dnsp", "code", "unit", "rate", "monthly"), UNIT_CASES)
def test_demand_surcharge_states_the_unit_of_its_rate(
    seed_client, dnsp, code, unit, rate, monthly
):
    response = seed_client.get(
        "/api/v1/calculate/demand-surcharge",
        params={"dnsp": dnsp, "tariff": code, "peak_demand_kw": 5},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["demand_rate"] == rate
    assert data["monthly_demand_charge"] == monthly
    assert data["demand_unit"] == unit
    assert data["unit"] == "$/kWh"


def test_methodology_rate_unit_follows_the_tariff(seed_client):
    """Essential's demand tariffs are all per kVA; Jemena's are all per kW."""
    dnsps = {
        d["dnsp_code"]: d
        for d in seed_client.get("/api/v1/docs/demand-methodology").json()["dnsps"]
    }
    assert dnsps["essential"]["rate_unit"] == "$/kVA/month"
    assert dnsps["jemena"]["rate_unit"] == "$/kW/month"


def test_methodology_rate_unit_matches_its_tariffs_demand_unit(seed_client):
    """Each DNSP's rate_unit is the unit of the tariff whose source_url it reports."""
    for d in seed_client.get("/api/v1/docs/demand-methodology").json()["dnsps"]:
        if not d["has_demand_tariffs"]:
            continue
        unit = d["rate_unit"].split("/")[1]
        dnsp = d["dnsp_code"]
        codes = [t["code"] for t in seed_client.get(f"/api/v1/tariffs/{dnsp}").json()]
        units = {
            c["unit"]
            for code in codes
            for c in seed_client.get(f"/api/v1/tariffs/{dnsp}/{code}").json()["demand_charges"]
        }
        assert unit in units, dnsp


def test_no_demand_charge_has_no_demand_unit(seed_client):
    """With no demand charge, `demand` is null, so no unit is stated; the surcharge is a 400."""
    body = seed_client.get("/api/v1/tariffs/energex/8400").json()
    assert body["demand"] is None
    assert body["demand_charges"] == []
    response = seed_client.get(
        "/api/v1/calculate/demand-surcharge",
        params={"dnsp": "energex", "tariff": "8400", "peak_demand_kw": 5},
    )
    assert response.status_code == 400


def test_methodology_without_demand_tariffs_keeps_the_0_8_0_rate_unit(seed_client):
    """Additive only (#71): a DNSP with no demand tariff keeps its 0.8.0 rate_unit."""
    for d in seed_client.get("/api/v1/docs/demand-methodology").json()["dnsps"]:
        if not d["has_demand_tariffs"]:
            assert d["rate_unit"] == "$/kW/month", d["dnsp_code"]


def test_methodology_explanation_names_kva_for_a_kva_entry(seed_client):
    """Essential is per kVA (#77): its explanation names kVA, not kW."""
    dnsps = {
        d["dnsp_code"]: d
        for d in seed_client.get("/api/v1/docs/demand-methodology").json()["dnsps"]
    }
    text = dnsps["essential"]["measurement_explanation"]
    assert dnsps["essential"]["rate_unit"] == "$/kVA/month"
    assert "maximum apparent power (kVA)" in text
    assert "kW" not in text


def test_methodology_explanation_is_unchanged_for_a_kw_entry(seed_client):
    """Energex is per kW (#77): its explanation keeps the 0.8.0 text."""
    dnsps = {
        d["dnsp_code"]: d
        for d in seed_client.get("/api/v1/docs/demand-methodology").json()["dnsps"]
    }
    assert dnsps["energex"]["rate_unit"] == "$/kW/month"
    assert dnsps["energex"]["measurement_explanation"] == (
        "The average power draw (kW) over the highest 30-minute interval within "
        "the demand window during the billing month. Your meter records consumption "
        "in 30-minute blocks; the block with the highest average is your peak demand "
        "for that month."
    )


MONTHLY_PEAK = (
    "The highest power draw (kW) recorded within the demand window during the billing month."
)


ROLLING_30MIN_MAX = (
    "The maximum power draw (kW) recorded in any 30-minute interval within "
    "the demand window over the last 12 months. The chargeable value is the highest "
    "30-minute reading in those 12 months, not only in the billing month."
)


ROLLING_DAILY_WINDOW_AVG_KVA = (
    "The average apparent power (kVA) over the demand window on each day. The "
    "measured peak is the highest daily value over the last 12 months, not only in "
    "the billing month."
)


@pytest.mark.parametrize(
    ("dnsp", "want"),
    [("jemena", ROLLING_30MIN_MAX), ("sapn", ROLLING_DAILY_WINDOW_AVG_KVA)],
)
def test_methodology_explanation_states_the_rolling_12_months(seed_client, dnsp, want):
    """Jemena A230 and SAPN LBAD charge the highest of the last 12 months (#70)."""
    entry = _methodology(seed_client)[dnsp]
    assert entry["measurement_explanation"] == want
    assert "during the billing month" not in entry["measurement_explanation"]


def test_daily_window_avg_explanation_for_a_monthly_peak():
    assert measurement_explanation("daily_window_avg", "kW", "month") == (
        "The average power draw (kW) over the demand window on each day. The measured "
        "peak is the highest daily value during the billing month."
    )


@pytest.mark.parametrize("method", MEASUREMENT_METHODS)
def test_measurement_explanation_reads_the_peak_period(method):
    monthly = measurement_explanation(method, "kW", "month")
    rolling = measurement_explanation(method, "kW", "rolling_12_months")
    assert "during the billing month" in monthly
    assert "over the last 12 months" in rolling
    assert "during the billing month" not in rolling


def test_methodology_separates_measured_months_from_billed_months(seed_client):
    """#100: SAPN LBAD's peak is measured in November to March and billed all year."""
    assert _methodology(seed_client)["sapn"]["seasonal_applicability"] == (
        "Peak measured in months: [11, 12, 1, 2, 3]. Billed every month."
    )


def test_season_text_for_a_charge_billed_in_some_months():
    assert season_explanation("[1, 2]", "[1, 2, 3]") == (
        "Peak measured in months: [1, 2]. Billed in months: [1, 2, 3]."
    )
    assert season_explanation("[1, 2]", "[2, 1]") == "Applies in months: [1, 2]"
    assert season_explanation("[1, 2]", None) == "Applies in months: [1, 2]"


def test_methodology_description_states_both_units(seed_client):
    description = seed_client.get("/api/v1/docs/demand-methodology").json()["description"]
    assert "kW or kVA" in description


# ── Methodology names its tariff and lists rate units (#76) ──


def _methodology(client) -> dict[str, dict]:
    return {
        d["dnsp_code"]: d
        for d in client.get("/api/v1/docs/demand-methodology").json()["dnsps"]
    }


def test_methodology_names_the_described_tariff(seed_client):
    by = _methodology(seed_client)
    assert by["sapn"]["tariff_code"] == "LBAD"
    assert by["ausgrid"]["tariff_code"] == "EA111"
    assert by["citipower"]["tariff_code"] is None and by["citipower"]["rate_units"] is None
    assert by["citipower"]["has_demand_tariffs"] is False
    for dnsp, entry in by.items():
        if entry["tariff_code"] is None:
            continue
        demand = seed_client.get(f"/api/v1/tariffs/{dnsp}/{entry['tariff_code']}").json()[
            "demand"
        ]
        assert entry["rate_unit"] == f"$/{demand['unit']}/month", dnsp
        assert entry["window"].startswith(
            f"{demand['window_start']} to {demand['window_end']} ("
        ), dnsp
        days = (
            "All days (including weekends)"
            if demand["days"] == "all"
            else "Weekdays only (Monday to Friday)"
        )
        assert entry["days"] == days, dnsp
        assert entry["measurement_method"] == demand["measurement_method"], dnsp


def test_methodology_example_uses_the_described_tariff(seed_client):
    """A worked example names its entry's tariff and that tariff's seeded demand rate."""
    examples = {
        dnsp: entry
        for dnsp, entry in _methodology(seed_client).items()
        if entry["calculation_example"] is not None
    }
    assert examples
    for dnsp, entry in examples.items():
        code = entry["tariff_code"]
        rate = seed_client.get(f"/api/v1/tariffs/{dnsp}/{code}").json()["demand"]["rate"]
        # At least two decimals, and every decimal the seeded rate has.
        written = max(f"{rate:.2f}", str(rate), key=len)
        assert code in entry["calculation_example"], dnsp
        assert f"${written}" in entry["calculation_example"], dnsp


def test_methodology_lists_every_unit_the_dnsp_prices_demand_in(seed_client):
    by = _methodology(seed_client)
    for dnsp in ("ausgrid", "endeavour", "energex", "evoenergy"):
        assert by[dnsp]["rate_units"] == ["$/kVA/month", "$/kW/month"], dnsp
    assert by["essential"]["rate_units"] == ["$/kVA/month"]
    assert by["jemena"]["rate_units"] == ["$/kW/month"]


def _demand_tariff(
    code: str, tariff_class: str = "residential", closed: bool = False
) -> Tariff:
    return Tariff(
        code=code,
        tariff_class=tariff_class,
        closed_to_new_customers=closed,
        demand_charges=[_charge(5.0, "15:00")],
    )


def test_described_tariff_order():
    business_a = _demand_tariff("A", "business")
    residential_b = _demand_tariff("B")
    assert described_tariff([business_a, residential_b]) is residential_b

    closed_a = _demand_tariff("A", closed=True)
    open_c = _demand_tariff("C")
    assert described_tariff([closed_a, open_c]) is open_c

    open_business_b = _demand_tariff("B", "business")
    assert described_tariff([closed_a, open_business_b]) is closed_a

    business_z = _demand_tariff("Z", "business")
    business_m = _demand_tariff("M", "large")
    assert described_tariff([business_z, business_m]) is business_m

    no_demand = Tariff(code="0", tariff_class="residential", closed_to_new_customers=False)
    assert described_tariff([no_demand, business_z]) is business_z
    assert described_tariff([no_demand]) is None
    assert described_tariff([]) is None


@contextmanager
def _client_over(seed_files: list[dict]) -> Iterator[TestClient]:
    """A TestClient whose API reads a database built from `seed_files`."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        populate(session, seed_files)
    make_session = sessionmaker(bind=engine)

    def _db():
        db = make_session()
        try:
            yield db
        finally:
            db.close()

    previous = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _db
    app.state.limiter.enabled = False
    try:
        with TestClient(app) as c:
            yield c
    finally:
        app.state.limiter.enabled = True
        if previous is None:
            del app.dependency_overrides[get_db]
        else:
            app.dependency_overrides[get_db] = previous


def test_methodology_ignores_seed_order(seed_client):
    want = seed_client.get("/api/v1/docs/demand-methodology").json()
    seed_files = load_seed_files()
    for data in seed_files:
        data["tariffs"].reverse()
    with _client_over(seed_files) as client:
        assert client.get("/api/v1/docs/demand-methodology").json() == want


def test_methodology_skips_a_version_not_in_effect(seed_client):
    """A future-dated kVA tariff (Review Focus 3) is neither described nor in rate_units.

    Jemena prices demand only in kW today, and its described tariff A230 is business, so a
    residential A000 read from a version not in effect would change both fields.
    """
    want = _methodology(seed_client)["jemena"]
    assert want["rate_units"] == ["$/kW/month"]
    seed_files = load_seed_files()
    jemena = next(f for f in seed_files if any(t["dnsp"] == "jemena" for t in f["tariffs"]))
    a230 = next(t for t in jemena["tariffs"] if t["code"] == "A230")
    future = copy.deepcopy(a230)
    next_year = date.today() + timedelta(days=365)
    future.update(
        code="A000",
        tariff_class="residential",
        effective_from=next_year.isoformat(),
        effective_to=None,
        prices_expected_until=(next_year + timedelta(days=365)).isoformat(),
    )
    future["demand_charges"] = [{**a230["demand_charges"][0], "unit": "kVA"}]
    jemena["tariffs"].append(future)
    with _client_over(seed_files) as client:
        got = _methodology(client)["jemena"]
        assert got["tariff_code"] == want["tariff_code"]
        assert got["rate_units"] == ["$/kW/month"]


# ── Export charge season (#81) ──

CER_EXPORT_MONTHS = [1, 2, 3, 4, 5, 9, 10, 11, 12]


@pytest.mark.parametrize("months", [CER_EXPORT_MONTHS, None])
def test_export_charge_season_round_trips(months):
    from app.v1.routers.tariffs import _build_detail_response

    def seasonal(tariff):
        tariff["exports"][0]["charge_season_months"] = months

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        populate(session, [_seed(seasonal)])
        session.commit()
        tariff = session.execute(select(Tariff)).scalars().one()
        (export,) = _build_detail_response(tariff).export
    assert export.charge_season_months == months
