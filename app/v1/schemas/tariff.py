"""Pydantic schemas for API request/response serialization."""

from pydantic import BaseModel, Field


class DnspResponse(BaseModel):
    """A distribution network service provider (DNSP), from /api/v1/dnsps."""

    code: str = Field(description="Unique DNSP identifier, e.g. 'energex', 'ausgrid'")
    name: str = Field(description="Full DNSP name, e.g. 'Energex', 'Ausgrid'")
    state: str = Field(description="Australian state abbreviation, e.g. 'QLD', 'NSW'")
    timezone: str = Field(
        description="IANA timezone for the DNSP's service area, e.g. 'Australia/Brisbane'"
    )
    tariff_count: int = Field(description="Number of active tariffs for this DNSP")

    model_config = {"from_attributes": True}


class TariffDemandResponse(BaseModel):
    """
    The tariff's highest-rate demand charge, in its 0.8.0 shape. Superseded by demand_charges,
    and removed in a later release.
    """

    rate: float = Field(
        description=(
            "Demand charge rate in $ per unit per month, unit being kW or kVA as "
            "given by unit. This is the monthly cost per unit of peak demand measured "
            "during the demand window."
        )
    )
    unit: str = Field(
        description=(
            "Billing unit of rate: 'kW' or 'kVA', taken from the demand charge this "
            "object is built from"
        )
    )
    window_start: str = Field(
        description="Start of the demand measurement window (HH:MM, tariff clock)"
    )
    window_end: str = Field(
        description="End of the demand measurement window (HH:MM, tariff clock)"
    )
    measurement_method: str = Field(
        description=(
            "How peak demand is measured within the window. Values: "
            "'30min_avg' = average demand over the highest 30-minute interval "
            "(used by Energex); "
            "'30min_max' = maximum demand in any 30-minute interval "
            "(used by Ausgrid); "
            "'monthly_peak' = the month's highest demand in the window; "
            "'daily_window_avg' = each day's average demand over the window, the highest "
            "day being the peak. "
            "The measured value (in unit, kW or kVA) is multiplied by the rate to produce "
            "the monthly demand charge."
        )
    )
    days: str = Field(
        description=(
            "Which days the demand window applies. Values: "
            "'all' = every day including weekends; "
            "'weekdays' = Monday to Friday. Public holiday treatment is given by "
            "demand_charges[].public_holidays"
        )
    )
    season_months: list[int] | None = Field(
        default=None,
        description=(
            "Months (1-12) when demand charges apply. "
            "null = all months (year-round). "
            "e.g. [1,2,3,6,7,8,11,12] = high season only (Ausgrid). "
            "Outside these months, no demand charge is levied."
        ),
    )

    model_config = {"from_attributes": True}


# The closed set of rate period names (seed/build_db.py RATE_PERIODS).
RATE_PERIOD_VALUES = (
    "'peak' = the highest priced window; "
    "'shoulder' = a window priced between peak and off-peak; "
    "'off_peak' = the low priced window; "
    "'anytime' = one rate at all times (flat tariffs); "
    "'controlled_load' = a separately switched load such as hot water; "
    "'solar_soak' = a cheap midday window; "
    "'saver' = a cheap midday window, the same kind as 'solar_soak'; "
    "'solar_sponge' = a cheap midday window, the same kind as 'solar_soak'; "
    "'block_1' = the first consumption block; "
    "'block_2' = consumption above the first block."
)


class DemandChargeResponse(BaseModel):
    """
    One demand charge of a tariff version: its rate, unit, window, days, months and how the
    demand is measured.
    """

    period: str = Field(description="Demand period, e.g. 'peak'")
    rate: float = Field(description="Demand charge rate per unit per month (excluding GST)")
    unit: str = Field(description="Billing unit: 'kW' or 'kVA'")
    start: str = Field(description="Start of the demand window (HH:MM, tariff clock)")
    end: str = Field(
        description="End of the demand window (HH:MM, tariff clock); equal to start means all day"
    )
    days: str = Field(description="Days the window applies: 'all', 'weekdays' or 'weekends'")
    public_holidays: str | None = Field(
        default=None,
        description=(
            "How public holidays treat a weekday or weekend window. Values: "
            "'included' = the window applies on a public holiday as on any other day of its "
            "kind, and a weekends window also runs on a weekday holiday; "
            "'excluded' = a public holiday is not part of the window; "
            "'calendar' = the window follows the calendar day and ignores public holidays. "
            "null for a window on every day"
        ),
    )
    months: list[int] | None = Field(
        default=None,
        description="Months (1-12) when the charge applies. null = all months",
    )
    measurement_method: str = Field(
        description=(
            "How the peak is measured. Values: "
            "'30min_avg' = average demand over the highest 30-minute interval in the window; "
            "'30min_max' = maximum demand in any 30-minute interval in the window; "
            "'monthly_peak' = the month's highest demand in the window; "
            "'daily_window_avg' = each day's average demand over the window, the highest day "
            "being the peak"
        )
    )
    peak_period: str = Field(
        description=(
            "Period over which the peak is measured: 'month' = the billing month; "
            "'rolling_12_months' = the highest over the last 12 months"
        )
    )
    billed_months: list[int] | None = Field(
        default=None,
        description="Months (1-12) when the charge is billed. null = the same as months",
    )

    model_config = {"from_attributes": True}


class TariffRateResponse(BaseModel):
    """One energy rate of a tariff version: its period, $/kWh rate, time window, days and season."""

    period: str = Field(
        description=(
            "Rate period name. Values: " + RATE_PERIOD_VALUES
        )
    )
    rate: float = Field(description="Energy rate in $/kWh (excluding GST)")
    start_time: str = Field(
        description=(
            "Start of the time window (HH:MM, tariff clock). "
            "'00:00' with end_time '00:00' means applies at all times."
        )
    )
    end_time: str = Field(
        description=(
            "End of the time window (HH:MM, tariff clock). "
            "'00:00' with start_time '00:00' means applies at all times."
        )
    )
    days: str = Field(
        description="Days this rate applies: 'all', 'weekdays', or 'weekends'"
    )
    season: str = Field(
        description=(
            "Season label: 'all' = year-round, season_months null; "
            "'high' = the source's high or peak season; "
            "'low' = the source's low season, the rest of the year beside a 'high' rate. "
            "When 'high' or 'low', season_months lists the months that apply."
        )
    )
    season_months: list[int] | None = Field(
        default=None,
        description=(
            "Months (1-12) when this rate applies. "
            "null = all months. Used with seasonal tariffs like Ausgrid "
            "where peak rates only apply Jun-Aug & Nov-Mar."
        ),
    )

    public_holidays: str | None = Field(
        default=None,
        description=(
            "How public holidays treat a weekday or weekend window: 'included' = the window "
            "applies on a public holiday as on any other day of its kind; 'excluded' = a "
            "public holiday is not part of the window; 'calendar' = the window follows the "
            "calendar day and ignores public holidays. null for a window on every day"
        ),
    )

    model_config = {"from_attributes": True}


class TariffExportResponse(BaseModel):
    """
    Export terms of a tariff version for one set of days: the credit and charge for energy sent
    to the grid, with their windows and seasons, and any free export allowance.
    """

    credit_rate: float | None = Field(
        default=None, description="Export credit rate in $/kWh (paid to customer)"
    )
    credit_window_start: str | None = Field(
        default=None,
        description=(
            "Start of export credit window (HH:MM). null with the end = the credit applies all day"
        ),
    )
    credit_window_end: str | None = Field(
        default=None, description="End of export credit window (HH:MM)"
    )
    credit_season_months: list[int] | None = Field(
        default=None, description="Months (1-12) when export credits apply; null = every month"
    )
    charge_rate: float | None = Field(
        default=None,
        description="Export charge rate in $/kWh (charged to customer for exporting)",
    )
    charge_window_start: str | None = Field(
        default=None,
        description=(
            "Start of export charge window (HH:MM). null with the end = the charge applies all day"
        ),
    )
    charge_window_end: str | None = Field(
        default=None, description="End of export charge window (HH:MM)"
    )
    charge_season_months: list[int] | None = Field(
        default=None, description="Months when the export charge applies; null = every month"
    )
    free_threshold_kwh: float | None = Field(
        default=None, description="Export threshold below which no charge applies"
    )
    days: str = Field(description="Days this export pricing applies")

    free_threshold_period: str | None = Field(
        default=None,
        description=(
            "Period the free export allowance is counted over: 'day' or 'year'. "
            "null when the export pricing has no free allowance"
        ),
    )
    free_threshold_rollover: str | None = Field(
        default=None,
        description=(
            "Whether unused allowance carries over: 'none' = no carry over; "
            "'billing_period' = the allowance pools across the billing period; "
            "'billing_period_like_days' = it pools across days of the same kind in the "
            "billing period. null when the export pricing has no free allowance"
        ),
    )
    public_holidays: str | None = Field(
        default=None,
        description=(
            "How public holidays treat a weekday or weekend window: 'included' = the window "
            "applies on a public holiday as on any other day of its kind; 'excluded' = a "
            "public holiday is not part of the window; 'calendar' = the window follows the "
            "calendar day and ignores public holidays. null for a window on every day"
        ),
    )

    model_config = {"from_attributes": True}


class TariffSummaryResponse(BaseModel):
    """
    A tariff in a DNSP's list: the version in effect today, without its rates, from
    /api/v1/tariffs/{dnsp}.
    """

    code: str = Field(description="Network Tariff Code (NTC)")
    name: str = Field(description="Human-readable tariff name")
    tariff_type: str = Field(
        description=(
            "Tariff structure type: 'flat', 'tou' (time-of-use), "
            "'tou_demand' (time-of-use + demand), 'demand', "
            "'controlled_load', 'tou_export' (two-way/solar). It does not indicate "
            "exports: read the export list for those."
        )
    )
    tariff_class: str = Field(
        description=(
            "Tariff class as the DNSP's price list states it: 'residential', 'business' "
            "or 'large'"
        )
    )
    closed_to_new_customers: bool = Field(
        description=(
            "True when the price list marks the tariff closed: existing customers keep "
            "it, new customers cannot take it"
        )
    )
    effective_from: str = Field(
        description="First date this version applies (YYYY-MM-DD), on the DNSP's local date"
    )
    effective_to: str | None = Field(
        default=None,
        description=(
            "First date this version no longer applies (YYYY-MM-DD): the next version's "
            "effective_from. Null for the newest version"
        ),
    )

    model_config = {"from_attributes": True}


class TariffDetailResponse(BaseModel):
    """
    A tariff version with all its prices: supply charge, energy rates, demand charges and export
    terms. From /api/v1/tariffs/{dnsp}/{tariff} (the version in effect today) and its /history
    (every version).
    """

    dnsp: str = Field(description="DNSP code this tariff belongs to")
    code: str = Field(description="Network Tariff Code (NTC)")
    name: str = Field(description="Human-readable tariff name")
    tariff_type: str = Field(
        description=(
            "Tariff structure type: 'flat', 'tou', 'tou_demand', "
            "'demand', 'controlled_load', 'tou_export'. It does not indicate "
            "exports: read the export list for those."
        )
    )
    tariff_class: str = Field(
        description=(
            "Tariff class as the DNSP's price list states it: 'residential', 'business' "
            "or 'large'"
        )
    )
    closed_to_new_customers: bool = Field(
        description=(
            "True when the price list marks the tariff closed: existing customers keep "
            "it, new customers cannot take it"
        )
    )
    effective_from: str = Field(
        description="First date this version applies (YYYY-MM-DD), on the DNSP's local date"
    )
    effective_to: str | None = Field(
        default=None,
        description=(
            "First date this version no longer applies (YYYY-MM-DD): the next version's "
            "effective_from. Null for the newest version"
        ),
    )
    daily_supply_charge: float | None = Field(
        default=None,
        description="Fixed daily network access charge in $/day (excluding GST)",
    )
    demand: TariffDemandResponse | None = Field(
        default=None,
        description=(
            "The highest-rate demand charge, a tie going to the earliest start, with that "
            "charge's unit ('kW' or 'kVA'). Null when the tariff has no demand charge. Its "
            "0.8.0 fields are unchanged and a later release removes it: read demand_charges. "
            "See /api/v1/docs/demand-methodology for per-DNSP calculation details."
        ),
    )
    demand_charges: list[DemandChargeResponse] = Field(
        description=(
            "Every demand charge of the tariff, highest rate first and then earliest start. "
            "Rows with equal period and months are one charge, measured over each row's "
            "window, with the same rate, unit, measurement_method, peak_period and "
            "billed_months. Empty when the tariff has none. Supersedes demand, which stays "
            "until a later release removes it"
        ),
    )
    time_basis: str = Field(
        description=(
            "Clock every window of the tariff is written in: 'local' = local time, "
            "daylight saving included; 'standard' = standard time all year"
        )
    )
    prices_expected_until: str | None = Field(
        default=None,
        description=(
            "Date (YYYY-MM-DD) until which these prices are expected to hold. "
            "Informational: it does not change which version is in effect"
        ),
    )
    rates: list[TariffRateResponse] = Field(
        description="Energy consumption rates ($/kWh) by time period"
    )
    export: list[TariffExportResponse] = Field(
        description=(
            "Solar/battery export pricing (empty if not a two-way tariff). tariff_type does "
            "not indicate exports: read this list. The service states export allowances and "
            "does not calculate export charges in dollars; /api/v1/calculate/current-rate "
            "gives the export pricing that applies at a requested datetime"
        )
    )
    source_url: str | None = Field(
        default=None,
        description="URL of the official DNSP price list this data was sourced from",
    )
    last_verified: str | None = Field(
        default=None,
        description="ISO 8601 datetime when this data was last verified against source",
    )

    model_config = {"from_attributes": True}


class CurrentRateRequest(BaseModel):
    dnsp: str
    tariff: str
    datetime: str  # ISO 8601


class DemandChargeInEffect(BaseModel):
    """
    A demand charge of the tariff version in effect on the local date of the requested
    `datetime`, and whether `datetime` falls inside its window.
    """

    period: str = Field(description="Demand period, e.g. 'peak'")
    rate: float = Field(description="Demand charge rate per unit per month")
    unit: str = Field(description="Billing unit: 'kW' or 'kVA'")
    peak_period: str = Field(
        description="Period over which the peak is measured: 'month' or 'rolling_12_months'"
    )
    active: bool = Field(
        description="Whether the requested `datetime` falls inside this charge's window"
    )


class ExportInEffect(BaseModel):
    """
    The export terms of the tariff version in effect: the credit and charge that apply at the
    requested `datetime`, and the free export allowance.
    """

    credit_rate: float | None = Field(
        description=(
            "$/kWh earned per exported kWh at the requested `datetime`. Null outside the "
            "credit window, "
            "its months, days and public holiday rule, or when the tariff pays no credit"
        )
    )
    charge_rate: float | None = Field(
        description=(
            "$/kWh charged per exported kWh above the free allowance at the requested "
            "`datetime`. Null "
            "outside the charge window, its months, days and public holiday rule, or when "
            "the tariff charges nothing"
        )
    )
    free_threshold_kwh: float | None = Field(
        description=(
            "Free export allowance before charge_rate applies. The service does not hold "
            "metered exports, so the client keeps the balance. Null when charge_rate is null"
        )
    )
    free_threshold_period: str | None = Field(
        description=(
            "Period the free export allowance is counted over: 'day' or 'year'. "
            "Null when charge_rate is null"
        )
    )
    free_threshold_rollover: str | None = Field(
        description=(
            "Whether unused allowance carries over: 'none', 'billing_period' or "
            "'billing_period_like_days', as on /tariffs/{dnsp}/{code}. "
            "Null when charge_rate is null"
        )
    )


class CurrentRateResponse(BaseModel):
    """
    The energy rate, demand charges and export pricing that apply at the requested
    `datetime`, from /api/v1/calculate/current-rate.
    """

    dnsp: str = Field(description="DNSP code")
    tariff: str = Field(description="Tariff code")
    datetime: str = Field(description="The requested `datetime`, as given")
    period: str = Field(
        description=(
            "Active rate period at the requested `datetime`. Values: " + RATE_PERIOD_VALUES +
            " 'none' = no single rate applies."
        )
    )
    rate: float | None = Field(
        description=(
            "Energy rate in $/kWh for this period. Null when period is 'none': the time is "
            "outside the tariff's rate windows, the tariff has no energy rates, or the rate "
            "depends on consumption"
        )
    )
    in_demand_window: bool = Field(
        description=(
            "Whether the requested `datetime` falls within the demand measurement window. "
            "If true, consumption at that time contributes to the monthly peak demand "
            "calculation (which determines the demand charge). "
            "Only relevant for 'tou_demand' and 'demand' tariff types. "
            "True when any entry of demand_charges is active."
        )
    )
    demand_charges: list[DemandChargeInEffect] = Field(
        description=(
            "Every demand charge billed on the local date of `datetime`, on the tariff's "
            "clock: by billed_months, or months where null. Rows sharing period and months "
            "are one entry"
        )
    )
    unit: str = Field(default="$/kWh", description="Unit for the rate field")
    export: ExportInEffect | None = Field(
        description=(
            "Export pricing that applies at the requested `datetime`. Null when the tariff "
            "version has no "
            "export pricing"
        )
    )


class DemandSurchargeRequest(BaseModel):
    dnsp: str
    tariff: str
    peak_demand_kw: float


class DemandSurchargeResponse(BaseModel):
    """
    A peak demand expressed as a monthly demand charge and an equivalent $/kWh surcharge over
    the demand window hours, from /api/v1/calculate/demand-surcharge.
    """

    dnsp: str = Field(description="DNSP code")
    tariff: str = Field(description="Tariff code")
    peak_demand_kw: float = Field(
        description=(
            "The peak demand value used for calculation, read in demand_unit (kW or kVA). "
            "The name is kept for compatibility"
        )
    )
    demand_rate: float = Field(description="Demand charge rate in $ per demand_unit per month")
    demand_unit: str = Field(
        description="Billing unit of demand_rate and peak_demand_kw: 'kW' or 'kVA'"
    )
    demand_window_hours_per_month: float = Field(
        description=(
            "Total hours per month the demand window is active, in a 30-day month: "
            "a weekday window counts 5/7 of the days, a weekend window 2/7. "
            "Used to amortize the demand charge into a per-kWh surcharge."
        )
    )
    surcharge_per_kwh: float = Field(
        description=(
            "Demand charge amortized as $/kWh. Calculated as: "
            "monthly_demand_charge / (peak_demand_kw × demand_window_hours_per_month). "
            "Useful for comparing demand cost impact against energy rates."
        )
    )
    monthly_demand_charge: float = Field(
        description=(
            "Total monthly demand charge in $. "
            "Calculated as: peak_demand_kw × demand_rate"
        )
    )
    unit: str = Field(default="$/kWh", description="Unit for surcharge_per_kwh")


class DemandWindow(BaseModel):
    """A stretch of time inside a demand window, with the highest demand rate covering it."""

    start: str = Field(
        description="Window start, ISO 8601 in the DNSP's local offset; inclusive"
    )
    end: str = Field(
        description="Window end, ISO 8601 in the DNSP's local offset; exclusive"
    )
    rate: float = Field(
        description="Demand rate of this stretch, the highest charge covering it"
    )


class ChargeWindow(BaseModel):
    """A stretch of time inside one demand charge's window."""

    start: str = Field(
        description="Window start, ISO 8601 in the DNSP's local offset; inclusive"
    )
    end: str = Field(
        description="Window end, ISO 8601 in the DNSP's local offset; exclusive"
    )


class DemandChargeWindows(DemandChargeResponse):
    """A demand charge with its own windows in the requested range."""

    windows: list[ChargeWindow] = Field(
        description=(
            "This charge's own windows within [start, end): half-open, clipped to the "
            "range, sorted, not merged with other charges"
        )
    )


class DemandWindowsResponse(BaseModel):
    """
    The demand windows of a tariff over a time range, merged and per charge, from
    /api/v1/calculate/demand-windows.
    """

    dnsp: str = Field(description="DNSP code")
    tariff: str = Field(description="Tariff code")
    start: str = Field(description="Range start, as requested")
    end: str = Field(description="Range end, as requested")
    windows: list[DemandWindow] = Field(
        description=(
            "Demand windows within [start, end): half-open, clipped to the range, "
            "sorted. Where charges overlap the higher rate takes the stretch; "
            "adjacent stretches merge only at an equal rate. Empty for a tariff "
            "with no demand charge."
        )
    )
    charges: list[DemandChargeWindows] = Field(
        description=(
            "Each demand charge with a window in the range, with its own windows. "
            "Rows sharing period and months are one charge, with its first row's fields. "
            "Highest rate first, then earliest start. A charge that changes between "
            "tariff versions in the range has one entry per version. The full charge "
            "list is on /tariffs/{dnsp}/{code}."
        )
    )


class ErrorResponse(BaseModel):
    """An error returned instead of the requested resource."""

    detail: str = Field(description="What was wrong with the request")
