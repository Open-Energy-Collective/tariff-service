"""When a price applies: the clock a tariff is written on, and its windows on that clock."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from zoneinfo import ZoneInfo

from app.v2.generated.models import Days, PriceWindow, PublicHolidays, TimeBasis
from app.v2.holidays import is_public_holiday

SATURDAY = 5
MIDNIGHT = time(0)
SUMMER_TIME_CHANGES = time(2)
# Wider than any UTC offset, so it bounds the instants a wall time can fall on.
_OFFSET_BOUND = timedelta(hours=15)

Span = tuple[datetime, datetime]


def utcnow() -> datetime:
    """The current instant. Tests replace it."""
    return datetime.now(UTC)


def _standard_offset(moment: datetime) -> timedelta:
    """The zone's offset at `moment` with daylight saving removed."""
    return moment.utcoffset() - moment.dst()


@cache
def _last_sunday(year: int, month: int) -> date:
    """Of a month with 31 days, as March and October are."""
    last = date(year, month, 31)
    return last - timedelta(days=last.isoweekday() % 7)


def _is_summer_time(standard: datetime) -> bool:
    """Whether a meter on Summer Time is an hour ahead, at a naive standard time.

    From 2 am on the last Sunday in October to 2 am, which it reads as 3 am, on the last Sunday in
    March. Daylight saving starts earlier and ends later.
    """
    starts, ends = (
        datetime.combine(_last_sunday(standard.year, month), SUMMER_TIME_CHANGES)
        for month in (10, 3)
    )
    return standard < ends or standard >= starts


@dataclass(frozen=True)
class Clock:
    """The clock a tariff's times, days, months and holidays are read on."""

    zone: ZoneInfo
    basis: TimeBasis
    state: str

    def offset(self, instant: datetime) -> timedelta:
        """How far this clock runs ahead of UTC at `instant`, which must be aware."""
        zoned = instant.astimezone(self.zone)
        if self.basis == TimeBasis.local:
            return zoned.utcoffset()
        offset = _standard_offset(zoned)
        if self.basis == TimeBasis.summer_time:
            standard = (instant.astimezone(UTC) + offset).replace(tzinfo=None)
            if _is_summer_time(standard):
                offset += timedelta(hours=1)
        return offset

    def wall(self, instant: datetime) -> datetime:
        """The naive time this clock shows at `instant`, which must be aware."""
        if instant.utcoffset() is None:
            raise ValueError("instant must be timezone aware")
        return (instant.astimezone(UTC) + self.offset(instant)).replace(tzinfo=None)

    def spans(self, day: date, start: time, end: time | None) -> list[Span]:
        """Every instant at which wall() reads `day` at a time in [start, end), as UTC spans.

        `end` None is the next midnight. This is wall() inverted, so a window matched here
        covers exactly the instants applies() accepts: a time the clock skips at a daylight
        saving start yields no instant, and a time it repeats at the end yields both. The
        spans are sorted, disjoint and half-open.
        """
        lo = datetime.combine(day, start)
        hi = datetime.combine(day + timedelta(days=1) if end is None else day, end or MIDNIGHT)
        found: list[Span] = []
        for p0, p1, off in self._pieces(lo - _OFFSET_BOUND, hi + _OFFSET_BOUND):
            s, e = max(p0, lo - off), min(p1, hi - off)
            if s >= e:
                continue
            if found and found[-1][1] == s:
                found[-1] = (found[-1][0], e)
            else:
                found.append((s, e))
        return [(s.replace(tzinfo=UTC), e.replace(tzinfo=UTC)) for s, e in found]

    def _pieces(self, lo: datetime, hi: datetime) -> list[tuple[datetime, datetime, timedelta]]:
        """Naive UTC [lo, hi) cut where offset() changes, each piece with its offset.

        Probes hourly and bisects to the microsecond, so it assumes the offset changes at
        most once in any hour, as in every Australian zone.
        """

        def off(moment: datetime) -> timedelta:
            return self.offset(moment.replace(tzinfo=UTC))

        pieces = []
        p0, o0, t = lo, off(lo), lo
        while t < hi:
            probe = min(t + timedelta(hours=1), hi)
            if off(probe) == o0:
                t = probe
                continue
            a, b = t, probe  # off(a) == o0 != off(b)
            while b - a > timedelta(microseconds=1):
                mid = a + (b - a) // 2
                a, b = (mid, b) if off(mid) == o0 else (a, mid)
            pieces.append((p0, b, o0))
            p0, o0, t = b, off(b), b
        pieces.append((p0, hi, o0))
        return pieces


def runs_on(
    days: Days, public_holidays: PublicHolidays | None, *, weekend: bool, holiday: bool
) -> bool:
    """Whether a price with these days applies on a day of this kind.

    `all` runs every day. On a holiday, `excluded` switches the price off, and `included`
    switches a weekend price on. Every other case follows the day of the week.
    """
    if days == Days.all:
        return True
    if holiday and public_holidays == PublicHolidays.excluded:
        return False
    if holiday and public_holidays == PublicHolidays.included and days == Days.weekends:
        return True
    return weekend == (days == Days.weekends)


def _runs_on_date(window: PriceWindow, day: date, state: str) -> bool:
    """Whether the window's months, days and holiday rule take in `day`."""
    if window.months is not None and day.month not in window.months:
        return False
    return runs_on(
        window.days,
        window.public_holidays,
        weekend=day.weekday() >= SATURDAY,
        holiday=is_public_holiday(state, day),
    )


def times(window: PriceWindow) -> list[tuple[time, time | None]]:
    """The window's [start, end) parts within one date. An end of None is midnight."""
    if window.start is None or window.end is None:
        return [(MIDNIGHT, None)]
    start, end = time.fromisoformat(window.start), time.fromisoformat(window.end)
    if start < end:
        return [(start, end)]
    return [(start, None)] if end == MIDNIGHT else [(MIDNIGHT, end), (start, None)]


def applies(window: PriceWindow, clock: Clock, instant: datetime) -> bool:
    """Whether the price applies at `instant`, judged on `clock`.

    The date comes from the clock too, so each date of an overnight window is judged alone.
    """
    wall = clock.wall(instant)
    if not _runs_on_date(window, wall.date(), clock.state):
        return False
    now = wall.time()
    return any(start <= now and (end is None or now < end) for start, end in times(window))


def any_applies(windows: Iterable[PriceWindow], clock: Clock, instant: datetime) -> bool:
    """Whether a price with these windows applies at `instant`."""
    return any(applies(window, clock, instant) for window in windows)


def spans_on(window: PriceWindow, clock: Clock, day: date) -> list[Span]:
    """When the price applies on one date of `clock`, as UTC spans that stay in the date."""
    if not _runs_on_date(window, day, clock.state):
        return []
    return [span for start, end in times(window) for span in clock.spans(day, start, end)]
