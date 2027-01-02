"""Tariff query endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Path
from sqlalchemy.orm import Session

from app.v1.database import get_db
from app.v1.models.tariff import TariffDemandCharge
from app.v1.schemas.tariff import (
    DemandChargeResponse,
    TariffDemandResponse,
    TariffDetailResponse,
    TariffExportResponse,
    TariffRateResponse,
    TariffSummaryResponse,
)
from app.v1.services.rate_calculator import demand_charge_order
from app.v1.services.tariff_service import (
    get_tariff_detail,
    get_tariff_history,
    get_tariffs_for_dnsp,
)

router = APIRouter(prefix="/api/v1/tariffs", tags=["Tariffs"])


def _parse_season_months(raw: str | None) -> list[int] | None:
    if raw is None:
        return None
    return json.loads(raw)


def demand_charge_fields(c: TariffDemandCharge) -> dict:
    """The published fields of a stored demand charge."""
    return {
        "period": c.period,
        "rate": c.rate,
        "unit": c.unit,
        "start": c.start,
        "end": c.end,
        "days": c.days,
        "public_holidays": c.public_holidays,
        "months": _parse_season_months(c.months),
        "measurement_method": c.measurement_method,
        "peak_period": c.peak_period,
        "billed_months": _parse_season_months(c.billed_months),
    }


def demand_charge_response(c: TariffDemandCharge) -> DemandChargeResponse:
    return DemandChargeResponse(**demand_charge_fields(c))


def _build_detail_response(tariff) -> TariffDetailResponse:
    """Build a full tariff detail response from ORM object."""
    demand_resp = None
    demand = tariff.demand
    if demand:
        demand_resp = TariffDemandResponse(
            rate=demand.rate,
            unit=demand.unit,
            window_start=demand.start,
            window_end=demand.end,
            measurement_method=demand.measurement_method,
            days=demand.days,
            season_months=_parse_season_months(demand.months),
        )

    rates_resp = [
        TariffRateResponse(
            period=r.period_name,
            rate=r.rate,
            start_time=r.start_time,
            end_time=r.end_time,
            days=r.days,
            season=r.season,
            season_months=_parse_season_months(r.season_months),
            public_holidays=r.public_holidays,
        )
        for r in tariff.rates
    ]

    export_resp = [
        TariffExportResponse(
            credit_rate=e.credit_rate,
            credit_window_start=e.credit_window_start,
            credit_window_end=e.credit_window_end,
            credit_season_months=_parse_season_months(e.credit_season_months),
            charge_rate=e.charge_rate,
            charge_window_start=e.charge_window_start,
            charge_window_end=e.charge_window_end,
            charge_season_months=_parse_season_months(e.charge_season_months),
            free_threshold_kwh=e.free_threshold_kwh,
            days=e.days,
            free_threshold_period=e.free_threshold_period,
            free_threshold_rollover=e.free_threshold_rollover,
            public_holidays=e.public_holidays,
        )
        for e in tariff.exports
    ]

    charges_resp = [
        demand_charge_response(c) for c in sorted(tariff.demand_charges, key=demand_charge_order)
    ]

    return TariffDetailResponse(
        dnsp=tariff.dnsp.code,
        code=tariff.code,
        name=tariff.name,
        tariff_type=tariff.tariff_type,
        tariff_class=tariff.tariff_class,
        closed_to_new_customers=tariff.closed_to_new_customers,
        effective_from=tariff.effective_from,
        effective_to=tariff.effective_to,
        daily_supply_charge=tariff.daily_supply_charge,
        demand=demand_resp,
        demand_charges=charges_resp,
        time_basis=tariff.time_basis,
        prices_expected_until=tariff.prices_expected_until,
        rates=rates_resp,
        export=export_resp,
        source_url=tariff.source_url,
        last_verified=tariff.last_verified,
    )


@router.get("/{dnsp_code}", response_model=list[TariffSummaryResponse])
def list_tariffs(
    dnsp_code: str = Path(..., json_schema_extra={"example": "energex"}),
    db: Session = Depends(get_db),
) -> list[TariffSummaryResponse]:
    """List the tariffs in effect today for a DNSP, one version per code, ordered by code.

    Today is the DNSP's local date. 404 when the DNSP has no tariff in effect.
    """
    tariffs = get_tariffs_for_dnsp(db, dnsp_code)
    if not tariffs:
        raise HTTPException(status_code=404, detail=f"No tariffs found for DNSP '{dnsp_code}'")
    return [
        TariffSummaryResponse(
            code=t.code,
            name=t.name,
            tariff_type=t.tariff_type,
            tariff_class=t.tariff_class,
            closed_to_new_customers=t.closed_to_new_customers,
            effective_from=t.effective_from,
            effective_to=t.effective_to,
        )
        for t in tariffs
    ]


@router.get("/{dnsp_code}/{tariff_code}", response_model=TariffDetailResponse)
def get_tariff(
    dnsp_code: str = Path(..., json_schema_extra={"example": "energex"}),
    tariff_code: str = Path(..., json_schema_extra={"example": "3900"}),
    db: Session = Depends(get_db),
) -> TariffDetailResponse:
    """Get the full detail of a tariff's version in effect today, on the DNSP's local date.

    Rates, demand charges and export terms, each window on the tariff's `time_basis`
    clock. 404 when no version is in effect.
    """
    tariff = get_tariff_detail(db, dnsp_code, tariff_code)
    if not tariff:
        raise HTTPException(
            status_code=404,
            detail=f"Tariff '{tariff_code}' not found for DNSP '{dnsp_code}'",
        )
    return _build_detail_response(tariff)


@router.get("/{dnsp_code}/{tariff_code}/history", response_model=list[TariffDetailResponse])
def get_tariff_versions(
    dnsp_code: str = Path(..., json_schema_extra={"example": "energex"}),
    tariff_code: str = Path(..., json_schema_extra={"example": "3900"}),
    db: Session = Depends(get_db),
) -> list[TariffDetailResponse]:
    """Get every stored version of a tariff, newest `effective_from` first."""
    tariffs = get_tariff_history(db, dnsp_code, tariff_code)
    if not tariffs:
        raise HTTPException(
            status_code=404,
            detail=f"Tariff '{tariff_code}' not found for DNSP '{dnsp_code}'",
        )
    return [_build_detail_response(t) for t in tariffs]
