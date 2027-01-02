"""app/v2/clock.py: which instants a price applies at."""

from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.v2.clock import Clock, applies, spans_on
from app.v2.generated.models import PriceWindow, TimeBasis
from tests.v2.seeds import at

SYDNEY, ADELAIDE = ZoneInfo("Australia/Sydney"), ZoneInfo("Australia/Adelaide")
LOCAL = Clock(SYDNEY, TimeBasis.local, "NSW")
STANDARD = Clock(SYDNEY, TimeBasis.standard, "NSW")


def _applies(window: dict, when: str, clock: Clock = LOCAL) -> bool:
    moment = datetime.fromisoformat(when).replace(tzinfo=clock.zone)
    return applies(PriceWindow(**window), clock, moment)


@pytest.mark.parametrize(
    ("window", "when", "expected"),
    [
        (at("16:00", "21:00"), "2027-01-13T15:59:59", False),
        (at("16:00", "21:00"), "2027-01-13T16:00:00", True),
        (at("16:00", "21:00"), "2027-01-13T20:59:59", True),
        (at("16:00", "21:00"), "2027-01-13T21:00:00", False),
        (at("21:00", "07:00"), "2027-01-13T23:00:00", True),
        (at("21:00", "07:00"), "2027-01-13T06:59:00", True),
        (at("21:00", "07:00"), "2027-01-13T12:00:00", False),
        (at("21:00", "00:00"), "2027-01-13T23:59:00", True),
        (at("21:00", "00:00"), "2027-01-13T00:00:00", False),
        (at(None, None), "2027-01-13T03:00:00", True),
        (at(None, None, months=[11, 12]), "2027-01-13T03:00:00", False),
        (at(None, None, months=[1]), "2027-01-13T03:00:00", True),
        # Each date of an overnight window is judged alone: Saturday 1 am is a weekend.
        (at("21:00", "07:00", "weekdays", "excluded"), "2027-01-16T01:00:00", False),
        (at("21:00", "07:00", "weekdays", "excluded"), "2027-01-18T01:00:00", True),
        # 26 January 2027 is Australia Day, a Tuesday.
        (at(None, None, "weekdays", "excluded"), "2027-01-26T12:00:00", False),
        (at(None, None, "weekdays", "included"), "2027-01-26T12:00:00", True),
        (at(None, None, "weekdays", "calendar"), "2027-01-26T12:00:00", True),
        (at(None, None, "weekends", "excluded"), "2027-01-26T12:00:00", False),
        (at(None, None, "weekends", "included"), "2027-01-26T12:00:00", True),
        (at(None, None, "weekends", "calendar"), "2027-01-26T12:00:00", False),
        # 26 December 2026 is Boxing Day, a Saturday.
        (at(None, None, "weekends", "excluded"), "2026-12-26T12:00:00", False),
        (at(None, None, "weekdays", "included"), "2026-12-26T12:00:00", False),
    ],
)
def test_applies(window, when, expected):
    assert _applies(window, when) is expected


def test_standard_time_is_an_hour_behind_the_wall_in_summer():
    peak = at("16:00", "21:00")
    assert not _applies(peak, "2027-01-13T16:30:00", STANDARD)
    assert _applies(peak, "2027-01-13T21:30:00", STANDARD)
    assert _applies(peak, "2027-07-13T16:30:00", STANDARD)


SUMMER = Clock(SYDNEY, TimeBasis.summer_time, "NSW")


@pytest.mark.parametrize(
    ("instant", "wall"),
    [
        # Summer Time 2026-27 runs from 25 October to 28 March. Daylight saving is 4 October
        # to 4 April.
        ("2026-10-24T15:59", "2026-10-25T01:59"), ("2026-10-24T16:00", "2026-10-25T03:00"),
        ("2027-03-27T15:59", "2027-03-28T02:59"), ("2027-03-27T16:00", "2027-03-28T02:00"),
        # A month that ends on a Sunday: 31 October 2027.
        ("2027-10-30T15:59", "2027-10-31T01:59"), ("2027-10-30T16:00", "2027-10-31T03:00"),
        ("2027-07-13T02:00", "2027-07-13T12:00"),
    ],
)  # fmt: skip
def test_summer_time_changes_on_the_last_sundays(instant, wall):
    moment = datetime.fromisoformat(instant).replace(tzinfo=UTC)
    assert SUMMER.wall(moment) == datetime.fromisoformat(wall)


@pytest.mark.parametrize(
    ("day", "behind"),
    [("2026-10-10", 1), ("2026-11-10", 0), ("2027-01-13", 0), ("2027-03-30", 1), ("2027-04-10", 0)],
)
def test_summer_time_is_an_hour_behind_daylight_saving_between_their_dates(day, behind):
    noon = datetime.fromisoformat(f"{day}T12:00").replace(tzinfo=SYDNEY)
    assert LOCAL.wall(noon) - SUMMER.wall(noon) == timedelta(hours=behind)


def test_a_naive_instant_is_refused():
    with pytest.raises(ValueError, match="aware"):
        LOCAL.wall(datetime(2027, 1, 1))


WINDOWS = [
    at("01:30", "03:30"), at("21:00", "07:00"), at("21:00", "00:00"), at(None, None),
    at("02:00", "02:30", "weekends", "included"), at("10:00", "02:15", "weekdays", "excluded"),
    at("00:00", "05:00", months=[10]),
]  # fmt: skip


@pytest.mark.parametrize("basis", TimeBasis)
@pytest.mark.parametrize("zone", [SYDNEY, ADELAIDE])
@pytest.mark.parametrize("window", WINDOWS, ids=str)
@pytest.mark.parametrize(
    "day",
    [date(2026, 10, 3), date(2026, 10, 24), date(2026, 12, 24), date(2027, 3, 27),
     date(2027, 4, 3)],
)  # fmt: skip
def test_spans_hold_exactly_the_instants_that_apply(window, zone, basis, day):
    """Across the changes of daylight saving and of Summer Time, and over Christmas."""
    clock, price = Clock(zone, basis, "NSW"), PriceWindow(**window)
    spans = [s for n in range(-1, 5) for s in spans_on(price, clock, day + timedelta(days=n))]
    moment = datetime(day.year, day.month, day.day, tzinfo=UTC)
    for _ in range(3 * 24 * 4):
        inside = any(start <= moment < end for start, end in spans)
        assert inside is applies(price, clock, moment), moment
        moment += timedelta(minutes=15)
