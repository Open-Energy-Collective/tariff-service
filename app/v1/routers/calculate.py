"""Calculation endpoints for rate lookup and demand surcharge."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.v1.database import get_db
from app.v1.models.tariff import Tariff
from app.v1.routers.tariffs import demand_charge_fields
from app.v1.schemas.tariff import (
    ChargeWindow,
    CurrentRateResponse,
    DemandChargeInEffect,
    DemandChargeWindows,
    DemandSurchargeResponse,
    DemandWindow,
    DemandWindowsResponse,
    ErrorResponse,
    ExportInEffect,
)
from app.v1.services.rate_calculator import (
    calculate_demand_surcharge,
    demand_charge_order,
    demand_charges_at,
    export_spans,
    get_current_rate,
)
from app.v1.services.tariff_service import (
    demand_charge_windows_in_effect,
    get_dnsp,
    get_tariff_detail,
    get_tariff_history,
    merge_charge_windows,
)

router = APIRouter(prefix="/api/v1/calculate", tags=["Calculate"])

OUT_OF_RANGE = "Datetime is outside the supported date range"


def _errors(bad_request: str) -> dict:
    """OpenAPI entries for a calculate route's 400 and 404 responses."""
    return {
        400: {"model": ErrorResponse, "description": bad_request},
        404: {"model": ErrorResponse, "description": "Tariff not found for the DNSP"},
    }


def _export_in_effect(tariff: Tariff, at: datetime) -> ExportInEffect | None:
    """The export pricing at an aware instant; None when the version has no export row."""
    if not tariff.exports:
        return None
    instant = at.astimezone(UTC)
    spans = export_spans(tariff, instant, instant + timedelta(minutes=1))
    # A window opening later within the probe minute is not in effect yet.
    rates = {kind: rate for start, _, kind, rate in spans if start <= instant}
    # The seed build refuses a second export row.
    row = tariff.exports[0]
    charged = "charge" in rates
    return ExportInEffect(
        credit_rate=rates.get("credit"),
        charge_rate=rates.get("charge"),
        free_threshold_kwh=row.free_threshold_kwh if charged else None,
        free_threshold_period=row.free_threshold_period if charged else None,
        free_threshold_rollover=row.free_threshold_rollover if charged else None,
    )


@router.get(
    "/current-rate",
    response_model=CurrentRateResponse,
    responses={
        **_errors("Invalid datetime, or outside the supported date range"),
        404: {
            "model": ErrorResponse,
            "description": (
                "Tariff not found for the DNSP, or no version in effect on that local date"
            ),
        },
    },
)
def current_rate(
    dnsp: str = Query(
        ..., description="DNSP code, e.g. 'energex'",
        json_schema_extra={"example": "energex"},
    ),
    tariff: str = Query(
        ..., description="Tariff code, e.g. '3900'",
        json_schema_extra={"example": "3900"},
    ),
    dt: str = Query(
        ...,
        alias="datetime",
        description=(
            "ISO 8601 datetime, e.g. '2026-07-20T17:30:00+10:00'. Resolved in the "
            "DNSP's local time; a value without an offset is taken as that local time. "
            "The tariff version in effect on that local date is used."
        ),
        json_schema_extra={"example": "2026-07-20T17:30:00+10:00"},
    ),
    db: Session = Depends(get_db),
) -> CurrentRateResponse:
    """Get the rate, demand charges and export pricing that apply at the requested `datetime`.

    The tariff version in effect on the local date of `datetime` is used, and
    every window, month and public holiday is judged on the tariff's `time_basis` clock.
    `period` is `none` and `rate` null when no single rate applies: the time is
    outside the tariff's rate windows, the tariff has no energy rates, or the rate
    depends on consumption. `demand_charges` lists every charge billed on that date;
    `in_demand_window` is true when any of them is active. `export` gives the credit
    and charge that apply; a rate the tariff gives no window applies all day, within its
    months, `days` and public holiday rule. The free allowance balance is the
    client's: the service holds no metered exports.
    """
    not_found = HTTPException(
        status_code=404, detail=f"Tariff '{tariff}' not found for DNSP '{dnsp}'"
    )
    dnsp_obj = get_dnsp(db, dnsp)
    if not dnsp_obj:
        raise not_found

    try:
        parsed_dt = datetime.fromisoformat(dt.replace(" ", "+"))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=400, detail=f"Invalid datetime format: '{dt}'. Use ISO 8601."
        )
    zone = ZoneInfo(dnsp_obj.timezone)
    if parsed_dt.tzinfo is None:
        # A value without an offset is on the DNSP's local clock (#39).
        parsed_dt = parsed_dt.replace(tzinfo=zone)
    try:
        parsed_dt = parsed_dt.astimezone(zone)
    except OverflowError:
        raise HTTPException(status_code=400, detail=OUT_OF_RANGE)
    tariff_obj = get_tariff_detail(db, dnsp, tariff, on=parsed_dt.date())
    if not tariff_obj:
        raise not_found
    period_name, rate = get_current_rate(tariff_obj, parsed_dt)
    charges = demand_charges_at(tariff_obj, parsed_dt)
    try:
        export = _export_in_effect(tariff_obj, parsed_dt)
    except OverflowError:
        raise HTTPException(status_code=400, detail=OUT_OF_RANGE)

    return CurrentRateResponse(
        dnsp=dnsp,
        tariff=tariff,
        datetime=dt,
        period=period_name,
        rate=rate,
        export=export,
        in_demand_window=any(active for _, active in charges),
        demand_charges=[
            DemandChargeInEffect(
                period=charge.period,
                rate=charge.rate,
                unit=charge.unit,
                peak_period=charge.peak_period,
                active=active,
            )
            for charge, active in sorted(charges, key=lambda ca: demand_charge_order(ca[0]))
        ],
    )


@router.get(
    "/demand-surcharge",
    response_model=DemandSurchargeResponse,
    responses=_errors("The tariff has no demand charge"),
)
def demand_surcharge(
    dnsp: str = Query(
        ..., description="DNSP code",
        json_schema_extra={"example": "energex"},
    ),
    tariff: str = Query(
        ..., description="Tariff code",
        json_schema_extra={"example": "3900"},
    ),
    peak_demand_kw: float = Query(
        ...,
        description=(
            "Peak demand, read in the tariff's demand unit (kW or kVA, returned as "
            "demand_unit). The name is kept for compatibility"
        ),
        json_schema_extra={"example": 4.5},
    ),
    db: Session = Depends(get_db),
) -> DemandSurchargeResponse:
    """Calculate the monthly demand charge and its per-kWh surcharge for a peak demand.

    Uses the tariff's highest-rate demand charge in its version in effect today, on the
    DNSP's local date. `peak_demand_kw` is read in the tariff's demand unit, returned
    as `demand_unit` (`kW` or `kVA`); the parameter keeps its name. A tariff with no
    demand charge returns 400.
    """
    tariff_obj = get_tariff_detail(db, dnsp, tariff)
    if not tariff_obj:
        raise HTTPException(
            status_code=404, detail=f"Tariff '{tariff}' not found for DNSP '{dnsp}'"
        )

    if not tariff_obj.demand:
        raise HTTPException(
            status_code=400,
            detail=f"Tariff '{tariff}' does not have a demand charge component",
        )

    surcharge, monthly_charge, window_hours = calculate_demand_surcharge(
        tariff_obj.demand_group, peak_demand_kw
    )

    return DemandSurchargeResponse(
        dnsp=dnsp,
        tariff=tariff,
        peak_demand_kw=peak_demand_kw,
        demand_rate=tariff_obj.demand.rate,
        demand_unit=tariff_obj.demand.unit,
        demand_window_hours_per_month=window_hours,
        surcharge_per_kwh=round(surcharge, 5),
        monthly_demand_charge=round(monthly_charge, 2),
    )


MAX_DEMAND_WINDOW_RANGE = timedelta(days=31)


def _parse_aware(name: str, value: str) -> datetime:
    """Parse an ISO 8601 query value that must carry a UTC offset; 400 otherwise."""
    try:
        parsed = datetime.fromisoformat(value.replace(" ", "+"))
    except (ValueError, TypeError):
        raise HTTPException(
            status_code=400, detail=f"Invalid {name}: '{value}'. Use ISO 8601."
        )
    if parsed.tzinfo is None:
        raise HTTPException(
            status_code=400,
            detail=f"{name} '{value}' has no UTC offset. Use ISO 8601 with an offset.",
        )
    return parsed


@router.get(
    "/demand-windows",
    response_model=DemandWindowsResponse,
    responses={
        **_errors(
            "Invalid or naive datetime, end not after start, range over 31 days, "
            "or outside the supported date range"
        ),
        404: {
            "model": ErrorResponse,
            "description": "Tariff not found for the DNSP, or a date in the range has no version",
        },
    },
)
def demand_windows_in_range(
    dnsp: str = Query(
        ..., description="DNSP code",
        json_schema_extra={"example": "energex"},
    ),
    tariff: str = Query(
        ..., description="Tariff code",
        json_schema_extra={"example": "3800"},
    ),
    start: str = Query(
        ..., description="Range start, ISO 8601 with an offset",
        json_schema_extra={"example": "2026-10-23T00:00:00+10:00"},
    ),
    end: str = Query(
        ..., description="Range end, ISO 8601 with an offset; after start, at most 31 days on",
        json_schema_extra={"example": "2026-10-30T00:00:00+10:00"},
    ),
    db: Session = Depends(get_db),
) -> DemandWindowsResponse:
    """Demand windows of a tariff over [start, end), at most 31 days.

    Windows follow `/calculate/current-rate`'s `in_demand_window`, on the tariff's
    clock: half-open, clipped to the range, sorted, each bound in the DNSP's local
    offset. Where charges overlap the higher rate takes the stretch, and adjacent
    stretches merge only at an equal rate. `charges` lists each demand charge with
    its own windows, unmerged, so a client measures each charge's peak; rows sharing
    `period` and `months` are one charge, listed with its first row's fields. Each local
    date uses the tariff version in effect on that date; a range with a date no
    version covers returns 404.
    """
    not_found = HTTPException(
        status_code=404, detail=f"Tariff '{tariff}' not found for DNSP '{dnsp}'"
    )
    if not get_tariff_history(db, dnsp, tariff):
        raise not_found

    range_start = _parse_aware("start", start)
    range_end = _parse_aware("end", end)
    if range_end <= range_start:
        raise HTTPException(status_code=400, detail="end must be after start")
    if range_end - range_start > MAX_DEMAND_WINDOW_RANGE:
        raise HTTPException(
            status_code=400, detail="Range from start to end must be at most 31 days"
        )

    tz = ZoneInfo(get_dnsp(db, dnsp).timezone)
    try:
        per_charge = demand_charge_windows_in_effect(db, dnsp, tariff, tz, range_start, range_end)
    except OverflowError:
        raise HTTPException(status_code=400, detail=OUT_OF_RANGE)
    if per_charge is None:
        raise HTTPException(
            status_code=404,
            detail=f"Tariff '{tariff}' has no version in effect for every date in the range",
        )
    return DemandWindowsResponse(
        dnsp=dnsp,
        tariff=tariff,
        start=start,
        end=end,
        windows=[
            DemandWindow(start=s.isoformat(), end=e.isoformat(), rate=rate)
            for s, e, rate in merge_charge_windows(per_charge, tz)
        ],
        charges=[
            DemandChargeWindows(
                **demand_charge_fields(c),
                windows=[ChargeWindow(start=s.isoformat(), end=e.isoformat()) for s, e in spans],
            )
            for c, spans in per_charge
        ],
    )
