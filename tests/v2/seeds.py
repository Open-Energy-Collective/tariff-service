"""Small valid seed parts for the v2 tests. The values are made up."""

from copy import deepcopy

ALL_DAY = {"start": None, "end": None, "days": "all", "public_holidays": None, "months": None}


def at(start: str | None, end: str | None, days: str = "all", holidays: str | None = None,
       months: list[int] | None = None) -> dict:
    return {"start": start, "end": end, "days": days, "public_holidays": holidays,
            "months": months}


def _windows(given: dict | list[dict]) -> list[dict]:
    return given if isinstance(given, list) else [given]


def rate(window: dict | list[dict] = ALL_DAY, period: str = "anytime", price: float = 0.1,
         circuit: str = "general", block: dict | None = None) -> dict:
    return {"circuit": circuit, "period": period, "rate": price, "block": block,
            "windows": _windows(window)}


def block(from_kwh: float, to_kwh: float | None, per: str = "day") -> dict:
    return {"from_kwh": from_kwh, "to_kwh": to_kwh, "per": per}


def demand(window: dict | list[dict], price: float = 5.0, period: str = "peak", **changes) -> dict:
    return {"period": period, "rate": price, "unit": "kW", "measurement_method": "30min_avg",
            "billed_peak": "month", "above": None, "minimum": None, "billed_months": None,
            "windows": _windows(window), **changes}


def export(export_type: str, window: dict | list[dict] = ALL_DAY, price: float = 0.02,
           allowance=None) -> dict:
    return {"export_type": export_type, "rate": price, "allowance": allowance,
            "windows": _windows(window)}


FREE = {"kwh": 9, "per": "day", "rollover": "none"}


def tariff(**changes) -> dict:
    return {
        "dnsp": "acme", "code": "T1", "name": "Flat", "tariff_type": "flat",
        "tariff_class": "residential", "closed_to_new_customers": False,
        "version": 1, "effective_from": "2026-07-01", "prices_expected_until": "2027-07-01",
        "time_basis": "local", "daily_supply_charge": 0.5,
        "daily_metering_charge": None, "rates": [rate()],
        "demand_charges": [], "exports": [], "source_url": "https://example.org/prices",
        "last_verified": "2026-07-20T00:00:00+10:00", **changes,
    }  # fmt: skip


DNSP = {"code": "acme", "name": "Acme", "state": "NSW", "timezone": "Australia/Sydney"}


def seed_file(*tariffs: dict, dnsps: list[dict] | None = None) -> list[dict]:
    return deepcopy([{"_file": "acme.json", "metadata": {}, "tariffs": list(tariffs),
                      "dnsps": [DNSP] if dnsps is None else dnsps}])
