"""Small valid seed parts for the v2 tests. The values are made up."""

from copy import deepcopy

ALL_DAY = {"start": None, "end": None, "days": "all", "public_holidays": None, "months": None}


def at(start: str | None, end: str | None, days: str = "all", holidays: str | None = None,
       months: list[int] | None = None) -> dict:
    return {"start": start, "end": end, "days": days, "public_holidays": holidays,
            "months": months}


def rate(window: dict = ALL_DAY, period: str = "anytime", price: float = 0.1,
         circuit: str = "general") -> dict:
    return {"circuit": circuit, "period": period, "rate": price, **window}


def demand(window: dict, price: float = 5.0, period: str = "peak", **changes) -> dict:
    return {"period": period, "rate": price, "unit": "kW", "measurement_method": "30min_avg",
            "peak_measured_over": "month", "billed_months": None, **window, **changes}


def export(kind: str, window: dict = ALL_DAY, price: float = 0.02, allowance=None) -> dict:
    return {"kind": kind, "rate": price, "allowance": allowance, **window}


FREE = {"kwh": 9, "per": "day", "rollover": "none"}


def tariff(**changes) -> dict:
    return {
        "dnsp": "acme", "code": "T1", "name": "Flat", "tariff_type": "flat",
        "tariff_class": "residential", "closed_to_new_customers": False,
        "effective_from": "2026-07-01", "prices_expected_until": "2027-07-01",
        "time_basis": "local", "daily_supply_charge": 0.5, "rates": [rate()],
        "demand_charges": [], "exports": [], "source_url": "https://example.org/prices",
        "last_verified": "2026-07-20T00:00:00+10:00", **changes,
    }  # fmt: skip


DNSP = {"code": "acme", "name": "Acme", "state": "NSW", "timezone": "Australia/Sydney"}


def seed_file(*tariffs: dict, dnsps: list[dict] | None = None) -> list[dict]:
    return deepcopy([{"_file": "acme.json", "metadata": {}, "tariffs": list(tariffs),
                      "dnsps": [DNSP] if dnsps is None else dnsps}])
