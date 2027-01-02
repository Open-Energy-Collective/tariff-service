"""The times a tariff's demand charges measure demand in a range."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.v2.clock import Clock, Span, spans_on
from app.v2.generated.models import DemandCharge, DemandWindow, Tariff
from app.v2.store import Distributor

ONE_DAY = timedelta(days=1)


class NoVersionError(Exception):
    """A local date in the range has no version in effect."""

    def __init__(self, day: date) -> None:
        super().__init__(day.isoformat())


def _in_effect(history: list[Tariff], day: date) -> Tariff:
    for tariff in history:
        ended = tariff.effective_to is not None and tariff.effective_to <= day
        if tariff.effective_from <= day and not ended:
            return tariff
    raise NoVersionError(day)


def _charge_spans(
    charge: DemandCharge, clock: Clock, start: datetime, end: datetime
) -> list[Span]:
    """When any window of the charge applies in [start, end), cut to it."""
    found = []
    day, last = clock.wall(start).date(), clock.wall(end).date()
    while day <= last:
        for window in charge.windows:
            found += [(max(s, start), min(e, end)) for s, e in spans_on(window, clock, day)]
        day += ONE_DAY
    return [(s, e) for s, e in found if s < e]


def join(spans: list[Span]) -> list[Span]:
    """Sorted, with the spans that touch or overlap made one."""
    joined: list[Span] = []
    for start, end in sorted(spans):
        if joined and start <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(end, joined[-1][1]))
        else:
            joined.append((start, end))
    return joined


def in_range(
    dnsp: Distributor, history: list[Tariff], start: datetime, end: datetime
) -> list[DemandWindow]:
    """When each demand charge measures demand in [start, end), in time order.

    Each local date uses the version in effect on it. A charge that is the same in two versions
    runs on, and one that changes starts again. Raises NoVersionError.
    """
    zone = ZoneInfo(dnsp.timezone)
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    found: dict[str, tuple[DemandCharge, list[Span]]] = {}
    day, last = start.astimezone(zone).date(), end.astimezone(zone).date()
    while day <= last:
        midnight, following = (
            datetime(d.year, d.month, d.day, tzinfo=zone).astimezone(UTC)
            for d in (day, day + ONE_DAY)
        )
        lo, hi = max(start, midnight), min(end, following)
        if lo < hi:
            tariff = _in_effect(history, day)
            clock = Clock(zone, tariff.time_basis, dnsp.state.value)
            for charge in tariff.demand_charges:
                spans = found.setdefault(repr(charge), (charge, []))[1]
                spans += _charge_spans(charge, clock, lo, hi)
        day += ONE_DAY

    windows = [(s, e, charge) for charge, spans in found.values() for s, e in join(spans)]
    windows.sort(key=lambda window: (window[0], -window[2].rate))
    return [
        DemandWindow(start=s.astimezone(zone), end=e.astimezone(zone), demand_charge=charge)
        for s, e, charge in windows
    ]
