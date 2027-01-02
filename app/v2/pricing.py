"""What a tariff charges at one moment, and what a peak demand costs."""

from datetime import datetime

from app.v2.clock import Clock, any_applies, times
from app.v2.generated.models import (
    BilledPeak,
    Circuit,
    Days,
    DemandCharge,
    ExportPrice,
    PriceWindow,
    Rate,
    Tariff,
)

DAYS_A_MONTH = 30
# Days of each kind in a month of that length.
DAYS_IN_MONTH = {
    Days.all: float(DAYS_A_MONTH),
    Days.weekdays: DAYS_A_MONTH * 5 / 7,
    Days.weekends: DAYS_A_MONTH * 2 / 7,
}


def rates_at(tariff: Tariff, clock: Clock, instant: datetime) -> list[Rate]:
    """The rate of each circuit supplied, or every block of a block tariff.

    An all-day window gives way to a timed one of its own circuit.
    """
    found = []
    for circuit in Circuit:
        rates = [rate for rate in tariff.rates if rate.circuit == circuit]
        timed, all_day = (
            [
                rate for rate in rates
                if any_applies(
                    (w for w in rate.windows if (w.start is not None) is has_times), clock, instant
                )
            ]
            for has_times in (True, False)
        )  # fmt: skip
        found += timed or all_day
    return found


def billed_in(charge: DemandCharge, month: int) -> bool:
    """Whether the charge is on the bill of `month`: its own months, or those it measures in."""
    if charge.billed_months is not None:
        return month in charge.billed_months
    return any(window.months is None or month in window.months for window in charge.windows)


def charged_demand(charge: DemandCharge, peak: float) -> float:
    """The demand billed for a peak: at least the minimum, and only what is above the threshold."""
    billed = max(peak, charge.minimum or 0.0)
    if charge.above is None:
        return billed
    return max(0.0, round(billed - charge.above, 9))  # 8.6 - 8.5 is 0.1, not 0.0999999999999996.


def monthly_rate(charge: DemandCharge) -> float:
    """$ per unit of charged demand for a month. A daily peak is billed every day."""
    return charge.rate * (DAYS_A_MONTH if charge.billed_peak == BilledPeak.day else 1)


def demand_charges_at(tariff: Tariff, clock: Clock, instant: datetime) -> list[DemandCharge]:
    """Every demand charge billed in the month of `instant`, highest rate first."""
    month = clock.wall(instant).month
    return [
        charge.model_copy(update={"active": any_applies(charge.windows, clock, instant)})
        for charge in tariff.demand_charges
        if billed_in(charge, month)
    ]


def exports_at(tariff: Tariff, clock: Clock, instant: datetime) -> list[ExportPrice]:
    """The export prices that apply, at most one credit and one charge."""
    return [price for price in tariff.exports if any_applies(price.windows, clock, instant)]


def _hours_a_day(window: PriceWindow) -> float:
    return sum(
        (24.0 if end is None else end.hour + end.minute / 60) - (start.hour + start.minute / 60)
        for start, end in times(window)
    )


def window_hours(charge: DemandCharge) -> float:
    """The hours a charge's windows run in a month in season.

    The seed check holds the windows of a charge to the same months, and apart from each other.
    """
    return sum(_hours_a_day(window) * DAYS_IN_MONTH[window.days] for window in charge.windows)
