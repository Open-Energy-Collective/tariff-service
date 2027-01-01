"""Rate calculation business logic.

Determines current tariff period and calculates demand surcharges.
"""

import json
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from app.v1.models.tariff import Tariff, TariffDemandCharge
from app.v1.services.window_match import (
    TariffClock,
    clock_for,
    day_applies,
    parse_time,
    window_applies,
)

NO_RATE_IN_EFFECT: tuple[str, None] = ("none", None)
CONSUMPTION_BLOCK_PREFIX = "block_"


def is_season_match(season_months: str | None, month: int) -> bool:
    """Check if the current month is in the season months."""
    if season_months is None:
        return True
    months = json.loads(season_months)
    return month in months


def _stored_months(stored: str | None) -> list[int] | None:
    """Decode a JSON month list from the database; None means all year."""
    return None if stored is None else json.loads(stored)


def get_current_rate(tariff: Tariff, instant: datetime) -> tuple[str, float | None]:
    """Determine which rate period applies at an aware instant, on the tariff's clock.

    Returns:
        Tuple of (period_name, rate_per_kwh). NO_RATE_IN_EFFECT when no rate
        applies at that time, or when the rate depends on consumption.
    """
    if any(rate.period_name.startswith(CONSUMPTION_BLOCK_PREFIX) for rate in tariff.rates):
        return NO_RATE_IN_EFFECT

    clock = clock_for(tariff)
    catchall_rate = None
    for rate in tariff.rates:
        if not window_applies(
            rate.start_time,
            rate.end_time,
            rate.days,
            rate.public_holidays,
            _stored_months(rate.season_months),
            clock,
            instant,
        ):
            continue
        if parse_time(rate.start_time) == parse_time(rate.end_time):
            # "Applies at all other times" catch-all, only used if no specific
            # window matches, regardless of row iteration order.
            catchall_rate = rate
            continue
        return rate.period_name, rate.rate

    if catchall_rate is not None:
        return catchall_rate.period_name, catchall_rate.rate

    return NO_RATE_IN_EFFECT


def demand_charge_order(charge: TariffDemandCharge) -> tuple[float, str]:
    """Sort key for listing demand charges: highest rate first, then earliest start."""
    return (-charge.rate, charge.start)


def charge_groups(tariff: Tariff) -> list[list[TariffDemandCharge]]:
    """The demand charges of a tariff version, each as its rows.

    Rows with equal `period` and `months` are one charge, as seed/build_db.py
    validates: they agree on rate, unit, method, peak period and billed months.
    Rows are sorted by start, groups by demand_charge_order of their first row.
    """
    groups: dict[tuple, list[TariffDemandCharge]] = {}
    for row in tariff.demand_charges:
        key = (row.period, tuple(_stored_months(row.months) or ()))
        groups.setdefault(key, []).append(row)
    return sorted(
        (sorted(rows, key=lambda r: r.start) for rows in groups.values()),
        key=lambda rows: demand_charge_order(rows[0]),
    )


def demand_charges_at(
    tariff: Tariff, instant: datetime
) -> list[tuple[TariffDemandCharge, bool]]:
    """Every demand charge billed at an aware instant, with whether it is active.

    One entry per charge group, as its first row. Listed when the date on the
    tariff's clock is in its `billed_months`, or its `months` where that is null.
    Active when the date is in its `months` and any row's window applies. A charge
    is listed even when no window applies, as on a public holiday.
    """
    clock = clock_for(tariff)
    month = clock.wall(instant).month
    in_effect = []
    for rows in charge_groups(tariff):
        first = rows[0]
        billed = _stored_months(first.billed_months or first.months)
        if billed is not None and month not in billed:
            continue
        active = any(
            window_applies(
                row.start,
                row.end,
                row.days,
                row.public_holidays,
                _stored_months(row.months),
                clock,
                instant,
            )
            for row in rows
        )
        in_effect.append((first, active))
    return in_effect


def _window_parts(
    start: str,
    end: str,
    days: str,
    public_holidays: str | None,
    months: str | None,
    day: date,
    clock: TariffClock,
) -> list[tuple[datetime, datetime]]:
    """The spans a window covers on `day` of `clock`, as instants, each inside that date.

    window_applies as intervals. A window is a set of times on the tariff's clock, and
    an instant is in it when the clock reads `day` and one of those times there. On a
    local clock a time skipped at a daylight saving start matches no instant, and a
    time repeated at its end matches both. TariffClock.spans inverts the same wall()
    window_applies reads, so the two cannot drift. The date alone decides its parts
    of an overnight window, so they never cross midnight. start == end is the whole
    day. test_matches_is_in_demand_window_every_minute,
    test_windows_agree_with_active_every_15_minutes_across_transitions and
    test_export_spans_match_window_applies guard the match.
    """
    if not is_season_match(months, day.month):
        return []
    if not day_applies(days, public_holidays, day, clock.state):
        return []
    ws, we = parse_time(start), parse_time(end)
    midnight = time(0, 0)
    if ws == we:
        return clock.spans(day, midnight, None)
    if ws < we:
        return clock.spans(day, ws, we)
    return clock.spans(day, midnight, we) + clock.spans(day, ws, None)


def _charge_parts(
    charge: TariffDemandCharge, day: date, clock: TariffClock
) -> list[tuple[datetime, datetime]]:
    """_window_parts of one demand charge row."""
    return _window_parts(
        charge.start,
        charge.end,
        charge.days,
        charge.public_holidays,
        charge.months,
        day,
        clock,
    )


def merge_demand_stretches(
    parts: list[tuple[datetime, datetime, float]], zone: ZoneInfo
) -> list[tuple[datetime, datetime, float]]:
    """Sweep (start, end, rate) parts into sorted, non-overlapping stretches.

    The highest rate covering a stretch wins, and neighbours merge only at an equal
    rate. Sweeps in UTC, since datetimes sharing a zone compare by wall clock across
    a daylight saving change. The stretches come back in `zone`.
    """
    spans = [(s.astimezone(UTC), e.astimezone(UTC), rate) for s, e, rate in parts if s < e]
    boundaries = sorted({moment for s, e, _ in spans for moment in (s, e)})
    stretches: list[tuple[datetime, datetime, float]] = []
    for lo, hi in zip(boundaries, boundaries[1:]):
        covering = [rate for s, e, rate in spans if s <= lo and hi <= e]
        if not covering:
            continue
        rate = max(covering)
        if stretches and stretches[-1][1] == lo and stretches[-1][2] == rate:
            stretches[-1] = (stretches[-1][0], hi, rate)
        else:
            stretches.append((lo, hi, rate))
    return [(s.astimezone(zone), e.astimezone(zone), rate) for s, e, rate in stretches]


def demand_windows(
    tariff: Tariff, start: datetime, end: datetime
) -> list[tuple[datetime, datetime, float]]:
    """Each demand charge's windows within [start, end), with the rate of each stretch.

    Dates run on the tariff's clock. Windows are half-open, clipped to the range,
    sorted and merged by merge_demand_stretches, as aware datetimes in the DNSP's
    local offset.
    """
    clock = clock_for(tariff)
    lo, hi = start.astimezone(UTC), end.astimezone(UTC)
    # Every part lies inside its own date, so the two end dates bound the range.
    day = clock.wall(lo).date()
    last = clock.wall(hi).date()
    parts: list[tuple[datetime, datetime, float]] = []
    while day <= last:
        for charge in tariff.demand_charges:
            for s, e in _charge_parts(charge, day, clock):
                parts.append((max(s, lo), min(e, hi), charge.rate))
        day += timedelta(days=1)
    return merge_demand_stretches(parts, clock.zone)


def join_spans(
    spans: list[tuple[datetime, datetime]], zone: ZoneInfo
) -> list[tuple[datetime, datetime]]:
    """Sort spans and join those that touch or overlap, back in `zone`.

    Compares in UTC, as merge_demand_stretches does.
    """
    joined: list[tuple[datetime, datetime]] = []
    for s, e in sorted((s.astimezone(UTC), e.astimezone(UTC)) for s, e in spans if s < e):
        if joined and s <= joined[-1][1]:
            joined[-1] = (joined[-1][0], max(e, joined[-1][1]))
        else:
            joined.append((s, e))
    return [(s.astimezone(zone), e.astimezone(zone)) for s, e in joined]


def charge_windows(
    tariff: Tariff, start: datetime, end: datetime
) -> list[tuple[TariffDemandCharge, list[tuple[datetime, datetime]]]]:
    """Each demand charge with its own windows within [start, end), unmerged across charges.

    One entry per charge group, as its first row, with the union of its rows'
    windows. Windows are half-open, clipped to the range and sorted; spans of the
    same charge that touch, as an overnight window at midnight, are one window.
    Charges follow demand_charge_order; a charge with no window in the range is
    left out. demand_windows is these windows merged across charges.
    """
    clock = clock_for(tariff)
    lo, hi = start.astimezone(UTC), end.astimezone(UTC)
    first, last = clock.wall(lo).date(), clock.wall(hi).date()
    result = []
    for rows in charge_groups(tariff):
        spans: list[tuple[datetime, datetime]] = []
        day = first
        while day <= last:
            for row in rows:
                spans += [(max(s, lo), min(e, hi)) for s, e in _charge_parts(row, day, clock)]
            day += timedelta(days=1)
        spans = join_spans(spans, clock.zone)
        if spans:
            result.append((rows[0], spans))
    return result


def export_spans(
    tariff: Tariff, start: datetime, end: datetime
) -> list[tuple[datetime, datetime, str, float]]:
    """The export credit and charge windows of a tariff version within [start, end).

    Each is (start, end, kind, rate), kind 'credit' or 'charge', rate in $/kWh.
    Windows are matched on the tariff's clock as demand windows are, half-open,
    clipped to the range and sorted by start, as aware datetimes in the DNSP's local
    offset. A missing rate gives no span. A rate whose window has no start or end applies
    all day, within its season months, days and public holiday rule.
    """
    clock = clock_for(tariff)
    lo, hi = start.astimezone(UTC), end.astimezone(UTC)
    first, last = clock.wall(lo).date(), clock.wall(hi).date()
    found: list[tuple[datetime, datetime, str, float]] = []
    for row in tariff.exports:
        for kind, rate, ws, we, months in (
            (
                "credit",
                row.credit_rate,
                row.credit_window_start,
                row.credit_window_end,
                row.credit_season_months,
            ),
            (
                "charge",
                row.charge_rate,
                row.charge_window_start,
                row.charge_window_end,
                row.charge_season_months,
            ),
        ):
            if rate is None:
                continue
            if ws is None or we is None:
                ws = we = "00:00"  # start == end is the whole day
            spans: list[tuple[datetime, datetime]] = []
            day = first
            while day <= last:
                parts = _window_parts(ws, we, row.days, row.public_holidays, months, day, clock)
                spans += [(max(s, lo), min(e, hi)) for s, e in parts]
                day += timedelta(days=1)
            found += [(s, e, kind, rate) for s, e in join_spans(spans, clock.zone)]
    return sorted(found, key=lambda span: (span[0].astimezone(UTC), span[2]))


def _window_hours_per_month(row: TariffDemandCharge, days_in_month: int) -> float:
    """Hours one row's window runs in a month."""
    start = parse_time(row.start)
    end = parse_time(row.end)

    # Calculate window hours per day
    if start == end:
        # "Applies at all other times" catch-all, the full day.
        window_hours_per_day = 24.0
    elif start <= end:
        window_hours_per_day = (end.hour + end.minute / 60) - (start.hour + start.minute / 60)
    else:
        window_hours_per_day = (24 - start.hour - start.minute / 60) + (
            end.hour + end.minute / 60
        )

    # Days the window runs in the month: weekdays 5/7, weekends 2/7.
    days = (row.days or "all").lower()
    if days in ("weekday", "weekdays"):
        window_days = days_in_month * 5 / 7
    elif days in ("weekend", "weekends"):
        window_days = days_in_month * 2 / 7
    else:
        window_days = days_in_month

    return window_hours_per_day * window_days


def calculate_demand_surcharge(
    group: list[TariffDemandCharge], peak_demand_kw: float, days_in_month: int = 30
) -> tuple[float, float, float]:
    """Calculate demand surcharge for one charge, given as its rows.

    The rows share a rate and are billed once; their window hours add up.

    Returns:
        Tuple of (surcharge_per_kwh, monthly_demand_charge, window_hours_per_month)
    """
    rate = group[0].rate
    window_hours_per_month = sum(_window_hours_per_month(row, days_in_month) for row in group)
    monthly_demand_charge = peak_demand_kw * rate
    # monthly charge / (peak kW x window hours), which is rate / window hours.
    surcharge_per_kwh = rate / window_hours_per_month if peak_demand_kw else 0.0

    return surcharge_per_kwh, monthly_demand_charge, window_hours_per_month
