# Generated from docs/spec/openapi.yaml by `python -m scripts.contract`. Do not edit.
# ruff: noqa

from __future__ import annotations

from datetime import date as date_aliased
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
    - `flat`: one rate at all times, or one for each block of consumption
    - `tou`: time of use, with rates that change through the day
    - `demand`: a demand charge, with one usage rate at all times, or none
    - `tou_demand`: a demand charge, with time of use rates
    - `controlled_load`: a separately wired load only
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
    The customers the distributor sets the tariff for.
    - `residential`: homes
    - `business`: small and medium businesses
    - `large`: large businesses

    """

    residential = 'residential'
    business = 'business'
    large = 'large'


class TimeBasis(StrEnum):
    """
    The clock model used to work out when a tariff's prices apply: the time, day, month and
    public holiday are all read on it.
    - `local`: local time at the distributor. It moves with daylight saving in the states that
      have it, such as between AEST and AEDT in Victoria
    - `standard`: the distributor's standard time all year, such as AEST. During daylight
      saving, 16:00 standard is 17:00 on a wall clock
    - `summer_time`: standard time, an hour ahead from 2 am on the last Sunday in October to
      3 am on the last Sunday in March. Some older meters keep these dates in place of daylight
      saving's

    """

    local = 'local'
    standard = 'standard'
    summer_time = 'summer_time'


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

    """

    peak = 'peak'
    shoulder = 'shoulder'
    off_peak = 'off_peak'
    solar_soak = 'solar_soak'
    anytime = 'anytime'


class CountingPeriod(StrEnum):
    """
    How often a count of kWh starts again from zero. 60 kWh with `day` means 60 kWh each day.
    - `day`: each day
    - `quarter`: each billing quarter
    - `year`: each year

    """

    day = 'day'
    quarter = 'quarter'
    year = 'year'


Month = Annotated[int, Field(ge=1, le=12)]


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
    - `included`: a weekday price still applies on a holiday, and a weekend price applies too
    - `excluded`: the price does not apply on a holiday
    - `calendar`: a holiday is treated as an ordinary day, so a weekend price does not apply
      on a holiday that falls on a weekday

    """

    included = 'included'
    excluded = 'excluded'
    calendar = 'calendar'


BilledMonth = Annotated[int, Field(ge=1, le=12)]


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
    How the peak demand is found from the demand inside the window.
    - `30min_avg`: average each 30-minute interval, then take the highest
    - `monthly_peak`: take the month's highest demand. The price list names no interval
    - `daily_window_avg`: average the whole window each day, then take the highest day
    - `30min_avg_top4_days`: average each 30-minute interval, take each day's highest, then
      average the four highest days

    """

    field_30min_avg = '30min_avg'
    monthly_peak = 'monthly_peak'
    daily_window_avg = 'daily_window_avg'
    field_30min_avg_top4_days = '30min_avg_top4_days'


class BilledPeak(StrEnum):
    """
    Which peak is billed, and how often `rate` is charged on it.
    - `day`: the highest demand of each day. `rate` is charged every day, and a month costs the
      sum of its days
    - `month`: the highest demand of the month. `rate` is charged once a month
    - `rolling_12_months`: the highest demand of the last 12 months. `rate` is charged once a
      month, so one high peak is billed each month until it is 12 months old

    """

    day = 'day'
    month = 'month'
    rolling_12_months = 'rolling_12_months'


class ExportType(StrEnum):
    """
    Whether an export price is earned or paid.
    - `credit`: the customer earns `rate` for each kWh exported
    - `charge`: the customer pays `rate` for each kWh exported above the `allowance`

    """

    credit = 'credit'
    charge = 'charge'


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
    The state or territory it serves. See [State](#model-State).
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
    How the tariff prices usage. See [TariffType](#model-TariffType).
    """
    tariff_class: TariffClass
    """
    The customers it is for. See [TariffClass](#model-TariffClass).
    """
    closed_to_new_customers: bool
    """
    True when only customers already on the tariff can stay on it.
    """
    effective_from: date_aliased
    """
    The version's first day, on the distributor's local date. With `dnsp` and `code` it
    identifies the version: a tariff has only one from any day, and adding older prices
    to its history does not change it.

    """
    effective_to: date_aliased | None
    """
    The version's last day, on the distributor's local date. It applies to the end of that
    day, and a new version starts the next day unless the tariff is withdrawn. Null while no
    end is known.

    """


class Block(BaseModel):
    """
    A step of consumption on a circuit. The blocks of a circuit start at zero, and each starts
    where the one before it stops.

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    from_kwh: Annotated[float, Field(ge=0.0)]
    """
    Where it starts, in kWh for each `per`. Zero for the first block.
    """
    to_kwh: Annotated[float | None, Field(gt=0.0)]
    """
    Where it stops, in kWh for each `per`. Null for the last block, which has no end.
    """
    per: CountingPeriod
    """
    How often the count of kWh starts again. See [CountingPeriod](#model-CountingPeriod).
    """


class PriceWindow(BaseModel):
    """
    When a price applies, as a rule that repeats. All five fields must match.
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
    The days it applies. See [Days](#model-Days).
    """
    public_holidays: PublicHolidays | None
    """
    What a public holiday does to it. Null when `days` is `all`. See [PublicHolidays](#model-PublicHolidays).
    """
    months: Annotated[list[Month] | None, Field(min_length=1)]
    """
    The months it applies, 1 for January. Null for every month.
    """


class DemandCharge(BaseModel):
    """
    The peak demand pricing model used by tariffs with a demand charge component, including all
    times when the peak is measured. To price a peak, see
    [`/calculate/demand-cost`](#/default/getDemandCost).

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    period: Period
    """
    The distributor's label for it. See [Period](#model-Period).
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    $ per `unit` of peak demand, excluding GST. Charged once a month, or every day when `billed_peak` is `day`.
    """
    unit: DemandUnit
    """
    The unit demand is measured in. See [DemandUnit](#model-DemandUnit).
    """
    measurement_method: MeasurementMethod
    """
    How the peak is found. See [MeasurementMethod](#model-MeasurementMethod).
    """
    billed_peak: BilledPeak
    """
    Which peak is billed: the day's, the month's, or the highest in 12 months. See [BilledPeak](#model-BilledPeak).
    """
    above: Annotated[float | None, Field(gt=0.0)]
    """
    Only the demand above this is charged, in `unit`. When it is 8.5 kW, a 10 kW peak is
    charged on 1.5 kW. Null when all of the peak is charged.

    """
    minimum: Annotated[float | None, Field(gt=0.0)]
    """
    The least demand billed, in `unit`, however low the peak. When it is 60 kW, a 45 kW peak
    is billed as 60 kW. Null when there is none.

    """
    billed_months: Annotated[list[BilledMonth] | None, Field(min_length=1)]
    """
    The months this charge is on the bill, 1 for January. Set only when they differ from the
    months its peak is measured in, which are in `windows`. For example, a peak measured
    from November to March can be billed every month of the year. Null when it is billed in
    the months it is measured.

    """
    windows: Annotated[list[PriceWindow], Field(min_length=1)]
    """
    When demand is measured. Use outside these times does not count towards the peak. They
    share one peak, billed once. Each is a [PriceWindow](#model-PriceWindow).

    """
    active: bool | None
    """
    Whether `datetime` is inside one of its `windows`, so demand at that moment counts
    towards the peak. Set only by `/calculate/applied-tariff`, and null everywhere else.

    """


class DemandWindow(BaseModel):
    """
    One actual stretch of time in which a demand charge measures demand. A
    [PriceWindow](#model-PriceWindow) is the repeating rule, with no dates. This is one time it
    happens.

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
    demand_charge: DemandCharge
    """
    The charge that measures demand in it. See [DemandCharge](#model-DemandCharge).
    """


class ExportAllowance(BaseModel):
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
    per: CountingPeriod
    """
    How often the free amount starts again. See [CountingPeriod](#model-CountingPeriod).
    """
    rollover: AllowanceRollover
    """
    What happens to the part not used. See [AllowanceRollover](#model-AllowanceRollover).
    """


class DemandCostEstimate(BaseModel):
    """
    What a peak demand is estimated to cost for one month. Every cost is zero when no demand
    charge is billed that month.

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    code: str
    """
    The tariff's code.
    """
    date: date_aliased
    """
    The day whose month is priced, on the distributor's local date.
    """
    peak_demand: Annotated[float, Field(ge=0.0)]
    """
    The peak demand asked about, in the charge's `unit`.
    """
    charged_demand: Annotated[float, Field(ge=0.0)]
    """
    The demand that is billed, after the charge's `minimum` and `above`.
    """
    monthly_cost: Annotated[float, Field(ge=0.0)]
    """
    `charged_demand` × the charge's `rate`, in $, to the cent. Times 30 for a charge measured over a `day`.
    """
    window_hours_per_month: Annotated[float, Field(ge=0.0)]
    """
    Hours the charge's windows run in a 30-day month in season. Weekdays count as 5/7 of the days and weekends as 2/7. Public holidays are left aside.
    """
    cost_per_kwh: Annotated[float, Field(ge=0.0)]
    """
    What the charge adds to each kWh used inside its `windows` during the month, in $ per
    kWh. It adds nothing to a kWh used outside them. It is the charge's `rate` for a month ÷
    `window_hours_per_month`, and assumes demand stays level through every window. The bill
    depends only on the peak, so a short, high peak costs more per kWh than this. When the
    charge has an `above` or a `minimum`, it is for each kWh of `charged_demand`, not of all
    the energy used. Zero when `charged_demand` is zero.

    """
    demand_charge: DemandCharge | None
    """
    The charge used. Null when none is billed that month. See [DemandCharge](#model-DemandCharge).
    """


class Rate(BaseModel):
    """
    A usage price on one circuit, and when it applies.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    circuit: Circuit
    """
    The wiring it applies to. See [Circuit](#model-Circuit).
    """
    period: Period
    """
    The distributor's label for it. See [Period](#model-Period).
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    $ per kWh used, excluding GST.
    """
    block: Block | None
    """
    The step of consumption it prices. Null when it prices all of it. See [Block](#model-Block).
    """
    windows: Annotated[list[PriceWindow], Field(min_length=1)]
    """
    When it applies. An all-day window applies only while no timed window of the same circuit does. Each is a [PriceWindow](#model-PriceWindow).
    """


class ExportPrice(BaseModel):
    """
    A price for energy sent to the grid, and when it applies. Each entry is one price: a
    tariff that credits exports in the evening and charges them at noon has two.

    """

    model_config = ConfigDict(
        extra='forbid',
    )
    export_type: ExportType
    """
    Whether it is earned or paid. See [ExportType](#model-ExportType).
    """
    rate: Annotated[float, Field(ge=0.0)]
    """
    $ per kWh exported, excluding GST. Never negative: `export_type` says which way the money goes.
    """
    allowance: ExportAllowance | None
    """
    Exports free of a `charge`. Null on a `credit`, and on a charge that applies from the first kWh. See [ExportAllowance](#model-ExportAllowance).
    """
    windows: Annotated[list[PriceWindow], Field(min_length=1)]
    """
    When it applies. Each is a [PriceWindow](#model-PriceWindow).
    """


class AppliedTariff(BaseModel):
    """
    A [Tariff](#model-Tariff) applied to one moment, holding only the prices that apply then.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    code: str
    """
    The tariff's code.
    """
    datetime: AwareDatetime
    """
    The moment priced, in the distributor's local offset.
    """
    rates: list[Rate]
    """
    The usage price at that moment: one for each circuit supplied, or every block of a block tariff. Each is a [Rate](#model-Rate).
    """
    demand_charges: list[DemandCharge]
    """
    Every demand charge billed in that month, highest `rate` first, `active` or not. Each is a [DemandCharge](#model-DemandCharge).
    """
    exports: Annotated[list[ExportPrice], Field(max_length=2)]
    """
    The export prices at that moment, at most one credit and one charge. Each is an [ExportPrice](#model-ExportPrice).
    """


class Tariff(TariffSummary):
    """
    The blueprint of a tariff. One version of it, with every price and when each applies.
    """

    model_config = ConfigDict(
        extra='forbid',
    )
    dnsp: str
    """
    The distributor's code.
    """
    prices_expected_until: date_aliased | None
    """
    The day these prices are expected to be replaced, usually 1 July. They stay in effect
    until new ones are published.

    """
    time_basis: TimeBasis
    """
    The clock every time below is read on. See [TimeBasis](#model-TimeBasis).
    """
    daily_supply_charge: float | None
    """
    Fixed charge for the network, $ per day, never including metering. Zero where the
    price list gives the tariff none, as for most taken beside a main tariff. Null when
    not known.

    """
    daily_metering_charge: Annotated[float | None, Field(ge=0.0)]
    """
    Fixed charge for the meter, $ per day, on top of `daily_supply_charge`. Zero where
    the tariff has none. Null when it depends on the meter, or is not known.

    """
    rates: list[Rate]
    """
    Usage prices. Empty for an export-only tariff. Each is a [Rate](#model-Rate).
    """
    demand_charges: list[DemandCharge]
    """
    Peak demand prices, highest `rate` first. Empty when the tariff has none. Each is
    a [DemandCharge](#model-DemandCharge), billed on its own peak.

    """
    exports: list[ExportPrice]
    """
    Prices for energy sent to the grid. Empty when the tariff does not price exports.
    No two credits apply at the same moment, and no two charges do.
    Each is an [ExportPrice](#model-ExportPrice).

    """
    source_url: str | None
    """
    Where the distributor publishes the price list these prices came from.
    """
    last_verified: AwareDatetime | None
    """
    When the prices were last checked against the price list.
    """
