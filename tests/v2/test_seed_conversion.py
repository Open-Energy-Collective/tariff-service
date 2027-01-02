"""Every tariff v1 serves is in the v2 seed with the same prices, windows and dates (#153).

Read back from v2 to v1's fields, so this states the mapping of the design on its own. The
file goes when v1 does.
"""

import json
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parents[2] / "seed"
V2_ONLY = {("endeavour", "N61"), ("ausnet", "NEE19"), ("ausnet", "NAST17")}
SAME_FIELDS = (
    "dnsp", "code", "name", "tariff_class", "time_basis", "effective_from", "effective_to",
    "prices_expected_until", "daily_supply_charge", "source_url", "last_verified", "verified_by",
    "notes",
)  # fmt: skip


def _tariffs(folder: Path) -> dict[tuple[str, str, str], dict]:
    found = {}
    for path in sorted(folder.glob("*.json")):
        for tariff in json.loads(path.read_text(encoding="utf-8"))["tariffs"]:
            key = (tariff["dnsp"], tariff["code"], tariff["effective_from"])
            assert key not in found
            found[key] = tariff
    return found


V1, V2 = _tariffs(SEED / "v1"), _tariffs(SEED)


def _months(months: list[int] | None) -> tuple[int, ...] | None:
    return tuple(months) if months else None


def _window(start, end, days, public_holidays, months) -> tuple:
    """A v1 window. Midnight to midnight, and no times at all, both mean all day."""
    if start == end:
        start = end = None
    return start, end, days or "all", public_holidays, _months(months)


def _v2_window(row: dict) -> tuple:
    names = ("start", "end", "days", "public_holidays")
    return *(row[name] for name in names), _months(row["months"])


def _each_window(prices: list[dict]):
    """(price, window) for every window: what v1 held as a row of its own."""
    return [(price, _v2_window(window)) for price in prices for window in price["windows"]]


def _sorted(rows) -> list:
    return sorted(rows, key=repr)


def test_the_same_tariffs_are_seeded():
    assert len(V1) == 143
    assert {key for key in V2 if key[:2] not in V2_ONLY} == set(V1)


def test_the_same_distributors_are_seeded():
    def dnsps(folder: Path) -> dict:
        files = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]
        return {d["code"]: d for data in files for d in data["dnsps"]}

    assert dnsps(SEED) == dnsps(SEED / "v1")


@pytest.mark.parametrize("key", V1, ids="/".join)
def test_every_price_and_window_is_v1s(key):
    old, new = V1[key], V2[key]
    assert {f: new.get(f) for f in SAME_FIELDS} == {f: old.get(f) for f in SAME_FIELDS}
    assert new["closed_to_new_customers"] is old.get("closed_to_new_customers", False)

    names = {"saver": "solar_soak", "solar_sponge": "solar_soak", "controlled_load": "anytime",
             "block_1": "anytime", "block_2": "anytime"}
    circuit = "controlled_load" if old["tariff_type"] == "controlled_load" else "general"
    assert _sorted(
        (r["circuit"], r["period"], r["rate"], *window) for r, window in _each_window(new["rates"])
    ) == _sorted(
        (circuit, names.get(r["period_name"], r["period_name"]), r["rate"],
         *_window(r["start_time"], r["end_time"], r.get("days"), r.get("public_holidays"),
                  r.get("season_months")))
        for r in old["rates"]
    )  # fmt: skip

    terms = ("period", "rate", "unit")
    # v1's 30min_max is the 30-minute average too. Power and Water states no interval.
    methods = {"30min_max": "monthly_peak" if old["dnsp"] == "powerwater" else "30min_avg"}
    assert _sorted(
        (*(c[t] for t in terms), c["measurement_method"], c["billed_peak"],
         _months(c["billed_months"]), *window)
        for c, window in _each_window(new["demand_charges"])
    ) == _sorted(
        (*(c[t] for t in terms), methods.get(c["measurement_method"], c["measurement_method"]),
         c["peak_period"], _months(c.get("billed_months")),
         *_window(c["start"], c["end"], c.get("days"), c.get("public_holidays"), c.get("months")))
        for c in old["demand_charges"]
    )  # fmt: skip

    expected = []
    for row in old["exports"]:
        for kind in ("credit", "charge"):
            if row.get(f"{kind}_rate") is None:
                continue
            free = None
            if kind == "charge" and row.get("free_threshold_kwh") is not None:
                free = tuple(row[f"free_threshold_{k}"] for k in ("kwh", "period", "rollover"))
            expected.append((
                kind, row[f"{kind}_rate"], free,
                *_window(row.get(f"{kind}_window_start"), row.get(f"{kind}_window_end"),
                         row.get("days"), row.get("public_holidays"),
                         row.get(f"{kind}_season_months")),
            ))  # fmt: skip
    assert _sorted(
        (e["export_type"], e["rate"],
         e["allowance"] and tuple(e["allowance"][k] for k in ("kwh", "per", "rollover")),
         *window)
        for e, window in _each_window(new["exports"])
    ) == _sorted(expected)  # fmt: skip

    if old["tariff_type"] == "tou_export":
        assert new["tariff_type"] == ("tou" if old["rates"] else "export")
    else:
        assert new["tariff_type"] == old["tariff_type"]


def test_a_price_that_applies_at_two_times_is_one_entry():
    sections = ("rates", "demand_charges", "exports")
    entries = [price for tariff in V2.values() for name in sections for price in tariff[name]]
    assert (sum(len(price["windows"]) for price in entries), len(entries)) == (399, 372)


@pytest.mark.parametrize(
    ("name", "step", "per"),
    [("endeavour/N90", 30000, "quarter"), ("evoenergy/020", 60, "day"),
     ("evoenergy/030", 165, "day")],
)  # fmt: skip
def test_a_block_has_its_size(name, step, per):
    """Sizes from each distributor's 2026-27 price list."""
    rates = V2[*name.split("/"), "2026-07-01"]["rates"]
    assert [r["block"] for r in rates] == [
        {"from_kwh": 0, "to_kwh": step, "per": per}, {"from_kwh": step, "to_kwh": None, "per": per},
    ]  # fmt: skip
