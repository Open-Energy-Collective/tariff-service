"""Tariff data access service."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.v1.models.tariff import Dnsp, Tariff, TariffDemandCharge
from app.v1.services.rate_calculator import (
    charge_groups,
    charge_windows,
    demand_charge_order,
    join_spans,
    merge_demand_stretches,
)


def get_all_dnsps(db: Session) -> list[Dnsp]:
    """Return all DNSPs."""
    return list(db.execute(select(Dnsp).order_by(Dnsp.name)).scalars().all())


def _utcnow() -> datetime:
    """The current instant; tests replace it."""
    return datetime.now(UTC)


def dnsp_today(timezone: str, now: datetime | None = None) -> date:
    """The date on the DNSP's clock at `now`, an aware instant (default: the current one) (#98)."""
    instant = now or _utcnow()
    if instant.tzinfo is None:
        raise ValueError("dnsp_today needs an aware datetime")
    return instant.astimezone(ZoneInfo(timezone)).date()


def _dnsp_timezone(db: Session, dnsp_code: str) -> str | None:
    return db.execute(select(Dnsp.timezone).where(Dnsp.code == dnsp_code)).scalars().first()


def get_tariffs_for_dnsp(db: Session, dnsp_code: str) -> list[Tariff]:
    """Return the version in effect today, on the DNSP's local date, of each of its tariffs.

    Each tariff's newest started version, unless it has ended (#64).
    """
    timezone = _dnsp_timezone(db, dnsp_code)
    if timezone is None:
        return []
    today = dnsp_today(timezone).isoformat()
    started = (
        db.execute(
            select(Tariff)
            .join(Dnsp)
            .where(Dnsp.code == dnsp_code)
            .where(Tariff.effective_from <= today)
            .order_by(Tariff.code, Tariff.effective_from.desc())
        )
        .scalars()
        .all()
    )
    newest: dict[str, Tariff] = {}
    for tariff in started:
        newest.setdefault(tariff.code, tariff)
    return [t for t in newest.values() if _not_ended(t, today)]


def _not_ended(tariff: Tariff, day: str) -> bool:
    return tariff.effective_to is None or tariff.effective_to > day


def get_dnsp(db: Session, dnsp_code: str) -> Dnsp | None:
    """Return one DNSP by code."""
    return db.execute(select(Dnsp).where(Dnsp.code == dnsp_code)).scalars().first()


def get_tariff_detail(
    db: Session, dnsp_code: str, tariff_code: str, on: date | None = None
) -> Tariff | None:
    """Return the tariff version in effect on a date, relationships loaded.

    The newest version started on the date, unless it has ended (#64). The default date is
    today on the DNSP's local clock.
    """
    if on is None:
        timezone = _dnsp_timezone(db, dnsp_code)
        if timezone is None:
            return None
        on = dnsp_today(timezone)
    day = on.isoformat()
    result = db.execute(
        select(Tariff)
        .join(Dnsp)
        .options(
            joinedload(Tariff.demand_charges),
            joinedload(Tariff.rates),
            joinedload(Tariff.exports),
            joinedload(Tariff.dnsp),
        )
        .where(Dnsp.code == dnsp_code)
        .where(Tariff.code == tariff_code)
        .where(Tariff.effective_from <= day)
        .order_by(Tariff.effective_from.desc())
    )
    newest = result.unique().scalars().first()
    return newest if newest is not None and _not_ended(newest, day) else None


def merge_charge_windows(
    per_charge: list[tuple[TariffDemandCharge, list[tuple[datetime, datetime]]]], tz: ZoneInfo
) -> list[tuple[datetime, datetime, float]]:
    """Per-charge windows merged into rated stretches, as `/calculate/demand-windows` `windows`.

    The higher rate takes an overlap; neighbours merge at an equal rate, across a
    version boundary too.
    """
    return merge_demand_stretches(
        [(s, e, charge.rate) for charge, spans in per_charge for s, e in spans], tz
    )


def demand_windows_in_effect(
    db: Session, dnsp_code: str, tariff_code: str, tz: ZoneInfo, start: datetime, end: datetime
) -> list[tuple[datetime, datetime, float]] | None:
    """Demand windows over [start, end), each local date using the version in effect that day.

    merge_charge_windows over demand_charge_windows_in_effect, the path the endpoint
    uses. None when any date in the range has no version in effect.
    """
    per_charge = demand_charge_windows_in_effect(db, dnsp_code, tariff_code, tz, start, end)
    return None if per_charge is None else merge_charge_windows(per_charge, tz)


def _charge_key(rows: list[TariffDemandCharge]) -> frozenset[tuple]:
    """The published fields of every row of a charge: equal keys are the same charge."""
    return frozenset(
        (
            row.period, row.rate, row.unit, row.start, row.end, row.days,
            row.public_holidays, row.months, row.measurement_method, row.peak_period,
            row.billed_months,
        )
        for row in rows
    )


def demand_charge_windows_in_effect(
    db: Session, dnsp_code: str, tariff_code: str, tz: ZoneInfo, start: datetime, end: datetime
) -> list[tuple[TariffDemandCharge, list[tuple[datetime, datetime]]]] | None:
    """Each demand charge with its own windows over [start, end), by the version in effect.

    Each local date uses the version in effect that day. A charge whose published
    fields are the same in two versions is one entry; one that changes is an entry
    per version. Entries follow demand_charge_order, then their first window.
    None when any date in the range has no version in effect.
    """
    lo, hi = start.astimezone(UTC), end.astimezone(UTC)
    last = hi.astimezone(tz).date()
    day = lo.astimezone(tz).date()
    entries: dict[frozenset, tuple[TariffDemandCharge, list[tuple[datetime, datetime]]]] = {}
    while day <= last:
        next_day = day + timedelta(days=1)
        day_start = datetime.combine(day, time(0, 0), tzinfo=tz).astimezone(UTC)
        day_end = datetime.combine(next_day, time(0, 0), tzinfo=tz).astimezone(UTC)
        s, e = max(lo, day_start), min(hi, day_end)
        if s < e:
            version = get_tariff_detail(db, dnsp_code, tariff_code, on=day)
            if version is None:
                return None
            keys = {rows[0]: _charge_key(rows) for rows in charge_groups(version)}
            for charge, spans in charge_windows(version, s, e):
                entries.setdefault(keys[charge], (charge, []))[1].extend(spans)
        day = next_day
    joined = [(charge, join_spans(spans, tz)) for charge, spans in entries.values()]
    return sorted(
        joined, key=lambda cs: (*demand_charge_order(cs[0]), cs[1][0][0].astimezone(UTC))
    )


def get_tariff_history(db: Session, dnsp_code: str, tariff_code: str) -> list[Tariff]:
    """Return all versions of a tariff (newest first)."""
    return list(
        db.execute(
            select(Tariff)
            .join(Dnsp)
            .options(
                joinedload(Tariff.demand_charges),
                joinedload(Tariff.rates),
                joinedload(Tariff.exports),
            )
            .where(Dnsp.code == dnsp_code)
            .where(Tariff.code == tariff_code)
            .order_by(Tariff.effective_from.desc())
        )
        .scalars()
        .unique()
        .all()
    )
