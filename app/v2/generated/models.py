# Generated from docs/spec/openapi.yaml by `python -m scripts.contract`. Do not edit.
# ruff: noqa

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class State(StrEnum):
    """
    State or territory. It sets the public holidays used.
    - `ACT`: Australian Capital Territory
    - `NSW`: New South Wales
    - `NT`: Northern Territory
    - `QLD`: Queensland
    - `SA`: South Australia
    - `TAS`: Tasmania
    - `VIC`: Victoria
    - `WA`: Western Australia

    """

    ACT = 'ACT'
    NSW = 'NSW'
    NT = 'NT'
    QLD = 'QLD'
    SA = 'SA'
    TAS = 'TAS'
    VIC = 'VIC'
    WA = 'WA'


class TariffType(StrEnum):
    """
    How the tariff prices usage. It does not say whether exports are priced too: read
    `exports` for that.
    - `flat`: one rate at all times, or one rate for each consumption block
    - `tou`: time of use, with rates that change through the day
    - `demand`: a demand charge, with one usage rate at all times
    - `tou_demand`: a demand charge, with time of use rates
    - `controlled_load`: a separately wired load only, taken beside a main tariff
    - `export`: exports only, taken beside a main tariff

    """

    flat = 'flat'
    tou = 'tou'
    demand = 'demand'
    tou_demand = 'tou_demand'
    controlled_load = 'controlled_load'
    export = 'export'


class TariffClass(StrEnum):
    """
    Who the price list offers the tariff to.
    - `residential`: homes
    - `business`: small and medium businesses
    - `large`: large businesses

    """

    residential = 'residential'
    business = 'business'
    large = 'large'


class TimeBasis(StrEnum):
    """
    The clock every time, day, month and holiday of the tariff is read on.
    - `local`: local time, which moves with daylight saving where the state has it
    - `standard`: standard time all year. During daylight saving, 16:00 standard is 17:00 on
      a wall clock

    """

    local = 'local'
    standard = 'standard'


class Circuit(StrEnum):
    """
    The wiring a rate applies to. Circuits are metered and priced apart, so a tariff can
    have a rate for each at the same moment.
    - `general`: the main supply, which everything uses unless it is wired apart
    - `controlled_load`: a separately wired load, such as hot water, which the distributor
      may supply for only part of the day

    """

    general = 'general'
    controlled_load = 'controlled_load'


class Period(StrEnum):
    """
    The distributor's label for a price. It is a name to show, not a ranking: a few tariffs
    price their `peak` below their `shoulder`. Compare `rate` to find the cheapest.
    - `peak`: the distributor's peak period, usually the evening
    - `shoulder`: a period between peak and off-peak
    - `off_peak`: a period of low network use, usually overnight
    - `solar_soak`: a cheap period in the middle of the day, when solar output is high.
      Distributors also call it a saver or solar sponge period
    - `anytime`: no time of use label. The circuit has one rate, or one rate outside its
      `solar_soak` period
    - `block_1`: the first block of consumption, up to a limit the price list sets
    - `block_2`: consumption above the first block

    """

    peak = 'peak'
    shoulder = 'shoulder'
    off_peak = 'off_peak'
    solar_soak = 'solar_soak'
    anytime = 'anytime'
    block_1 = 'block_1'
    block_2 = 'block_2'


class Days(StrEnum):
    """
    The days a price applies.
    - `all`: every day
    - `weekdays`: Monday to Friday
    - `weekends`: Saturday and Sunday

    """

    all = 'all'
    weekdays = 'weekdays'
    weekends = 'weekends'


class PublicHolidays(StrEnum):
    """
    What a state-wide public holiday does to a weekday or weekend price.
    - `included`: the price keeps its usual days, and a weekend price also applies on a
      holiday that falls on a weekday
    - `excluded`: the price does not apply on a holiday
    - `calendar`: holidays change nothing. Only the day of the week counts

    """

    included = 'included'
    excluded = 'excluded'
    calendar = 'calendar'


class DemandUnit(StrEnum):
    """
    The unit demand is measured and billed in.
    - `kW`: real power
    - `kVA`: apparent power, which is equal to or higher than the kW

    """

    kW = 'kW'
    kVA = 'kVA'


class MeasurementMethod(StrEnum):
    """
    How the month's peak demand is found from the demand inside the window.
    - `30min_avg`: average each 30-minute interval, then take the highest
    - `30min_max`: take the highest demand recorded in any 30-minute interval
    - `monthly_peak`: take the month's highest demand. The price list names no interval
    - `daily_window_avg`: average the whole window each day, then take the highest day

    """

    field_30min_avg = '30min_avg'
    field_30min_max = '30min_max'
    monthly_peak = 'monthly_peak'
    daily_window_avg = 'daily_window_avg'


class PeakMeasuredOver(StrEnum):
    """
    How far back the billed peak is taken from.
    - `month`: the billing month, so each month starts again
    - `rolling_12_months`: the last 12 months, so one high peak is billed for a year

    """

    month = 'month'
    rolling_12_months = 'rolling_12_months'


class ExportKind(StrEnum):
    """
    Whether an export price is earned or paid.
    - `credit`: the customer earns `rate` for each kWh exported
    - `charge`: the customer pays `rate` for each kWh exported above the `allowance`

    """

    credit = 'credit'
    charge = 'charge'


class AllowancePer(StrEnum):
    """
    The time the free amount covers.
    - `day`: each day
    - `quarter`: each billing quarter
    - `year`: each year

    """

    day = 'day'
    quarter = 'quarter'
    year = 'year'


class AllowanceRollover(StrEnum):
    """
    What happens to free exports that are not used.
    - `none`: they are lost at the end of each `per`
    - `billing_period`: they are pooled over the billing period. 9 kWh a day is 270 kWh over
      a 30-day bill, used on any of its days
    - `billing_period_like_days`: they are pooled over the billing period, but only between
      days of the same kind, such as weekdays with weekdays

    """

    none = 'none'
    billing_period = 'billing_period'
    billing_period_like_days = 'billing_period_like_days'


class Dnsp(BaseModel):
    """
    A distributor.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    code: str
    """
    The code used in every other call, such as `energex`.
    """
    name: str
    """
    The distributor's name.
    """
    state: State
    """
    The state or territory it serves.
    """
    timezone: str
    """
    IANA timezone of its local time, such as `Australia/Brisbane`.
    """
    tariff_count: Annotated[int, Field(ge=0)]
    """
    How many tariffs are in effect today: the length of `/tariffs/{dnsp}`.
    """


class TariffSummary(BaseModel):
    """
    What a tariff is, without its prices.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    code: str
    """
    The network tariff code, as printed in the price list.
    """
    name: str
    """
    The tariff's name in the price list.
    """
    tariff_type: TariffType
    """
    How the tariff prices usage.
    """
    tariff_class: TariffClass
    """
    Who it is offered to.
    """
    closed_to_new_customers: bool
    """
    True when only customers already on the tariff can stay on it.
    """
    effective_from: date
    """
    The version's first day, on the distributor's local date.
    """
    effective_to: date | None
    """
    The day the next version takes over. This version does not cover it. Null for the newest version.
    """


Month = Annotated[int, Field(ge=1, le=12)]


class PriceWindow(BaseModel):
    """
    When a price applies. All five fields must match.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    start: Annotated[str | None, Field(pattern='^([01][0-9]|2[0-3]):[0-5][0-9]$')]
    """
    First minute, `HH:MM` on the tariff's clock. Null, with `end`, for all day.
    """
    end: Annotated[str | None, Field(pattern='^([01][0-9]|2[0-3]):[0-5][0-9]$')]
    """
    The time it stops, `HH:MM`, not included. Earlier than `start` when it runs past
    midnight. Null, with `start`, for all day.

    """
    days: Days
    """
    The days it applies.
    """
    public_holidays: PublicHolidays | None
    """
    What a public holiday does to it. Null when `days` is `all`.
    """
    months: Annotated[list[Month] | None, Field(min_length=1)]
    """
    The months it applies, 1 for January. Null for every month.
    """


class Rate(PriceWindow):
    """
    A usage price on one circuit, and when it applies. An all-day rate applies only while no
    timed rate of the same circuit does.

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    circuit: Circuit
    """
    The wiring it applies to.
    """
    period: Period
    """
    The distributor's label for it.
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    $ per kWh used, excluding GST.
    """


BilledMonth = Annotated[int, Field(ge=1, le=12)]


class DemandTerms(BaseModel):
    """
    What a demand charge costs and how its peak is measured.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    period: Period
    """
    The distributor's label for it.
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    $ per `unit` of peak demand, per month, excluding GST.
    """
    unit: DemandUnit
    """
    The unit demand is measured in.
    """
    measurement_method: MeasurementMethod
    """
    How the peak is found.
    """
    peak_measured_over: PeakMeasuredOver
    """
    How far back the peak is taken from.
    """
    billed_months: Annotated[list[BilledMonth] | None, Field(min_length=1)]
    """
    The months it is billed, when they differ from `months`, the months it is measured.
    Null when they are the same.

    """


class DemandCharge(DemandTerms, PriceWindow):
    """
    A price on peak demand, and the window the peak is measured in.
    """

    model_config = ConfigDict(
        extra='forbid',
    )


class DemandChargeNow(DemandCharge):
    """
    A demand charge billed in the month asked about.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    active: bool
    """
    True when `datetime` is inside this entry's window, so demand now counts towards the peak.
    """


class Allowance(BaseModel):
    """
    Exports that are free of the export charge.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    kwh: Annotated[float, Field(gt=0.0)]
    """
    The free amount for each `per`, in kWh.
    """
    per: AllowancePer
    """
    The time the free amount covers.
    """
    rollover: AllowanceRollover
    """
    What happens to the part not used.
    """


class ExportPrice(PriceWindow):
    """
    A price for energy sent to the grid, and when it applies. Each entry is one price: a
    tariff that credits exports in the evening and charges them at noon has two.

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    kind: ExportKind
    """
    Whether it is earned or paid.
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    $ per kWh exported, excluding GST. Never negative: `kind` says which way the money goes.
    """
    allowance: Allowance | None
    """
    Exports free of a `charge`. Null on a `credit`, and on a charge that applies from the first kWh.
    """


class CurrentRate(BaseModel):
    """
    The prices of a tariff that apply at one moment.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    tariff: str
    """
    The tariff's code.
    """
    datetime: AwareDatetime
    """
    The moment priced, in the distributor's local offset.
    """
    rates: list[Rate]
    """
    The usage price now: one for each circuit supplied, or every block of a block tariff.
    """
    demand_charges: list[DemandChargeNow]
    """
    Every demand charge billed this month, highest `rate` first, active now or not.
    """
    exports: Annotated[list[ExportPrice], Field(max_length=2)]
    """
    The export prices now, at most one credit and one charge.
    """


class DemandSurcharge(BaseModel):
    """
    What a peak demand costs.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    tariff: str
    """
    The tariff's code.
    """
    peak_demand: Annotated[float, Field(ge=0.0)]
    """
    The peak demand asked about, in `unit`.
    """
    unit: DemandUnit
    """
    The unit of `peak_demand` and `rate`.
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    The charge used, $ per `unit` per month.
    """
    monthly_charge: Annotated[float, Field(ge=0.0)]
    """
    `peak_demand` × `rate`, in $, to the cent.
    """
    window_hours_per_month: Annotated[float, Field(ge=0.0)]
    """
    Hours the demand window runs in a 30-day month. Weekdays count as 5/7 of the days and weekends as 2/7.
    """
    surcharge_per_kwh: Annotated[float, Field(ge=0.0)]
    """
    The charge spread over the window, $ per kWh: `rate` ÷ `window_hours_per_month`. Add
    it to a usage rate to compare hours. Zero when `peak_demand` is zero.

    """


class TimeSpan(BaseModel):
    """
    A stretch of actual time.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    start: AwareDatetime
    """
    First moment, in the distributor's local offset.
    """
    end: AwareDatetime
    """
    The moment it stops, not included, in the distributor's local offset.
    """


class DemandWindow(TimeSpan):
    """
    A stretch of time in which demand is measured, with the highest rate covering it.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    rate: Annotated[float, Field(ge=0.0)]
    """
    The highest demand rate covering it, $ per unit per month.
    """


class DemandChargeWindows(DemandTerms):
    """
    One demand charge, with the times it measures demand in the range. Entries of a tariff
    that form one charge are joined here.

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    months: Annotated[list[Month] | None, Field(min_length=1)]
    """
    The months it is measured, 1 for January. Null for every month.
    """
    windows: list[TimeSpan]
    """
    When it measures demand, in time order.
    """


class DemandWindows(BaseModel):
    """
    The demand windows of a tariff in a date range.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    tariff: str
    """
    The tariff's code.
    """
    start: AwareDatetime
    """
    Start of the range, in the distributor's local offset.
    """
    end: AwareDatetime
    """
    End of the range, in the distributor's local offset.
    """
    windows: list[DemandWindow]
    """
    One merged timeline of every charge, in time order. Neighbouring stretches are joined when their rate is the same.
    """
    charges: list[DemandChargeWindows]
    """
    Each charge with a window in the range, highest `rate` first. A charge whose version
    changes in the range appears once for each version.

    """


class Health(BaseModel):
    """
    The state of the service.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    status: Literal['ok']
    """
    Always `ok` when the service answers.
    """
    service: str
    """
    The service's name.
    """
    version: str
    """
    The release running, such as `0.15.0`.
    """


class Error(BaseModel):
    """
    Why a request failed. Every error has this shape.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    detail: str
    """
    What was wrong, in words.
    """


class Tariff(TariffSummary):
    """
    One version of a tariff, with every price and when each applies.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    prices_expected_until: date | None
    """
    The day new prices are expected, usually 1 July. A guide only. It does not end the version.
    """
    time_basis: TimeBasis
    """
    The clock every time below is read on.
    """
    daily_supply_charge: float | None
    """
    Fixed charge, $ per day. Zero for a tariff taken beside a main tariff, which carries the charge. Null when not known.
    """
    rates: list[Rate]
    """
    Usage prices. Empty for an export-only tariff.
    """
    demand_charges: list[DemandCharge]
    """
    Peak demand prices, highest `rate` first. Empty when the tariff has none.

    Entries with the same `period` and `months` are **one charge** whose window has
    several parts, such as weekday and weekend hours. They share one peak and are
    billed once: do not add their rates together.

    """
    exports: list[ExportPrice]
    """
    Prices for energy sent to the grid. Empty when the tariff does not price exports.
    No two credits apply at the same moment, and no two charges do.

    """
    source_url: str | None
    """
    Where the distributor publishes the price list these prices came from.
    """
    last_verified: AwareDatetime | None
    """
    When the prices were last checked against the price list.
    """
