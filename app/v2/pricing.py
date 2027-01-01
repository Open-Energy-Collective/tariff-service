"""What a tariff charges at one moment, and what a peak demand costs."""

from datetime import datetime

from app.v2.clock import Clock, applies, times
from app.v2.generated.models import (
    Circuit,
    Days,
    DemandCharge,
    DemandChargeNow,
    ExportPrice,
    PriceWindow,
    Rate,
    Tariff,
)

# Days of each kind in a 30-day month.
DAYS_IN_MONTH = {Days.all: 30.0, Days.weekdays: 30 * 5 / 7, Days.weekends: 30 * 2 / 7}


def rates_at(tariff: Tariff, clock: Clock, instant: datetime) -> list[Rate]:
    """The rate of each circuit supplied, or every block of a block tariff.

    An all-day rate gives way to a timed one of its own circuit.
    """
    applying = [rate for rate in tariff.rates if applies(rate, clock, instant)]
    found = []
    for circuit in Circuit:
        rates = [rate for rate in applying if rate.circuit == circuit]
        found += [rate for rate in rates if rate.start is not None] or rates
    return found


def demand_charges_at(tariff: Tariff, clock: Clock, instant: datetime) -> list[DemandChargeNow]:
    """Every demand charge billed in the month of `instant`, highest rate first."""
    month = clock.wall(instant).month
    return [
        DemandChargeNow(**dict(charge), active=applies(charge, clock, instant))
        for charge in tariff.demand_charges
        if month in (charge.billed_months or charge.months or (month,))
    ]


def exports_at(tariff: Tariff, clock: Clock, instant: datetime) -> list[ExportPrice]:
    """The export prices that apply, at most one credit and one charge."""
    return [price for price in tariff.exports if applies(price, clock, instant)]


def charge_groups(tariff: Tariff) -> list[list[DemandCharge]]:
    """The demand charges, each as its entries: those with its period and months.

    Highest rate first, as the tariff holds them. The seed check holds the entries of a charge
    to the same terms.
    """
    groups: dict[tuple, list[DemandCharge]] = {}
    for charge in tariff.demand_charges:
        key = (charge.period, tuple(sorted(charge.months or ())))
        groups.setdefault(key, []).append(charge)
    return list(groups.values())


def _hours_a_day(window: PriceWindow) -> float:
    return sum(
        (24.0 if end is None else end.hour + end.minute / 60) - (start.hour + start.minute / 60)
        for start, end in times(window)
    )


def window_hours(charge: list[DemandCharge]) -> float:
    """The hours a charge's windows run in a 30-day month."""
    return sum(_hours_a_day(entry) * DAYS_IN_MONTH[entry.days] for entry in charge)
