"""The times a tariff's demand charges measure demand in a range."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.v2.clock import Clock, Span, spans_on
from app.v2.generated.models import (
    DemandCharge,
    DemandChargeWindows,
    DemandTerms,
    DemandWindow,
    Tariff,
    TimeSpan,
)
from app.v2.pricing import charge_groups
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
    charge: list[DemandCharge], clock: Clock, start: datetime, end: datetime
) -> list[Span]:
    """When any entry of the charge applies in [start, end), cut to it."""
    found = []
    day, last = clock.wall(start).date(), clock.wall(end).date()
    while day <= last:
        for entry in charge:
            found += [(max(s, start), min(e, end)) for s, e in spans_on(entry, clock, day)]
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


def merge(parts: list[tuple[datetime, datetime, float]]) -> list[tuple[datetime, datetime, float]]:
    """One timeline: the highest rate covering each stretch, neighbours joined at one rate."""
    edges = sorted({edge for start, end, _ in parts for edge in (start, end)})
    merged: list[tuple[datetime, datetime, float]] = []
    for lo, hi in zip(edges, edges[1:]):
        rates = [rate for start, end, rate in parts if start <= lo and hi <= end]
        if not rates:
            continue
        if merged and merged[-1][1:] == (lo, max(rates)):
            merged[-1] = (merged[-1][0], hi, max(rates))
        else:
            merged.append((lo, hi, max(rates)))
    return merged


def in_range(
    dnsp: Distributor, history: list[Tariff], start: datetime, end: datetime
) -> tuple[list[DemandWindow], list[DemandChargeWindows]]:
    """The merged timeline, and each charge with its own windows, over [start, end).

    Each local date uses the version in effect on it. A charge that is the same in two versions
    is one entry, and one that changes is an entry for each. Raises NoVersionError.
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
            for charge in charge_groups(tariff):
                key = repr(charge)
                found.setdefault(key, (charge[0], []))[1].extend(
                    _charge_spans(charge, clock, lo, hi)
                )
        day += ONE_DAY

    charges = [(entry, join(spans)) for entry, spans in found.values() if spans]
    charges.sort(key=lambda found: (-found[0].rate, found[0].start or "", found[1][0]))

    def local(span_start: datetime, span_end: datetime) -> dict[str, datetime]:
        return {"start": span_start.astimezone(zone), "end": span_end.astimezone(zone)}

    parts = [(s, e, entry.rate) for entry, spans in charges for s, e in spans]
    return (
        [DemandWindow(**local(s, e), rate=rate) for s, e, rate in merge(parts)],
        [
            DemandChargeWindows(
                **{name: getattr(entry, name) for name in DemandTerms.model_fields},
                months=entry.months,
                windows=[TimeSpan(**local(s, e)) for s, e in spans],
            )
            for entry, spans in charges
        ],
    )
