"""The real seed through seed/build_db.py and the API (#51).

1. Every tariff resolves to exactly one rate at every half hour, or to a defined gap.
2. The API returns what seed/*.json holds, field for field.
3. Each DNSP's time zone is stated here, independently of the seed.
4. Known defects are strict xfails linked to their issue, so a fix reports as XPASS.
5. Energy rates and supply charges match the 2026-27 sources, one tariff per DNSP and type.
"""

import copy
import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.v1.database import Base
from app.v1.database import engine as app_engine
from app.v1.models.tariff import Dnsp, Tariff, TariffDemandCharge, TariffExport, TariffRate
from app.v1.schemas.tariff import (
    CurrentRateResponse,
    TariffDemandResponse,
    TariffRateResponse,
)
from app.v1.services.rate_calculator import get_current_rate
from app.v1.services.window_match import clock_for, window_applies
from seed.v1 import build_db
from seed.v1.build_db import fill_version_ends, populate, validate_tariff_versions

SEED_DIR = Path(__file__).resolve().parents[2] / "seed" / "v1"

SEED_TARIFFS = [
    tariff
    for path in sorted(SEED_DIR.glob("*.json"))
    for tariff in json.loads(path.read_text())["tariffs"]
]


def tariff_id(tariff: dict) -> str:
    return f"{tariff['dnsp']}-{tariff['code']}"


# ── 1. Every half hour resolves to one rate ──

# Times with no rate in effect: current-rate reports period "none" and a null rate
# (governance/adr/cross-project.md, 2026-11-09). Any other tariff has one rate at all times.
NO_RATE_AT = {
    ("ausgrid", "EA029"): lambda at: True,  # #49: export terms only, no energy rates
    ("endeavour", "N90"): lambda at: True,  # #47: the block depends on consumption
    ("jemena", "A180"): lambda at: 7 <= at.hour < 23,  # #48: one rate, 23:00-07:00
    ("essential", "BLNREX2"): lambda at: True,  # #110: export terms only
    ("evoenergy", "020"): lambda at: True,  # #109: blocks, as N90
    ("evoenergy", "030"): lambda at: True,  # #109: blocks, as N90
    # #109: dedicated circuits, supplied in their windows only
    ("ausnet", "NEE30"): lambda at: 7 <= at.hour < 23,
    ("ausnet", "NEE31"): lambda at: 7 <= at.hour < 13 or 16 <= at.hour < 23,
    ("ausnet", "NEE32"): lambda at: 8 <= at.hour < 20,
}


def sweep_params():
    for tariff in SEED_TARIFFS:
        yield pytest.param(tariff["dnsp"], tariff["code"], id=tariff_id(tariff))


def sample_days() -> list[datetime]:
    """A Monday, Saturday and Sunday of each month."""
    days = []
    for month in range(1, 13):
        first = datetime(2026, month, 1)
        monday = first + timedelta(days=-first.weekday() % 7)
        days += [monday, monday + timedelta(days=5), monday + timedelta(days=6)]
    return days


def matching_rates(tariff: Tariff, instant: datetime) -> list[TariffRate]:
    """The rows that decide the rate at an instant: specific windows, else catch-alls."""
    clock = clock_for(tariff)

    def applies(r: TariffRate) -> bool:
        months = json.loads(r.season_months) if r.season_months else None
        return window_applies(
            r.start_time, r.end_time, r.days, r.public_holidays, months, clock, instant
        )

    active = [r for r in tariff.rates if applies(r)]
    specific = [r for r in active if r.start_time != r.end_time]
    return specific or [r for r in active if r.start_time == r.end_time]


@pytest.mark.parametrize(("dnsp", "code"), sweep_params())
def test_every_half_hour_has_exactly_one_rate_or_a_defined_gap(seed_engine, dnsp, code):
    no_rate_at = NO_RATE_AT.get((dnsp, code))
    with Session(seed_engine) as session:
        tariff = session.execute(
            select(Tariff).join(Dnsp).where(Dnsp.code == dnsp, Tariff.code == code)
        ).scalar_one()
        for day in sample_days():
            for i in range(48):
                at = day + timedelta(minutes=30 * i)
                instant = clock_for(tariff).instant(at.date(), at.time())
                resolved = get_current_rate(tariff, instant)
                if no_rate_at is not None and no_rate_at(at):
                    assert resolved == ("none", None), f"{at:%a %m-%d %H:%M}: {resolved}"
                    continue
                found = [(r.period_name, r.rate) for r in matching_rates(tariff, instant)]
                assert len(found) == 1, f"{at:%a %m-%d %H:%M}: {found}"
                assert resolved == found[0], f"{at:%a %m-%d %H:%M}: {resolved}"


# ── Version dates are aligned ──


def version(start: str, end: str | None, code: str = "T1", dnsp: str = "d") -> dict:
    return {"dnsp": dnsp, "code": code, "effective_from": start, "effective_to": end}


def seed_with(*tariffs: dict) -> list[dict]:
    return [{"tariffs": list(tariffs)}]


def test_aligned_versions_are_accepted():
    validate_tariff_versions(
        seed_with(version("2027-07-01", None), version("2026-07-01", "2027-07-01"))
    )


@pytest.mark.parametrize(
    "tariffs",
    [
        pytest.param([version("2026-07-01", "2027-06-30"), version("2027-07-01", None)], id="gap"),
        pytest.param(
            [version("2026-07-01", "2027-08-01"), version("2027-07-01", None)], id="overlap"
        ),
        pytest.param([version("2026-07-01", None), version("2027-07-01", None)], id="no-end"),
        pytest.param([version("2026-07-01", None), version("2026-07-01", None)], id="same-start"),
        pytest.param(
            [version("2026-07-01", "2026-07-01"), version("2026-07-01", None)],
            id="empty-version",
        ),
        pytest.param([version("2026-07-01", "2027-07-01")], id="end-on-only-version"),
        pytest.param(
            [version("2026-07-01", "2027-07-01"), version("2027-07-01", "2028-07-01")],
            id="end-on-last-version",
        ),
    ],
)
def test_misaligned_versions_are_rejected(tariffs):
    with pytest.raises(ValueError, match="d/T1"):
        validate_tariff_versions(seed_with(*tariffs))


def test_versions_are_checked_per_tariff():
    validate_tariff_versions(
        seed_with(
            version("2026-07-01", None, code="T1"),
            version("2027-07-01", None, code="T2"),
            version("2027-07-01", None, code="T1", dnsp="e"),
        )
    )


def test_omitted_end_is_set_to_the_next_start():
    # #67: a new version is one entry; the build ends the one before it.
    seed = seed_with(version("2027-07-01", None), version("2026-07-01", None))
    fill_version_ends(seed)
    ends = {t["effective_from"]: t["effective_to"] for t in seed[0]["tariffs"]}
    assert ends == {"2026-07-01": "2027-07-01", "2027-07-01": None}
    validate_tariff_versions(seed)


def test_omitted_end_key_is_set_too():
    first = {"dnsp": "d", "code": "T1", "effective_from": "2026-07-01"}
    seed = seed_with(first, version("2027-07-01", None))
    fill_version_ends(seed)
    assert first["effective_to"] == "2027-07-01"


@pytest.mark.parametrize(
    "tariffs",
    [
        pytest.param([version("2026-07-01", "2027-06-30"), version("2027-07-01", None)], id="gap"),
        pytest.param(
            [version("2026-07-01", "2027-07-01"), version("2027-07-01", "2028-07-01")],
            id="end-on-last-version",
        ),
        pytest.param([version("2026-07-01", None), version("2026-07-01", None)], id="same-start"),
    ],
)
def test_filled_versions_still_refuse_misalignment(tariffs):
    seed = seed_with(*tariffs)
    fill_version_ends(seed)
    with pytest.raises(ValueError, match="d/T1"):
        validate_tariff_versions(seed)


def test_populate_accepts_a_new_version_without_editing_the_old():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    seed = full_seed()
    newer = copy.deepcopy(seed["tariffs"][0])
    newer["effective_from"] = "2027-07-01"
    seed["tariffs"].append(newer)
    with Session(engine) as session:
        populate(session, [seed])
        ends = sorted(
            (t.effective_from, t.effective_to) for t in session.execute(select(Tariff)).scalars()
        )
    assert ends == [("2026-07-01", "2027-07-01"), ("2027-07-01", None)]


def test_populate_rejects_misaligned_versions_before_writing():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    dnsp = {"code": "d", "name": "D", "state": "QLD", "timezone": "Australia/Brisbane"}
    misaligned = [version("2026-07-01", "2027-06-30"), version("2027-07-01", None)]
    files = [{"dnsps": [dnsp], "tariffs": misaligned}]
    with Session(engine) as session:
        with pytest.raises(ValueError):
            populate(session, files)
        assert session.query(Dnsp).count() == 0


def test_failed_build_keeps_the_existing_database(tmp_path, monkeypatch):
    existing = tmp_path / "tariffs.db"
    existing.write_text("previous build")
    monkeypatch.setattr(build_db, "DB_PATH", existing)
    monkeypatch.setattr(
        build_db,
        "load_seed_files",
        lambda: seed_with(version("2026-07-01", "2027-06-30"), version("2027-07-01", None)),
    )
    with pytest.raises(ValueError):
        build_db.build_database()
    assert existing.read_text() == "previous build"


# ── 2. The API returns what the seed holds ──


def expected_rate(rate: dict) -> dict:
    return {
        "period": rate["period_name"],
        "rate": rate["rate"],
        "start_time": rate["start_time"],
        "end_time": rate["end_time"],
        "days": rate.get("days", "all"),
        "season": rate.get("season", "all"),
        "season_months": rate.get("season_months") or None,
        "public_holidays": rate.get("public_holidays"),
    }


def expected_demand(tariff: dict) -> dict | None:
    """The `demand` object: the highest-rate charge, a tie going to the earliest start."""
    charges = tariff.get("demand_charges") or []
    if not charges:
        return None
    charge = min(charges, key=lambda c: (-c["rate"], c["start"]))
    return {
        "rate": charge["rate"],
        "window_start": charge["start"],
        "window_end": charge["end"],
        "measurement_method": charge["measurement_method"],
        "days": charge.get("days", "all"),
        "season_months": charge.get("months") or None,
    }


def expected_charge(charge: dict) -> dict:
    return {
        "period": charge["period"],
        "rate": charge["rate"],
        "unit": charge["unit"],
        "start": charge["start"],
        "end": charge["end"],
        "days": charge.get("days", "all"),
        "public_holidays": charge.get("public_holidays"),
        "months": charge.get("months") or None,
        "measurement_method": charge["measurement_method"],
        "peak_period": charge["peak_period"],
        "billed_months": charge.get("billed_months") or None,
    }


EXPORT_FIELDS = (
    "credit_rate",
    "credit_window_start",
    "credit_window_end",
    "charge_rate",
    "charge_window_start",
    "charge_window_end",
    "free_threshold_kwh",
    "free_threshold_period",
    "free_threshold_rollover",
    "public_holidays",
)


def expected_export(export: dict) -> dict:
    return {
        **{field: export.get(field) for field in EXPORT_FIELDS},
        "credit_season_months": export.get("credit_season_months") or None,
        "charge_season_months": export.get("charge_season_months") or None,
        "days": export.get("days", "all"),
    }


def by_content(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))


@pytest.mark.parametrize("seed", SEED_TARIFFS, ids=tariff_id)
def test_api_returns_the_seed_tariff(seed_client, seed):
    response = seed_client.get(f"/api/v1/tariffs/{seed['dnsp']}/{seed['code']}")
    assert response.status_code == 200
    body = response.json()

    assert (body["name"], body["tariff_type"]) == (seed["name"], seed["tariff_type"])
    assert body["effective_from"] == seed["effective_from"]
    assert body["effective_to"] == seed.get("effective_to")
    assert body["daily_supply_charge"] == seed.get("daily_supply_charge")
    assert body["source_url"] == seed.get("source_url")
    assert body["last_verified"] == seed.get("last_verified")
    assert body["tariff_class"] == seed["tariff_class"]
    assert body["closed_to_new_customers"] == seed.get("closed_to_new_customers", False)
    assert by_content(body["rates"]) == by_content([expected_rate(r) for r in seed["rates"]])
    demand = expected_demand(seed)
    if body["demand"] is None or demand is None:
        assert body["demand"] == demand
    else:
        assert {k: body["demand"][k] for k in demand} == demand
    assert by_content(body["export"]) == by_content(
        [expected_export(e) for e in seed.get("exports", [])]
    )
    assert body["time_basis"] == seed["time_basis"]
    assert body["prices_expected_until"] == seed.get("prices_expected_until")
    order = [(-c["rate"], c["start"]) for c in body["demand_charges"]]
    assert order == sorted(order)
    assert by_content(body["demand_charges"]) == by_content(
        [expected_charge(c) for c in seed.get("demand_charges", [])]
    )


def test_tariff_list_carries_class_and_closed_status(seed_client):
    items = {i["code"]: i for i in seed_client.get("/api/v1/tariffs/ausgrid").json()}
    assert items["EA010"]["closed_to_new_customers"] is True
    assert items["EA010"]["tariff_class"] == "residential"
    assert items["EA225"]["closed_to_new_customers"] is False
    assert items["EA225"]["tariff_class"] == "business"


def test_history_carries_class_and_closed_status(seed_client):
    versions = seed_client.get("/api/v1/tariffs/energex/8400/history").json()
    assert versions
    for version in versions:
        assert version["tariff_class"] == "residential"
        assert version["closed_to_new_customers"] is True


def test_seed_has_tariffs_with_exports():
    """The field-for-field test above is only evidence for exports while some exist."""
    assert any(tariff.get("exports") for tariff in SEED_TARIFFS)


@pytest.mark.parametrize(
    ("section", "model"),
    [("rates", TariffRate), ("demand_charges", TariffDemandCharge), ("exports", TariffExport)],
)
def test_seed_values_all_have_a_column(section, model):
    """A populated seed key with no model column would be dropped without an error."""
    columns = set(model.__table__.columns.keys())
    dropped = set()
    for tariff in SEED_TARIFFS:
        rows = tariff.get(section) or []
        for row in [rows] if isinstance(rows, dict) else rows:
            dropped |= {
                key for key, value in row.items() if key not in columns and value is not None
            }
    dropped.discard("period")
    assert dropped == set()


def test_populate_rejects_an_export_in_the_rates_shape():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    seed = {
        "dnsps": [{"code": "x", "name": "X", "state": "QLD", "timezone": "Australia/Brisbane"}],
        "tariffs": [
            {
                "dnsp": "x",
                "code": "T",
                "name": "T",
                "tariff_type": "tou_export",
                "tariff_class": "residential",
                "effective_from": "2026-07-01",
                "time_basis": "local",
                "rates": [],
                "exports": [{"period_name": "peak", "rate": 0.1}],
            }
        ],
    }
    with Session(engine) as session, pytest.raises(ValueError, match="x/T"):
        populate(session, [seed])


def test_season_description_names_every_seeded_season():
    """The OpenAPI description lists every season value a client can receive (#86)."""
    description = TariffRateResponse.model_fields["season"].description
    seeded = {rate.get("season", "all") for t in SEED_TARIFFS for rate in t.get("rates", [])}
    assert seeded <= {"all", "high", "low"}
    assert all(f"'{season}'" in description for season in seeded)


@pytest.mark.parametrize(
    ("model", "extra"), [(TariffRateResponse, ()), (CurrentRateResponse, ("none",))]
)
def test_rate_period_description_names_every_period(model, extra):
    """Both `period` descriptions list the closed set the build enforces (#72)."""
    description = model.model_fields["period"].description
    for period in (*build_db.RATE_PERIODS, *extra):
        assert f"'{period}'" in description, period
    for midday in ("saver", "solar_sponge"):
        assert f"'{midday}' = a cheap midday window, the same kind as 'solar_soak'" in description
    seeded = {rate["period_name"] for t in SEED_TARIFFS for rate in t.get("rates", [])}
    assert seeded <= set(build_db.RATE_PERIODS)


# ── Every seed key is mapped or declared seed-only (#82) ──


def full_seed() -> dict:
    """One tariff with a rate, a demand charge and an export, every key mapped."""
    return {
        "dnsps": [{"code": "x", "name": "X", "state": "QLD", "timezone": "Australia/Brisbane"}],
        "tariffs": [
            {
                "dnsp": "x",
                "code": "T",
                "name": "T",
                "tariff_type": "demand",
                "tariff_class": "residential",
                "effective_from": "2026-07-01",
                "time_basis": "local",
                "rates": [
                    {
                        "period_name": "anytime",
                        "rate": 0.1,
                        "start_time": "00:00",
                        "end_time": "00:00",
                    }
                ],
                "demand_charges": [
                    {
                        "period": "peak",
                        "rate": 0.2,
                        "unit": "kW",
                        "start": "16:00",
                        "end": "21:00",
                        "measurement_method": "30min_avg",
                        "peak_period": "monthly",
                    }
                ],
                "exports": [{"credit_rate": 0.05}],
            }
        ],
    }


def with_unknown_key(section: str) -> dict:
    seed = full_seed()
    tariff = seed["tariffs"][0]
    target = tariff if section == "tariff" else tariff[section][0]
    target["colour"] = "blue"
    return seed


@pytest.mark.parametrize("section", ["tariff", "rates", "demand_charges", "exports"])
def test_populate_rejects_an_unknown_seed_key(section):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(ValueError, match=r"x/T.*'colour'"):
            populate(session, [with_unknown_key(section)])
        assert session.query(Dnsp).count() == 0


def test_load_names_the_seed_file_holding_an_unknown_key(tmp_path, monkeypatch):
    (tmp_path / "x.json").write_text(json.dumps(with_unknown_key("rates")))
    monkeypatch.setattr(build_db, "SEED_DIR", tmp_path)
    with pytest.raises(ValueError, match=r"x\.json.*x/T.*'colour'"):
        build_db.raise_seed_errors(build_db.load_seed_files())


def test_seed_only_tariff_keys_are_accepted():
    seed = full_seed()
    seed["tariffs"][0].update(notes="checked")
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        populate(session, [seed])
        assert session.query(Tariff).count() == 1


# ── Closed value sets and charge groups (#70, #72) ──


@pytest.mark.parametrize(
    ("section", "change", "message"),
    [
        (
            "demand_charges",
            {"measurement_method": "rolling_12month_max"},
            r"x/T.*measurement_method",
        ),
        ("rates", {"period_name": "midday"}, r"x/T.*period"),
        ("rates", {"public_holidays": "sometimes"}, r"x/T.*public_holidays"),
        ("demand_charges", {"public_holidays": "sometimes"}, r"x/T.*public_holidays"),
        ("exports", {"public_holidays": "sometimes"}, r"x/T.*public_holidays"),
    ],
)
def test_populate_rejects_a_value_outside_its_set(section, change, message):
    seed = full_seed()
    seed["tariffs"][0][section][0].update(change)
    assert_populate_rejects(seed, message)


def grouped_seed(**change) -> dict:
    """full_seed() with two shoulder rows of one charge, `change` made to the second."""
    seed = full_seed()
    row = {**seed["tariffs"][0]["demand_charges"][0], "period": "shoulder", "rate": 1.0}
    second = {**row, "start": "07:00", "end": "09:00", **change}
    seed["tariffs"][0]["demand_charges"] = [row, second]
    return seed


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("rate", 2.0),
        ("unit", "kVA"),
        ("measurement_method", "30min_max"),
        ("peak_period", "rolling_12_months"),
        ("billed_months", [1]),
    ],
)
def test_group_with_an_unequal_field_fails(field, value):
    seed = grouped_seed(**{field: value})
    # A tariff mixing units is refused before its groups are compared.
    message = "mix units" if field == "unit" else rf"x/T.*shoulder rows differ in {field}"
    assert_populate_rejects(seed, message)


@pytest.mark.parametrize("change", [{}, {"months": [1], "rate": 2.0}])
def test_equal_rows_and_other_months_are_accepted(change):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        populate(session, [grouped_seed(**change)])
        assert session.query(TariffDemandCharge).count() == 2


@pytest.mark.parametrize(
    ("months", "billed"), [([11, 12, 1], [11, 12]), (None, [11, 12, 1, 2, 3])]
)
def test_billed_months_omitting_a_charged_month_fails(months, billed):
    """A month the charge is measured in must be billed; null months is every month."""
    seed = full_seed()
    seed["tariffs"][0]["demand_charges"][0].update(months=months, billed_months=billed)
    assert_populate_rejects(seed, r"x/T.*peak.*billed_months")


def test_demand_method_description_names_every_method():
    """The legacy `demand` object lists every measurement_method a client can receive."""
    description = TariffDemandResponse.model_fields["measurement_method"].description
    for method in build_db.MEASUREMENT_METHODS:
        assert f"'{method}'" in description, method


def test_billed_months_round_trip(client):
    seed = full_seed()
    charge = seed["tariffs"][0]["demand_charges"][0]
    billed = {**charge, "months": [11, 12, 1, 2, 3], "billed_months": list(range(1, 13))}
    seed["tariffs"][0]["demand_charges"] = [billed, {**charge, "period": "shoulder"}]
    with Session(app_engine) as session:
        populate(session, [seed])

    served = client.get("/api/v1/tariffs/x/T").json()["demand_charges"]
    by_period = {c["period"]: c for c in served}
    assert by_period["peak"]["months"] == [11, 12, 1, 2, 3]
    assert by_period["peak"]["billed_months"] == list(range(1, 13))
    assert by_period["shoulder"]["billed_months"] is None


def test_credit_and_charge_both_without_a_window_fail_seed_build():
    seed = full_seed()
    tariff = seed["tariffs"][0]
    tariff["exports"] = [{"credit_rate": 0.07, "charge_rate": 0.01}]
    assert_populate_rejects(
        seed,
        f"{tariff['dnsp']}/{tariff['code']}: export credit and charge both have no window",
    )


@pytest.mark.parametrize("month", [0, 13, "1", 1.0, True])
def test_billed_months_outside_the_calendar_fails(month):
    seed = grouped_seed()
    tariff = seed["tariffs"][0]
    for row in tariff["demand_charges"]:
        row["billed_months"] = [*range(1, 13), month]
    assert_populate_rejects(
        seed,
        f"{tariff['dnsp']}/{tariff['code']}: demand charge "
        f"{tariff['demand_charges'][0]['period']} billed_months must hold months 1 to 12",
    )


# ── Tariff class and closed status are stored (#90) ──


def assert_populate_rejects(seed: dict, message: str) -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(ValueError, match=message):
            populate(session, [seed])
        assert session.query(Dnsp).count() == 0


@pytest.mark.parametrize("period", [5, True, ["peak"], {"name": "peak"}])
def test_a_demand_period_that_is_not_text_is_reported(period):
    """The row is left out of the later checks, so it must be an error itself (#99)."""
    seed = full_seed()
    seed["tariffs"][0]["demand_charges"][0]["period"] = period
    errors = build_db.check_seed([seed])
    assert [(e.field, e.message) for e in errors] == [
        ("period", "x/T: demand_charges entry 1 missing period")
    ]


@pytest.mark.parametrize("code", [["d"], {"code": "d"}])
def test_a_dnsp_code_that_is_not_text_is_reported(code):
    seed = full_seed()
    seed["dnsps"][0]["code"] = code
    errors = build_db.check_seed([seed])
    assert ("code", f"dnsp {code}: missing code") in [(e.field, e.message) for e in errors]


def test_seeded_class_and_closed_status_are_stored(seed_engine):
    with Session(seed_engine) as s:
        rows = {(t.dnsp.code, t.code): t for t in s.scalars(select(Tariff))}
    # Every tariff the 2026-27 sources mark closed (#90, #92, #106, #109, #111).
    closed = {
        ("ausgrid", "EA010"),
        ("ausgrid", "EA050"),
        ("energex", "8400"),
        ("energex", "8500"),
        ("ausnet", "NEE33"),
        ("sapn", "RSR"),
        ("sapn", "BSR"),
        *(("ausnet", c) for c in ("NEE24", "NSP20", "NSP23", "NEE30", "NEE31", "NEE32")),
        *(("essential", c) for c in ("BLNN2AU", "BLNT3AL")),
        *(("evoenergy", c) for c in ("010", "015", "020", "025", "030")),
        *(("sapn", c) for c in ("RSRNE", "OPCL")),
        *(("ergon", c) for c in ("ERIBT1", "WRIBT1", "MRIBT4")),
    }
    for t in SEED_TARIFFS:
        row = rows[(t["dnsp"], t["code"])]
        assert row.tariff_class == t["tariff_class"]
        assert row.closed_to_new_customers is ((t["dnsp"], t["code"]) in closed)


@pytest.mark.parametrize("change", [{"tariff_class": "domestic"}, {"tariff_class": None}])
def test_populate_rejects_a_bad_tariff_class(change):
    seed = full_seed()
    seed["tariffs"][0].update(change)
    assert_populate_rejects(seed, r"x/T.*tariff_class")


def test_populate_rejects_a_missing_tariff_class():
    seed = full_seed()
    del seed["tariffs"][0]["tariff_class"]
    assert_populate_rejects(seed, r"x/T.*tariff_class")


def test_closed_is_no_longer_a_seed_key():
    seed = full_seed()
    seed["tariffs"][0]["closed"] = True
    assert_populate_rejects(seed, r"x/T.*'closed'")


# ── 3. Time zones ──

DNSP_TIME_ZONES = {
    "ausgrid": "Australia/Sydney",
    "ausnet": "Australia/Melbourne",
    "citipower": "Australia/Melbourne",
    "endeavour": "Australia/Sydney",
    "energex": "Australia/Brisbane",
    "ergon": "Australia/Brisbane",
    "essential": "Australia/Sydney",
    "evoenergy": "Australia/Sydney",
    "jemena": "Australia/Melbourne",
    "powercor": "Australia/Melbourne",
    "powerwater": "Australia/Darwin",
    "sapn": "Australia/Adelaide",
    "united_energy": "Australia/Melbourne",
}


def test_each_dnsp_has_its_stated_time_zone(seed_client):
    response = seed_client.get("/api/v1/dnsps")
    assert {d["code"]: d["timezone"] for d in response.json()} == DNSP_TIME_ZONES


# ── 4. Known defects ──

NOON = "2026-11-11T12:00:00+11:00"


def current_rate(client, dnsp: str, tariff: str, at: str = NOON):
    return client.get(
        "/api/v1/calculate/current-rate", params={"dnsp": dnsp, "tariff": tariff, "datetime": at}
    )


def assert_no_rate_in_effect(response) -> None:
    assert response.status_code == 200
    body = response.json()
    assert (body["period"], body["rate"]) == ("none", None)


def test_a180_reports_no_rate_outside_its_window(seed_client):
    assert_no_rate_in_effect(current_rate(seed_client, "jemena", "A180"))


def test_a180_reports_its_rate_inside_its_window(seed_client):
    body = current_rate(seed_client, "jemena", "A180", "2026-07-15T23:30:00+10:00").json()
    assert (body["period"], body["rate"]) == ("off_peak", 0.04252)


def test_ea029_reports_no_rate_in_effect(seed_client):
    assert_no_rate_in_effect(current_rate(seed_client, "ausgrid", "EA029"))


@pytest.mark.parametrize("at", [NOON, "2026-07-15T02:00:00+10:00"])
def test_n90_reports_no_single_rate_because_the_block_depends_on_consumption(seed_client, at):
    assert_no_rate_in_effect(current_rate(seed_client, "endeavour", "N90", at))


def test_n90_still_lists_both_blocks(seed_client):
    rates = seed_client.get("/api/v1/tariffs/endeavour/N90").json()["rates"]
    assert {r["period"] for r in rates} == {"block_1", "block_2"}


# ── 5. Source-checked energy rates and supply charges ──

# Sources are knowledge/documents/<entry> in the OEC root, ex GST. Expected values are
# written in the source's own units and were read from the source, not from the seed.
# CitiPower, Powercor and United Energy rows other than residential ToU (#73) are also in
# findings/2026-11-10-victorian-2026-27-non-tou-network-rates.md.
AUSGRID = "ausgrid/2026-10-21-network-price-list-2026-27.pdf"
AUSNET = "ausnet/2026-10-21-network-tariff-schedule-2026-27.xlsx, sheet Network 2026-27"
CITIPOWER = "citipower/2026-11-10-tariff-summary-2026-27.xlsx, sheet CP_2026-27_NUOS row {}"
ENDEAVOUR = "endeavour-energy/2026-10-21-network-price-list-2026-27.pdf"
ENERGEX = "energex/2026-10-21-network-price-list-2026-27.xlsx"
ESSENTIAL = "essential-energy/2026-10-21-price-list-explanatory-notes-2026-27.pdf"
EVOENERGY = "evoenergy/2026-10-21-schedule-of-charges-2026-27.pdf, excluding metering"
JEMENA = "jemena/2026-10-21-network-tariff-schedule-2026-27.pdf"
POWERCOR = "powercor/2026-11-10-tariff-summary-2026-27.xlsx, sheet PAL_2026-27_NUOS row {}"
POWERWATER = "power-and-water/2026-10-21-network-tariffs-2026-27.pdf"
SAPN = "sa-power-networks/2026-10-21-tariff-price-list-2026-27.pdf, Table 1"
UNITED_ENERGY = (
    "united-energy/2026-11-10-scs-pricing-model-2026-27.xlsm, sheet Tariff schedule, "
    "Tariff schedule 3, row {}"
)


def cents(value: float) -> float:
    return value / 100


def per_year(value: float) -> float:
    return value / 365


@dataclass(frozen=True)
class SourcePrices:
    dnsp: str
    code: str
    entry: str
    supply: float  # $/day
    rates: tuple[tuple[str, float], ...]  # (period, $/kWh)
    export: tuple[float, float] | None = None  # (credit, charge) in $/kWh
    defect: str | None = None


def flat(dnsp, code, entry, supply, rate, period="anytime"):
    return SourcePrices(dnsp, code, entry, supply, ((period, rate),))


SOURCE_PRICES = [
    flat("ausgrid", "EA010", AUSGRID, cents(50.8550), cents(12.7029)),
    SourcePrices(
        "ausgrid",
        "EA025",
        AUSGRID,
        cents(63.2330),
        (("peak", cents(32.5164)), ("off_peak", cents(5.3570))),
    ),
    SourcePrices(
        "ausgrid",
        "EA116",
        AUSGRID,
        cents(67.0054),
        (("peak", cents(2.8061)), ("off_peak", cents(2.8061))),
    ),
    SourcePrices("ausgrid", "EA029", AUSGRID, 0.0, (), export=(cents(3.8551), cents(1.2320))),
    flat("ausgrid", "EA030", AUSGRID, cents(1.4842), cents(2.9657)),
    flat("ausnet", "NEE11", AUSNET, per_year(145.30522), cents(13.42965)),
    SourcePrices(
        "ausnet",
        "NASS11",
        AUSNET,
        per_year(145.30522),
        (("peak", cents(26.95562)), ("solar_soak", cents(1)), ("off_peak", cents(5.32994))),
    ),
    SourcePrices(
        "ausnet",
        "RCER11",
        AUSNET,
        per_year(145.30522),
        (("peak", cents(26.95562)), ("solar_soak", cents(1)), ("off_peak", cents(5.32994))),
        export=(cents(10), cents(1)),
    ),
    flat("ausnet", "NEE33", AUSNET, 0.0, cents(4.90046)),
    SourcePrices(
        "ausnet",
        "NAST12",
        AUSNET,
        per_year(148.93785),
        (("peak", cents(20.77312)), ("off_peak", cents(4.87913))),
    ),
    SourcePrices(
        "ausnet",
        "NASN12",
        AUSNET,
        per_year(148.93785),
        (("anytime", cents(16.79589)),),
    ),
    SourcePrices(
        "citipower",
        "CRSTOU",
        CITIPOWER.format(7),
        cents(31.51),
        (("peak", cents(19.76)), ("off_peak", cents(4.95)), ("saver", cents(1.00))),
    ),
    flat("citipower", "C1R", CITIPOWER.format(8), cents(31.51), cents(9.09)),
    # The source gives the dedicated circuit rate in its off-peak column, with no window.
    flat("citipower", "CDS", CITIPOWER.format(10), 0.0, cents(1.00), period="controlled_load"),
    SourcePrices(
        "citipower",
        "CGTOU",
        CITIPOWER.format(11),
        cents(58.32),
        (("peak", cents(15.39)), ("off_peak", cents(3.84))),
    ),
    flat("citipower", "C1G", CITIPOWER.format(12), cents(58.32), cents(10.10)),
    flat("endeavour", "N70", ENDEAVOUR, cents(70.1921), cents(12.0348)),
    SourcePrices(
        "endeavour",
        "N71",
        ENDEAVOUR,
        cents(70.1921),
        (
            ("peak", cents(23.4471)),
            ("peak", cents(15.2042)),
            ("solar_soak", cents(4.5355)),
            ("off_peak", cents(11.7340)),
        ),
    ),
    SourcePrices(
        "endeavour",
        "N72",
        ENDEAVOUR,
        cents(70.1921),
        (("solar_soak", cents(4.5355)), ("anytime", cents(10.1466))),
    ),
    flat("endeavour", "N50", ENDEAVOUR, cents(11.8721), cents(4.8190)),
    flat("energex", "8400", ENERGEX, 0.994, 0.09391),
    SourcePrices(
        "energex",
        "6900",
        ENERGEX,
        0.774,
        (("peak", 0.19533), ("shoulder", 0.06069), ("off_peak", 0.00434)),
    ),
    SourcePrices(
        "energex",
        "3900",
        ENERGEX,
        0.574,
        (("peak", 0.02533), ("shoulder", 0.06069), ("off_peak", 0.00434)),
    ),
    flat("energex", "9100", ENERGEX, 0.0, 0.02675, period="controlled_load"),
    flat("energex", "8300", ENERGEX, 10.44, 0.03365),
    SourcePrices(
        "energex",
        "96200",
        ENERGEX,
        0.651,
        (("peak", 0.19533), ("shoulder", 0.06069), ("off_peak", 0.00434)),
        export=(0.12195, 0.0221),
    ),
    SourcePrices(
        "essential",
        "BLNRSS2",
        ESSENTIAL,
        1.4704,
        (("peak", cents(17.9566)), ("off_peak", cents(6.3275))),
    ),
    SourcePrices(
        "essential",
        "BLND1AR",
        ESSENTIAL,
        1.4704,
        (("peak", cents(10.8399)), ("shoulder", cents(7.3713)), ("off_peak", cents(4.3811))),
    ),
    flat("essential", "BLNC1AU", ESSENTIAL, 0.1338, cents(3.5046)),
    SourcePrices(
        "evoenergy",
        "017",
        EVOENERGY,
        cents(39.331),
        (("peak", cents(19.084)), ("solar_soak", cents(4.814)), ("off_peak", cents(7.386))),
    ),
    SourcePrices(
        "evoenergy",
        "023",
        EVOENERGY,
        cents(39.391),
        (("solar_soak", cents(4.665)), ("off_peak", cents(6.569))),
    ),
    flat("evoenergy", "060", EVOENERGY, 0.0, cents(5.413)),
    flat("evoenergy", "065", EVOENERGY, 0.0, cents(6.195)),
    flat("evoenergy", "070", EVOENERGY, 0.0, cents(6.195)),
    flat("jemena", "A100", JEMENA, per_year(120.774), cents(9.486)),
    SourcePrices(
        "jemena",
        "A130",
        JEMENA,
        per_year(120.754),
        (("peak", cents(18.208)), ("solar_soak", cents(1)), ("off_peak", cents(4.551))),
    ),
    SourcePrices(
        "jemena",
        "A10E",
        JEMENA,
        per_year(121.014),
        (("peak", cents(18.208)), ("solar_soak", cents(1)), ("off_peak", cents(4.551))),
        export=(cents(15), cents(3)),
    ),
    flat("jemena", "A180", JEMENA, 0.0, cents(4.252), period="off_peak"),
    SourcePrices(
        "jemena",
        "A230",
        JEMENA,
        per_year(494.463),
        (("peak", cents(9.809)), ("off_peak", cents(3.442))),
    ),
    SourcePrices(
        "citipower",
        "CRCER",
        CITIPOWER.format(9),
        cents(31.51),
        (
            ("off_peak", cents(3.27)),
            ("peak", cents(27.81)),
            ("peak", cents(19.33)),
            ("saver", cents(1.00)),
        ),
        export=(cents(7), cents(1)),
    ),
    SourcePrices(
        "powercor",
        "PRSTOU",
        POWERCOR.format(7),
        cents(43.84),
        (("peak", cents(22.09)), ("off_peak", cents(5.52)), ("saver", cents(1.00))),
    ),
    flat("powercor", "D1", POWERCOR.format(8), cents(43.84), cents(10.47)),
    SourcePrices(
        "powercor",
        "PRCER",
        POWERCOR.format(9),
        cents(43.84),
        (
            ("off_peak", cents(4.20)),
            ("peak", cents(27.86)),
            ("peak", cents(20.80)),
            ("saver", cents(1.00)),
        ),
        export=(cents(7), cents(1)),
    ),
    flat("powercor", "DD1", POWERCOR.format(10), 0.0, cents(1.00), period="controlled_load"),
    SourcePrices(
        "powercor",
        "NDTOU",
        POWERCOR.format(11),
        cents(71.24),
        (("peak", cents(19.66)), ("off_peak", cents(4.91))),
    ),
    flat("powercor", "ND1", POWERCOR.format(12), cents(71.24), cents(11.95)),
    flat("powerwater", "T1", POWERWATER, 2.4599, 0.0659),
    SourcePrices(
        "powerwater",
        "T3A",
        POWERWATER,
        2.4596,
        (("peak", 0.1968), ("solar_soak", 0.0592), ("off_peak", 0.0592)),
    ),
    flat("powerwater", "T5", POWERWATER, 108.0677, 0.0295),
    flat("sapn", "RSR", SAPN, 0.6553, 0.1634),
    SourcePrices(
        "sapn",
        "RTOU",
        SAPN,
        0.6553,
        (("peak", 0.2133), ("off_peak", 0.1067), ("solar_sponge", 0.0535)),
    ),
    SourcePrices(
        "sapn",
        "MBTOUD",
        SAPN,
        1.5082,
        (("peak", 0.2073), ("off_peak", 0.0780), ("shoulder", 0.1442)),
    ),
    SourcePrices(
        "united_energy",
        "URSTOU",
        UNITED_ENERGY.format(88),
        cents(31.51),
        (("peak", cents(20.92)), ("off_peak", cents(5.22)), ("saver", cents(1.00))),
    ),
    flat("united_energy", "LVS1R", UNITED_ENERGY.format(86), cents(31.51), cents(9.72)),
    SourcePrices(
        "united_energy",
        "URCER",
        UNITED_ENERGY.format(89),
        cents(31.51),
        (
            ("off_peak", cents(4.08)),
            ("peak", cents(26.24)),
            ("peak", cents(20.10)),
            ("saver", cents(1.00)),
        ),
        export=(cents(7), cents(1)),
    ),
    flat(
        "united_energy",
        "LVDed",
        UNITED_ENERGY.format(87),
        0.0,
        cents(1.00),
        period="controlled_load",
    ),
    flat("united_energy", "LVM1R", UNITED_ENERGY.format(91), cents(61.64), cents(10.40)),
    SourcePrices(
        "united_energy",
        "LVTOU",
        UNITED_ENERGY.format(92),
        cents(61.64),
        (("peak", cents(15.54)), ("off_peak", cents(3.89))),
    ),
]

SEED_ROUNDING = 6e-6  # the seed holds 5 decimal places


# Codes added in 0.14.0 (#106, #109, #110, #111).
AER = "aer/2026-12-23-consolidated-stakeholder-report-2026-27.xlsx, sheet Tariff schedule"
AUSNET_SUPPLY = per_year(145.30522)
ERGON = "ergon-energy/2027-01-01-network-price-list-2026-27.xlsx, sheet SACS Residential, NUOS"
ERGON_TOU = ("peak", "off_peak", "shoulder")
SAPN_CL = (("peak", 0.2133), ("off_peak", 0.1067), ("solar_sponge", 0.0535))

SOURCE_PRICES += [
    flat("ausnet", "NEE11S", AUSNET, AUSNET_SUPPLY, cents(13.42965)),
    SourcePrices("ausnet", "NASS11S", AUSNET, AUSNET_SUPPLY, (
        ("peak", cents(26.95562)), ("solar_soak", cents(1)), ("off_peak", cents(5.32994)),
    )),
    SourcePrices("ausnet", "NEE24", AUSNET, AUSNET_SUPPLY, (
        ("peak", cents(12.05344)), ("off_peak", cents(4.68131)),
    )),
    *(
        SourcePrices("ausnet", code, AUSNET, AUSNET_SUPPLY, (
            ("peak", cents(37.41486)),  # winter peak
            ("peak", cents(47.80297)),  # summer peak
            ("shoulder", cents(42.25958)),
            ("off_peak", cents(4.83836)),
        ))
        for code in ("NSP20", "NSP23")
    ),
    *(
        flat("ausnet", code, AUSNET, 0.0, cents(4.90046), "controlled_load")
        for code in ("NEE30", "NEE31", "NEE32")
    ),
    flat("essential", "BLNN2AU", ESSENTIAL, 1.4704, cents(14.5489)),
    SourcePrices("essential", "BLNT3AL", ESSENTIAL, 1.4704, (
        ("peak", cents(20.9051)), ("shoulder", cents(15.1672)), ("off_peak", cents(6.3486)),
    )),
    SourcePrices(
        "essential", "BLNREX2", ESSENTIAL, 0.0, (), export=(cents(11.7212), cents(0.8277)),
    ),
    flat("evoenergy", "010", EVOENERGY, cents(39.331), cents(11.783)),
    SourcePrices("evoenergy", "015", EVOENERGY, cents(39.331), (
        ("peak", cents(18.912)), ("shoulder", cents(10.065)), ("off_peak", cents(6.477)),
    )),
    SourcePrices("evoenergy", "020", EVOENERGY, cents(72.573), (
        ("block_1", cents(9.833)), ("block_2", cents(11.248)),
    )),
    flat("evoenergy", "025", EVOENERGY, cents(39.391), cents(6.374)),
    SourcePrices("evoenergy", "030", EVOENERGY, cents(139.520), (
        ("block_1", cents(7.446)), ("block_2", cents(11.555)),
    )),
    flat("sapn", "RSRNE", SAPN, 0.6553, 0.1634),
    SourcePrices("sapn", "RTOUNE", SAPN, 0.6553, SAPN_CL),
    SourcePrices("sapn", "RESELENE", SAPN, 0.6553, (
        ("peak", 0.3601), ("shoulder", 0.1068), ("solar_sponge", 0.0321),
    )),
    flat("sapn", "OPCL", SAPN, 0.0, 0.0817, "controlled_load"),
    SourcePrices("sapn", "CL", SAPN, 0.0, SAPN_CL),
    *(
        flat("ergon", code, ERGON, supply, rate)
        for code, supply, rate in (
            ("ERIBT1", 2.204, 0.08415), ("WRIBT1", 9.268, 0.08415), ("MRIBT4", 2.263, 0.07623),
        )
    ),
    *(
        SourcePrices("ergon", code, ERGON, supply, tuple(zip(ERGON_TOU, rates, strict=True)))
        for code, supply, rates in (
            ("ERTOUET1", 1.846, (0.18387, 0.00277, 0.04923)),
            ("WRTOUET1", 7.580, (0.18387, 0.00277, 0.04923)),
            ("MRTOUET4", 1.859, (0.17447, 0.00277, 0.03983)),
            ("ERTDEMT1", 1.719, (0.01387, 0.00277, 0.04923)),
            ("WRTDEMT1", 6.884, (0.01387, 0.00277, 0.04923)),
            ("MRTDEMT4", 1.677, (0.00447, 0.00277, 0.03983)),
        )
    ),
    *(
        flat("ergon", code, ERGON, 0.0, 0.02512, "controlled_load")
        for code in ("EVNT1", "WVNT1", "MVNT4", "EVCT1", "WVCT1", "MVCT4")
    ),
]


def source_params():
    for case in SOURCE_PRICES:
        marks = [pytest.mark.xfail(reason=case.defect, strict=True)] if case.defect else []
        yield pytest.param(case, id=f"{case.dnsp}-{case.code}", marks=marks)


@pytest.mark.parametrize("case", source_params())
def test_prices_match_the_source(seed_client, case):
    body = seed_client.get(f"/api/v1/tariffs/{case.dnsp}/{case.code}").json()

    assert body["daily_supply_charge"] == pytest.approx(case.supply, abs=SEED_ROUNDING)
    seeded = sorted({(r["period"], r["rate"]) for r in body["rates"]})
    expected = sorted(case.rates)
    assert [period for period, _ in seeded] == [period for period, _ in expected]
    assert [rate for _, rate in seeded] == pytest.approx(
        [rate for _, rate in expected], abs=SEED_ROUNDING
    )
    if case.export:
        assert [(e["credit_rate"], e["charge_rate"]) for e in body["export"]] == [
            pytest.approx(case.export, abs=SEED_ROUNDING)
        ]


def test_each_dnsp_and_type_with_captured_rates_has_a_source_check():
    covered = {
        (c.dnsp, t["tariff_type"])
        for c in SOURCE_PRICES
        for t in SEED_TARIFFS
        if (t["dnsp"], t["code"]) == (c.dnsp, c.code)
    }
    assert {
        (t["dnsp"], t["tariff_type"])
        for t in SEED_TARIFFS
        if t["verified_by"] != "aer_tss01_indicative_jan2025"
    } == covered


def test_no_tariff_keeps_the_january_2025_indicative_rates():
    """#73: every Victorian tariff seeded from the AER indicative figures has 2026-27 rates."""
    assert [
        (t["dnsp"], t["code"])
        for t in SEED_TARIFFS
        if t["verified_by"] == "aer_tss01_indicative_jan2025"
    ] == []


VICTORIAN_RESIDENTIAL_TOU = [
    ("citipower", "CRSTOU"),
    ("powercor", "PRSTOU"),
    ("united_energy", "URSTOU"),
]


@pytest.mark.parametrize(("dnsp", "tariff"), VICTORIAN_RESIDENTIAL_TOU)
def test_victorian_residential_tou_has_a_saver_period(seed_client, dnsp, tariff):
    """#46: the 2026-27 saver period 11:00-16:00 every day, at 1.00 c/kWh."""
    body = current_rate(seed_client, dnsp, tariff).json()
    assert (body["period"], body["rate"]) == ("saver", pytest.approx(cents(1.00)))


# <dnsp>/2026-10-21-pricing-2026-27.pdf: peak all days 4pm to 9pm, off-peak 9pm to 11am,
# saver 11am to 4pm. Times are Melbourne wall clock (AEDT, +11:00).
VICTORIAN_TOU_PERIODS = [
    ("2026-11-11T10:59:00+11:00", "off_peak"),  # Wednesday
    ("2026-11-11T11:00:00+11:00", "saver"),
    ("2026-11-11T15:59:00+11:00", "saver"),
    ("2026-11-11T16:00:00+11:00", "peak"),
    ("2026-11-11T20:59:00+11:00", "peak"),
    ("2026-11-11T21:00:00+11:00", "off_peak"),
    ("2026-11-11T03:00:00+11:00", "off_peak"),
    ("2026-11-14T12:00:00+11:00", "saver"),  # Saturday
    ("2026-11-15T17:00:00+11:00", "peak"),  # Sunday
    ("2026-11-03T12:00:00+11:00", "saver"),  # Melbourne Cup, a Victorian public holiday
    ("2026-11-03T17:00:00+11:00", "peak"),
]


@pytest.mark.parametrize(("dnsp", "tariff"), VICTORIAN_RESIDENTIAL_TOU)
@pytest.mark.parametrize(("at", "period"), VICTORIAN_TOU_PERIODS)
def test_victorian_residential_tou_periods_match_the_source(seed_client, dnsp, tariff, at, period):
    assert current_rate(seed_client, dnsp, tariff, at).json()["period"] == period


VICTORIAN_CER = [
    ("citipower", "CRCER", 0.2781, 0.1933, 0.0327),
    ("powercor", "PRCER", 0.2786, 0.2080, 0.0420),
    ("united_energy", "URCER", 0.2624, 0.2010, 0.0408),
]
# <dnsp>/2026-10-21-pricing-2026-27.pdf Table 4, residential CER, every day, local time:
# peak 4pm to 9pm (Dec-Feb and Jun-Aug at one rate, Mar-May and Sep-Nov at another),
# saver 11am to 4pm, off-peak 9pm to 11am.
CER_PERIODS = [
    ("2026-12-16T15:59:00+11:00", "saver", None),
    ("2026-12-16T16:00:00+11:00", "peak", "high"),
    ("2026-07-15T20:59:00+10:00", "peak", "high"),
    ("2026-11-18T16:00:00+11:00", "peak", "low"),
    ("2027-04-14T18:00:00+10:00", "peak", "low"),
    ("2026-11-18T21:00:00+11:00", "off_peak", None),
    ("2026-11-19T10:59:00+11:00", "off_peak", None),
    ("2026-11-19T11:00:00+11:00", "saver", None),
    ("2026-11-21T12:00:00+11:00", "saver", None),  # a Saturday
    # Season edges of the two peak rates.
    ("2026-08-31T17:00:00+10:00", "peak", "high"),
    ("2026-09-01T17:00:00+10:00", "peak", "low"),
    ("2026-11-30T17:00:00+11:00", "peak", "low"),
    ("2026-12-01T17:00:00+11:00", "peak", "high"),
    ("2027-02-28T17:00:00+11:00", "peak", "high"),
    ("2027-03-01T17:00:00+11:00", "peak", "low"),
    ("2027-05-31T17:00:00+10:00", "peak", "low"),
    ("2027-06-01T17:00:00+10:00", "peak", "high"),
]


@pytest.mark.parametrize(("dnsp", "tariff", "high", "low", "off_peak"), VICTORIAN_CER)
@pytest.mark.parametrize(("at", "period", "season"), CER_PERIODS)
def test_victorian_cer_periods_match_the_source(
    seed_client, dnsp, tariff, high, low, off_peak, at, period, season
):
    body = current_rate(seed_client, dnsp, tariff, at).json()
    rate = {"high": high, "low": low}.get(season) or (
        off_peak if period == "off_peak" else cents(1.00)
    )
    assert (body["period"], body["rate"]) == (period, pytest.approx(rate))


@pytest.mark.parametrize(("dnsp", "tariff", "high", "low", "off_peak"), VICTORIAN_CER)
def test_victorian_cer_export_terms_match_the_source(
    seed_client, dnsp, tariff, high, low, off_peak
):
    """Table 4 and its notes: peak export credit 4pm to 9pm Dec-Feb and Jun-Aug; saver
    export charge 11am to 4pm Sep-May above 1 kWh per day, pooled over the billing period."""
    body = seed_client.get(f"/api/v1/tariffs/{dnsp}/{tariff}").json()
    peaks = {r["season"]: r["season_months"] for r in body["rates"] if r["period"] == "peak"}
    assert peaks == {"high": [1, 2, 6, 7, 8, 12], "low": [3, 4, 5, 9, 10, 11]}
    (export,) = body["export"]
    assert (export["credit_window_start"], export["credit_window_end"]) == ("16:00", "21:00")
    assert export["credit_season_months"] == [1, 2, 6, 7, 8, 12]
    assert (export["charge_window_start"], export["charge_window_end"]) == ("11:00", "16:00")
    assert export["charge_season_months"] == [1, 2, 3, 4, 5, 9, 10, 11, 12]
    assert export["free_threshold_kwh"] == 1
    assert (export["free_threshold_period"], export["free_threshold_rollover"]) == (
        "day",
        "billing_period",
    )
    assert export["days"] == "all"


def test_rcer11_export_windows_match_the_source(seed_client):
    """AusNet workbook, sheet Tariff structures, structure 20, local time, every day."""
    export = seed_client.get("/api/v1/tariffs/ausnet/RCER11").json()["export"][0]
    assert (export["charge_window_start"], export["charge_window_end"]) == ("11:00", "16:00")
    assert (export["credit_window_start"], export["credit_window_end"]) == ("16:00", "21:00")
    assert export["free_threshold_kwh"] == 1  # the basic export level, kWh per day
    assert export["days"] == "all"


# sa-power-networks/2026-10-21-tariff-price-list-2026-27.pdf Table 1 (rates) and
# 2026-10-21-customer-overview-2026-27.pdf Tables 2 and 4 (windows, allowances), 0-30 kW export.
SAPN_SOLAR_SPONGE = ("10:00", "16:00")
SAPN_NOV_MAR = [1, 2, 3, 11, 12]
SAPN_EXPORTS = [
    ("RSR", 0.0075, (None, None), 11.0, None),
    ("BSR", 0.0075, (None, None), 11.0, None),
    ("RTOU", 0.0100, SAPN_SOLAR_SPONGE, 9.0, None),
    ("SBTOU", 0.0100, SAPN_SOLAR_SPONGE, 9.0, None),
    ("MBTOUD", 0.0100, SAPN_SOLAR_SPONGE, 9.0, None),
    ("RESELE", 0.0100, SAPN_SOLAR_SPONGE, 9.0, 0.1322),
    ("SBELE", 0.0100, SAPN_SOLAR_SPONGE, 9.0, 0.1322),
]


@pytest.mark.parametrize(("code", "charge", "window", "free", "credit"), SAPN_EXPORTS)
def test_sapn_exports_match_the_source(seed_client, code, charge, window, free, credit):
    exports = seed_client.get(f"/api/v1/tariffs/sapn/{code}").json()["export"]
    assert len(exports) == 1
    export = exports[0]
    assert export["charge_rate"] == charge
    assert (export["charge_window_start"], export["charge_window_end"]) == window
    assert export["free_threshold_kwh"] == free
    assert export["credit_rate"] == credit
    assert (export["credit_window_start"], export["credit_window_end"]) == (
        ("17:00", "21:00") if credit else (None, None)
    )
    assert export["credit_season_months"] == (SAPN_NOV_MAR if credit else None)
    assert export["days"] == "all"


# ausgrid/2026-10-21-revised-tss-explanatory-statement-2024-29.pdf, time of use tariff:
# from 1 July 2024 peak 3pm-9pm all days, November to March and June to August.
AUSGRID_HIGH_SEASON = {1, 2, 3, 6, 7, 8, 11, 12}


@pytest.mark.parametrize("month", range(1, 13))
def test_ea025_peak_only_in_the_source_high_season(seed_client, month):
    year = 2027 if month < 7 else 2026
    period = current_rate(seed_client, "ausgrid", "EA025", f"{year}-{month:02d}-15T18:00:00")
    assert period.json()["period"] == ("peak" if month in AUSGRID_HIGH_SEASON else "off_peak")


@pytest.mark.parametrize(
    ("hhmm", "period"),
    [("14:59", "off_peak"), ("15:00", "peak"), ("20:59", "peak"), ("21:00", "off_peak")],
)
def test_ea025_peak_window_matches_the_source(seed_client, hhmm, period):
    response = current_rate(seed_client, "ausgrid", "EA025", f"2026-07-18T{hhmm}:00")
    assert response.json()["period"] == period


def test_second_export_row_fails_seed_build():
    seed = full_seed()
    tariff = seed["tariffs"][0]
    tariff["exports"] = [{"credit_rate": 0.07}, {"charge_rate": 0.01}]
    assert_populate_rejects(seed, f"{tariff['dnsp']}/{tariff['code']}: more than one exports row")


# ── The seed check lists every error (#66) ──


def several_errors() -> dict:
    seed = full_seed()
    seed["_file"] = "x.json"
    tariff = seed["tariffs"][0]
    tariff["tariff_class"] = "industrial"
    tariff["rates"][0]["period_name"] = "evening"
    newer = copy.deepcopy(tariff)
    newer["tariff_class"] = "residential"
    newer["rates"][0]["period_name"] = "anytime"
    newer["effective_from"] = "2027-07-01"
    tariff["effective_to"] = "2027-06-30"
    seed["tariffs"].append(newer)
    return seed


def test_check_lists_every_error():
    errors = build_db.check_seed([several_errors()])
    assert {(e.file, e.dnsp, e.code, e.field) for e in errors} == {
        ("x.json", "x", "T", "tariff_class"),
        ("x.json", "x", "T", "period_name"),
        ("x.json", "x", "T", "effective_to"),
    }
    assert all(e.message.startswith("x/T: ") for e in errors)


def test_check_on_the_real_seed_is_empty():
    assert build_db.check_seed(build_db.load_seed_files()) == []


def test_populate_raises_every_error_at_once():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        with pytest.raises(ValueError) as raised:
            populate(session, [several_errors()])
    assert all(word in str(raised.value) for word in ("tariff_class", "period", "must end"))


def test_check_cli_exit_codes(tmp_path, monkeypatch):
    db = tmp_path / "tariffs.db"
    monkeypatch.setattr(build_db, "DB_PATH", db)
    assert build_db.main(["--check"]) == 0
    bad = tmp_path / "bad"
    bad.mkdir()
    seed = several_errors()
    del seed["_file"]
    (bad / "x.json").write_text(json.dumps(seed))
    assert build_db.main(["--check", "--seed-dir", str(bad)]) == 1
    assert not db.exists()


def test_github_output(tmp_path, monkeypatch, capsys):
    bad = tmp_path / "bad"
    bad.mkdir()
    seed = several_errors()
    del seed["_file"]
    (bad / "x.json").write_text(json.dumps(seed))
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert build_db.main(["--check", "--github", "--seed-dir", str(bad)]) == 1
    lines = [ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("::error ")]
    assert len(lines) == 3
    assert all(ln.startswith("::error file=seed/v1/x.json,title=x/T::x/T: ") for ln in lines)
    table = summary.read_text()
    assert "| File | Tariff | Field | Error |" in table
    assert table.count("\n| x.json | x/T |") == 3


def test_unknown_keys_are_all_listed():
    seed = full_seed()
    seed["tariffs"][0]["colour"] = "blue"
    seed["tariffs"][0]["rates"][0]["shade"] = "dark"
    fields = {e.field for e in build_db.check_seed([seed])}
    assert fields == {"colour", "shade"}


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (lambda t: t.update(effective_form=t.pop("effective_from")), "effective_from"),
        (lambda t: t["demand_charges"][0].update(perid=t["demand_charges"][0].pop("period")),
         "period"),
        (lambda t: t.pop("dnsp"), "dnsp"),
    ],
)
def test_missing_required_key_is_an_error_not_a_crash(change, field):
    # Review of 0.13.0: a misspelt key raised KeyError before the check could report it.
    seed = full_seed()
    change(seed["tariffs"][0])
    errors = build_db.check_seed([seed])
    assert field in {e.field for e in errors}
    with pytest.raises(ValueError, match=field):
        build_db.raise_seed_errors([full_seed() | {"tariffs": seed["tariffs"]}])


def test_summary_escapes_every_cell(tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    build_db.report_github([build_db.SeedError("a|b.json", "x", "T", "f|g", "line\nnext | pipe")])
    table = summary.read_text()
    assert "1 error\n" in table
    assert "| a\\|b.json | x/T | f\\|g | line next \\| pipe |" in table


def test_missing_key_does_not_hide_the_other_errors():
    # #120: a misspelt key stopped the check after the key checks.
    seed = full_seed()
    broken = seed["tariffs"][0]
    other = copy.deepcopy(broken)
    other["code"] = "U"
    other["tariff_class"] = "industrial"
    broken["efective_from"] = broken.pop("effective_from")
    seed["tariffs"].append(other)
    seed["_file"] = "x.json"
    errors = build_db.check_seed([seed])
    assert {(e.code, e.field) for e in errors} == {
        ("T", "efective_from"), ("T", "effective_from"), ("U", "tariff_class")
    }


def test_messages_do_not_repeat_the_file():
    # 0.13.0 Validation F4: the file is its own field.
    seed = full_seed() | {"_file": "x.json"}
    seed["tariffs"][0]["colour"] = "blue"
    [error] = build_db.check_seed([seed])
    assert (error.file, error.message) == ("x.json", "x/T: unknown tariff key 'colour'")


def test_invalid_json_is_an_error(tmp_path):
    # 0.13.0 Validation F5: a file that does not parse is reported; the others are still read.
    (tmp_path / "a.json").write_text("{not json")
    (tmp_path / "b.json").write_text(json.dumps(full_seed()))
    seed_files = build_db.load_seed_files(tmp_path)
    errors = build_db.check_seed(seed_files)
    assert [(e.file, e.field) for e in errors] == [("a.json", None)]
    assert errors[0].message.startswith("not valid JSON")


# ── Top-level, DNSP and required value keys (#99) ──


@pytest.mark.parametrize(
    ("change", "dnsp", "field"),
    [
        (lambda s: s.update(tarifs=s.pop("tariffs")), None, "tarifs"),
        (lambda s: s["dnsps"][0].update(time_zone="x"), "x", "time_zone"),
    ],
    ids=["top-level", "dnsp"],
)
def test_unknown_key_outside_a_tariff_is_an_error(change, dnsp, field):
    seed = full_seed() | {"_file": "x.json", "metadata": {}}
    change(seed)
    [error] = build_db.check_seed([seed])
    assert (error.file, error.dnsp, error.field) == ("x.json", dnsp, field)
    assert repr(field) in error.message


@pytest.mark.parametrize("absent", ["removed", "null"])
@pytest.mark.parametrize(
    ("section", "key"),
    [
        ("dnsps", "name"),
        ("dnsps", "timezone"),
        ("tariff", "name"),
        ("tariff", "tariff_type"),
        *(("rates", k) for k in ("rate", "start_time", "end_time")),
        *(("demand_charges", k) for k in ("rate", "unit", "start", "end", "peak_period")),
    ],
)
def test_each_key_the_build_reads_is_required(section, key, absent):
    seed = full_seed() | {"_file": "x.json"}
    tariff = seed["tariffs"][0]
    target = {"dnsps": seed["dnsps"][0], "tariff": tariff}.get(section) or tariff[section][0]
    if absent == "removed":
        del target[key]
    else:
        target[key] = None
    [error] = build_db.check_seed([seed])
    assert (error.file, error.dnsp, error.field) == ("x.json", "x", key)
    assert error.code == (None if section == "dnsps" else "T")
    assert error.message.endswith(f"missing {key}")


def test_a_missing_row_key_names_the_entry_and_leaves_its_other_errors():
    seed = full_seed()
    rates = seed["tariffs"][0]["rates"]
    rates.append({**rates[0], "period_name": "evening"})
    del rates[1]["rate"]
    errors = build_db.check_seed([seed])
    assert {e.field for e in errors} == {"rate", "period_name"}
    assert "x/T: rates entry 2 missing rate" in {e.message for e in errors}


def test_a_zero_rate_is_not_missing():
    seed = full_seed()
    seed["tariffs"][0]["rates"][0]["rate"] = 0
    assert build_db.check_seed([seed]) == []


@pytest.mark.parametrize("export", [{"days": "all"}, {"credit_rate": None, "charge_rate": None}])
def test_an_export_with_no_rate_is_listed_by_the_check(export):
    seed = full_seed()
    seed["tariffs"][0]["exports"] = [export]
    [error] = build_db.check_seed([seed])
    assert (error.code, error.field) == ("T", "credit_rate")


def test_a_tariff_of_an_undeclared_dnsp_is_an_error():
    seed = full_seed()
    seed["tariffs"][0]["dnsp"] = "y"
    [error] = build_db.check_seed([seed])
    assert (error.dnsp, error.code, error.field) == ("y", "T", "dnsp")


def test_a_dnsp_may_be_declared_in_another_file():
    seed = full_seed()
    dnsps = {"dnsps": seed.pop("dnsps")}
    assert build_db.check_seed([seed, dnsps]) == []


# ── Export windows are whole, and on both sides or neither (#101) ──


@pytest.mark.parametrize("kind", ["credit", "charge"])
@pytest.mark.parametrize(("given", "omitted"), [("start", "end"), ("end", "start")])
def test_export_window_with_one_end_fails(kind, given, omitted):
    seed = full_seed()
    seed["tariffs"][0]["exports"] = [{f"{kind}_rate": 0.05, f"{kind}_window_{given}": "10:00"}]
    [error] = build_db.check_seed([seed])
    assert (error.dnsp, error.code, error.field) == ("x", "T", f"{kind}_window_{omitted}")


@pytest.mark.parametrize(("windowed", "bare"), [("credit", "charge"), ("charge", "credit")])
def test_windowless_export_rate_beside_a_windowed_one_fails(windowed, bare):
    seed = full_seed()
    seed["tariffs"][0]["exports"] = [
        {
            "credit_rate": 0.05,
            "charge_rate": 0.01,
            f"{windowed}_window_start": "10:00",
            f"{windowed}_window_end": "15:00",
        }
    ]
    [error] = build_db.check_seed([seed])
    assert (error.dnsp, error.code, error.field) == ("x", "T", f"{bare}_window_start")
    assert f"export {bare} has no window" in error.message


def test_export_rates_with_a_window_each_or_one_rate_with_none_are_accepted():
    seed = full_seed()
    both = {
        "credit_rate": 0.05,
        "credit_window_start": "16:00",
        "credit_window_end": "20:00",
        "charge_rate": 0.01,
        "charge_window_start": "10:00",
        "charge_window_end": "15:00",
    }
    for export in (both, {"credit_rate": 0.05}, {"charge_rate": 0.01}):
        seed["tariffs"][0]["exports"] = [export]
        assert build_db.check_seed([seed]) == []


# ── Codes added in 0.14.0: windows and exports (#106, #109, #110, #111) ──

AEDT, AEST, BRISBANE, ACST, ACDT = "+11:00", "+10:00", "+10:00", "+09:30", "+10:30"
ERGON_TOU_TIMES = [
    ("10:59", "shoulder"), ("11:00", "off_peak"), ("15:59", "off_peak"),
    ("16:00", "peak"), ("20:59", "peak"), ("21:00", "shoulder"), ("00:00", "shoulder"),
]
INTERVAL_7 = [  # AusNet structure 7. 2027-01-13 and 2026-07-15 are Wednesdays, local time.
    ("2027-01-13T11:59:00+11:00", "off_peak", 4.83836),
    ("2027-01-13T12:00:00+11:00", "shoulder", 42.25958),
    ("2027-01-13T14:00:00+11:00", "peak", 47.80297),
    ("2027-01-13T17:59:00+11:00", "peak", 47.80297),
    ("2027-01-13T18:00:00+11:00", "shoulder", 42.25958),
    ("2027-01-13T20:00:00+11:00", "off_peak", 4.83836),
    ("2027-01-16T15:00:00+11:00", "off_peak", 4.83836),  # Saturday
    ("2026-07-15T15:59:00+10:00", "off_peak", 4.83836),
    ("2026-07-15T16:00:00+10:00", "peak", 37.41486),
    ("2026-07-15T20:00:00+10:00", "off_peak", 4.83836),
    ("2026-10-14T16:00:00+11:00", "off_peak", 4.83836),  # neither season
]
NEW_CODE_PERIODS = [
    *(
        ("ergon", code, f"2026-08-15T{hhmm}:00{BRISBANE}", period)  # a Saturday: daily windows
        for code in ("ERTOUET1", "WRTOUET1", "MRTOUET4", "ERTDEMT1", "WRTDEMT1", "MRTDEMT4")
        for hhmm, period in ERGON_TOU_TIMES
    ),
    *(("ausnet", code, at, period) for code in ("NSP20", "NSP23") for at, period, _ in INTERVAL_7),
    # NEE24, structure 4: 8:00 to 20:00 Monday to Friday
    ("ausnet", "NEE24", f"2026-08-12T08:00:00{AEST}", "peak"),
    ("ausnet", "NEE24", f"2026-08-12T20:00:00{AEST}", "off_peak"),
    ("ausnet", "NEE24", f"2026-08-15T12:00:00{AEST}", "off_peak"),
    ("ausnet", "NASS11S", f"2026-08-12T11:00:00{AEST}", "solar_soak"),
    ("ausnet", "NASS11S", f"2026-08-12T16:00:00{AEST}", "peak"),
    ("ausnet", "NASS11S", f"2026-08-12T21:00:00{AEST}", "off_peak"),
    # Dedicated circuits, structures 9 to 11
    ("ausnet", "NEE30", f"2026-08-12T23:00:00{AEST}", "controlled_load"),
    ("ausnet", "NEE30", f"2026-08-12T13:00:00{AEST}", "none"),
    ("ausnet", "NEE31", f"2026-08-12T13:00:00{AEST}", "controlled_load"),
    ("ausnet", "NEE31", f"2026-08-12T16:00:00{AEST}", "none"),
    ("ausnet", "NEE32", f"2026-08-12T20:00:00{AEST}", "controlled_load"),
    ("ausnet", "NEE32", f"2026-08-12T08:00:00{AEST}", "none"),
    # BLNT3AL: PSO-Int
    ("essential", "BLNT3AL", f"2026-08-12T07:00:00{AEST}", "shoulder"),
    ("essential", "BLNT3AL", f"2026-08-12T17:00:00{AEST}", "peak"),
    ("essential", "BLNT3AL", f"2026-08-12T20:00:00{AEST}", "shoulder"),
    ("essential", "BLNT3AL", f"2026-08-12T22:00:00{AEST}", "off_peak"),
    ("essential", "BLNT3AL", f"2026-08-15T17:00:00{AEST}", "off_peak"),
    # 015: times in AEST, so an hour later on the clock in January
    ("evoenergy", "015", f"2026-08-15T07:00:00{AEST}", "peak"),
    ("evoenergy", "015", f"2026-08-15T09:00:00{AEST}", "shoulder"),
    ("evoenergy", "015", f"2026-08-15T17:00:00{AEST}", "peak"),
    ("evoenergy", "015", f"2026-08-15T20:00:00{AEST}", "shoulder"),
    ("evoenergy", "015", f"2026-08-15T22:00:00{AEST}", "off_peak"),
    ("evoenergy", "015", f"2027-01-13T07:30:00{AEDT}", "off_peak"),
    ("sapn", "RTOUNE", f"2027-01-13T10:00:00{ACDT}", "solar_sponge"),
    ("sapn", "RESELENE", f"2027-01-13T17:00:00{ACDT}", "peak"),
    # CL: Table 3, times in ACST, so an hour later on the clock in January
    ("sapn", "CL", f"2026-08-12T23:30:00{ACST}", "off_peak"),
    ("sapn", "CL", f"2026-08-12T06:30:00{ACST}", "peak"),
    ("sapn", "CL", f"2026-08-12T09:30:00{ACST}", "solar_sponge"),
    ("sapn", "CL", f"2026-08-12T16:30:00{ACST}", "peak"),
    ("sapn", "CL", f"2027-01-13T10:00:00{ACDT}", "peak"),
    ("sapn", "CL", f"2027-01-13T10:30:00{ACDT}", "solar_sponge"),
]


@pytest.mark.parametrize(("dnsp", "code", "at", "period"), NEW_CODE_PERIODS)
def test_new_code_periods_match_the_source(seed_client, dnsp, code, at, period):
    assert current_rate(seed_client, dnsp, code, at).json()["period"] == period


@pytest.mark.parametrize(("at", "period", "rate"), INTERVAL_7)
def test_nsp20_summer_and_winter_rates_match_the_source(seed_client, at, period, rate):
    body = current_rate(seed_client, "ausnet", "NSP20", at).json()
    assert body["rate"] == pytest.approx(cents(rate), abs=SEED_ROUNDING), period


def test_blnrex2_export_terms_match_the_source(seed_client):
    """Price list p 1 and section 4, EXP: every day, 7.5 kWh times the days in the bill."""
    [export] = seed_client.get("/api/v1/tariffs/essential/BLNREX2").json()["export"]
    assert (export["charge_window_start"], export["charge_window_end"]) == ("10:00", "15:00")
    assert (export["credit_window_start"], export["credit_window_end"]) == ("17:00", "20:00")
    assert (export["free_threshold_kwh"], export["free_threshold_period"]) == (7.5, "day")
    assert export["free_threshold_rollover"] == "billing_period"
    assert export["days"] == "all"
    assert export["credit_season_months"] is None and export["charge_season_months"] is None


@pytest.mark.parametrize("code", ["RSRNE", "RTOUNE", "RESELENE"])
def test_sapn_over_30_kw_codes_have_no_export_tariff(seed_client, code):
    assert seed_client.get(f"/api/v1/tariffs/sapn/{code}").json()["export"] == []
