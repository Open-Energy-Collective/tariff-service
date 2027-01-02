"""Documentation endpoints for tariff methodology explanations."""

import json

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.v1.database import get_db
from app.v1.models.tariff import Dnsp, Tariff
from app.v1.services.tariff_service import get_tariffs_for_dnsp

router = APIRouter(prefix="/api/v1/docs", tags=["Documentation"])


class DnspDemandMethodology(BaseModel):
    """How one DNSP measures and bills demand charges."""

    dnsp_code: str = Field(description="DNSP code")
    dnsp_name: str = Field(description="DNSP name")
    has_demand_tariffs: bool = Field(description="Whether this DNSP offers demand tariffs")
    tariff_code: str | None = Field(
        default=None,
        description=(
            "Code of the tariff this entry describes: of the DNSP's tariffs in effect with a "
            "demand charge, residential first, then open to new customers first, then by "
            "code. null for a DNSP with no demand tariff"
        ),
    )
    measurement_method: str | None = Field(
        default=None, description="How peak demand is measured"
    )
    measurement_explanation: str | None = Field(
        default=None, description="Plain-English explanation of the measurement method"
    )
    window: str | None = Field(
        default=None, description="Demand window times, on the tariff clock, which is named"
    )
    days: str | None = Field(
        default=None, description="Which days the demand window applies"
    )
    seasonal_applicability: str | None = Field(
        default=None,
        description=(
            "When the demand charge applies across the year: the months its peak is measured "
            "in and, where they differ, the months it is billed"
        ),
    )
    rate_unit: str = Field(
        default="$/kW/month",
        description="Unit of tariff_code's demand rate: '$/kW/month' or '$/kVA/month'",
    )
    rate_units: list[str] | None = Field(
        default=None,
        description=(
            "Every demand rate unit across the DNSP's demand tariffs in effect, sorted. "
            "null for a DNSP with no demand tariff"
        ),
    )
    calculation_example: str | None = Field(
        default=None, description="Worked example of how the demand charge is calculated"
    )
    source_url: str | None = Field(
        default=None, description="Link to official DNSP pricing documentation"
    )


class DemandMethodologyResponse(BaseModel):
    """How each DNSP calculates demand charges, from /api/v1/docs/demand-methodology."""

    title: str = Field(description="Document title")
    description: str = Field(description="Overview of demand charges")
    dnsps: list[DnspDemandMethodology] = Field(
        description="Per-DNSP demand methodology details"
    )


MEASUREMENT_EXPLANATIONS = {
    "30min_avg": (
        "The average power draw ({unit}) over the highest 30-minute interval within "
        "the demand window during the billing month. Your meter records consumption "
        "in 30-minute blocks; the block with the highest average is your peak demand "
        "for that month."
    ),
    "30min_max": (
        "The maximum power draw ({unit}) recorded in any 30-minute interval within "
        "the demand window during the billing month. This is typically the single "
        "highest 30-minute reading your meter records during peak hours."
    ),
    "daily_window_avg": (
        "The average power draw ({unit}) over the demand window on each day. The "
        "measured peak is the highest daily value during the billing month."
    ),
    "monthly_peak": (
        "The highest power draw ({unit}) recorded within the demand window during the "
        "billing month."
    ),
}

# The same methods for a charge whose peak_period is rolling_12_months.
ROLLING_MEASUREMENT_EXPLANATIONS = {
    "30min_avg": (
        "The average power draw ({unit}) over the highest 30-minute interval within "
        "the demand window over the last 12 months. The chargeable value is the highest "
        "30-minute average in those 12 months, not only in the billing month."
    ),
    "30min_max": (
        "The maximum power draw ({unit}) recorded in any 30-minute interval within "
        "the demand window over the last 12 months. The chargeable value is the highest "
        "30-minute reading in those 12 months, not only in the billing month."
    ),
    "daily_window_avg": (
        "The average power draw ({unit}) over the demand window on each day. The "
        "measured peak is the highest daily value over the last 12 months, not only in "
        "the billing month."
    ),
    "monthly_peak": (
        "The highest power draw ({unit}) recorded within the demand window over the last "
        "12 months, not only in the billing month."
    ),
}

MEASUREMENT_QUANTITY = {"kW": "power draw", "kVA": "apparent power"}


def measurement_explanation(
    method: str | None, unit: str, peak_period: str = "month"
) -> str | None:
    """The measurement text for `method` over `peak_period`, in the tariff's demand unit."""
    templates = (
        ROLLING_MEASUREMENT_EXPLANATIONS
        if peak_period == "rolling_12_months"
        else MEASUREMENT_EXPLANATIONS
    )
    template = templates.get(method)
    if template is None:
        return None
    return template.replace("power draw ({unit})", f"{MEASUREMENT_QUANTITY[unit]} ({unit})")


SEASON_EXPLANATIONS = {
    None: "Year-round — demand charges apply every month.",
    "[1, 2, 3, 6, 7, 8, 11, 12]": (
        "High season only — demand charges apply in summer (Nov-Mar) and winter "
        "(Jun-Aug). No demand charges in the shoulder months of April, May, "
        "September, and October."
    ),
}


def season_explanation(months: str | None, billed_months: str | None) -> str:
    """When a charge applies, from its stored `months` and `billed_months` JSON lists.

    A charge billed in other months than its peak is measured in states both.
    """
    if not months:
        return SEASON_EXPLANATIONS[None]
    billed = set(json.loads(billed_months or months))
    if billed == set(json.loads(months)):
        return SEASON_EXPLANATIONS.get(months, f"Applies in months: {months}")
    when = "every month" if len(billed) == 12 else f"in months: {billed_months}"
    return f"Peak measured in months: {months}. Billed {when}."


CALCULATION_EXAMPLES = {
    "energex": (
        "Example (Energex NTC 3900, Residential ToU Demand & Energy):\n"
        "• Your highest 30-min average demand this month was 4.5 kW\n"
        "• Demand rate: $7.00/kW/month\n"
        "• Monthly demand charge: 4.5 kW × $7.00 = $31.50\n"
        "• This is in addition to your energy charges ($/kWh) and daily supply charge"
    ),
    "ausgrid": (
        "Example (Ausgrid EA111, Residential Demand (Introductory)):\n"
        "• Your highest 30-min demand this month (3pm-9pm, high season) was 5.2 kW\n"
        "• Demand rate: $0.43752/kW/month\n"
        "• Monthly demand charge: 5.2 kW × $0.43752 = $2.275104, about $2.28\n"
        "• Outside high season (Apr/May/Sep/Oct), no demand charge applies\n"
        "• This is in addition to your energy charges ($/kWh) and daily supply charge"
    ),
}


STANDARD_TIME_NAMES = {
    "Australia/Sydney": "AEST",
    "Australia/Melbourne": "AEST",
    "Australia/Brisbane": "AEST",
    "Australia/Hobart": "AEST",
    "Australia/Adelaide": "ACST",
    "Australia/Darwin": "ACST",
    "Australia/Perth": "AWST",
}


def described_tariff(tariffs: list[Tariff]) -> Tariff | None:
    """The tariff a methodology entry describes, from the DNSP's tariffs in effect.

    Of the tariffs with a demand charge: residential first, then open to new customers
    first, then by code. None when no tariff has a demand charge.
    """
    with_demand = [t for t in tariffs if t.demand_charges]
    return min(
        with_demand,
        key=lambda t: (t.tariff_class != "residential", t.closed_to_new_customers, t.code),
        default=None,
    )


def window_basis(time_basis: str, timezone: str) -> str:
    """Names the clock a demand window runs on: local time, or the zone's standard time."""
    if time_basis != "standard":
        return "local time"
    name = STANDARD_TIME_NAMES.get(timezone)
    return f"{name}, standard time" if name else "standard time"


@router.get("/demand-methodology", response_model=DemandMethodologyResponse)
def demand_methodology(db: Session = Depends(get_db)) -> DemandMethodologyResponse:
    """Explains how demand charges are calculated for each DNSP.

    Demand charges vary significantly between DNSPs in their measurement method,
    time windows, applicable days, and seasonal applicability. This endpoint
    provides a human-readable explanation of each DNSP's methodology to help
    API consumers correctly interpret and use demand tariff data. Each entry describes
    one of the DNSP's tariffs in effect today, on its local date, named in `tariff_code`.
    """
    dnsps = db.query(Dnsp).order_by(Dnsp.name).all()
    dnsp_methods = []

    for dnsp in dnsps:
        in_effect = get_tariffs_for_dnsp(db, dnsp.code)
        demand_tariff = described_tariff(in_effect)

        if demand_tariff is None:
            dnsp_methods.append(
                DnspDemandMethodology(
                    dnsp_code=dnsp.code,
                    dnsp_name=dnsp.name,
                    has_demand_tariffs=False,
                )
            )
            continue

        demand = demand_tariff.demand

        dnsp_methods.append(
            DnspDemandMethodology(
                dnsp_code=dnsp.code,
                dnsp_name=dnsp.name,
                has_demand_tariffs=True,
                tariff_code=demand_tariff.code,
                measurement_method=demand.measurement_method,
                measurement_explanation=measurement_explanation(
                    demand.measurement_method, demand.unit, demand.peak_period
                ),
                window=(
                    f"{demand.start} to {demand.end} "
                    f"({window_basis(demand_tariff.time_basis, dnsp.timezone)})"
                ),
                days=(
                    "All days (including weekends)"
                    if demand.days == "all"
                    else "Weekdays only (Monday to Friday)"
                ),
                seasonal_applicability=season_explanation(
                    demand.months, demand.billed_months
                ),
                rate_unit=f"$/{demand.unit}/month",
                rate_units=sorted(
                    {f"$/{c.unit}/month" for t in in_effect for c in t.demand_charges}
                ),
                calculation_example=CALCULATION_EXAMPLES.get(dnsp.code),
                source_url=demand_tariff.source_url,
            )
        )

    return DemandMethodologyResponse(
        title="Demand Charge Methodology by DNSP",
        description=(
            "Demand charges are a component of certain network tariffs that charge "
            "customers based on their peak electricity demand (measured in kW or kVA, "
            "as each tariff states) during specified time windows. Unlike energy charges "
            "($/kWh) which are based on "
            "total consumption, demand charges incentivise reducing peak usage. "
            "The highest demand in the period each tariff measures, the billing month or the "
            "last 12 months, determines the charge. "
            "This means running multiple high-power appliances simultaneously during "
            "peak hours costs more than spreading usage throughout the day."
        ),
        dnsps=dnsp_methods,
    )
