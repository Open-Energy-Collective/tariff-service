"""The /api/v2 endpoints. docs/spec/openapi.yaml describes them."""

import math
from datetime import MAXYEAR, UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse

from app.config import V2_DB_PATH, VERSION
from app.v2 import clock, pricing, windows
from app.v2.clock import Clock
from app.v2.generated.models import (
    CurrentRate,
    DemandSurcharge,
    DemandWindows,
    Dnsp,
    Health,
    Tariff,
    TariffSummary,
)
from app.v2.store import Distributor, Store

DOCUMENT = Path(__file__).parent / "generated" / "openapi.json"
MAX_RANGE = timedelta(days=31)
DATE_LENGTH = len("2027-01-13T")

router = APIRouter()
api = APIRouter(prefix="/api/v2")


def get_store() -> Store:
    return Store(V2_DB_PATH)


StoreDep = Annotated[Store, Depends(get_store)]


def _not_found(dnsp: str, code: str) -> HTTPException:
    return HTTPException(404, f"Tariff '{code}' not found for DNSP '{dnsp}'")


def _distributor(store: Store, dnsp: str, code: str) -> Distributor:
    found = store.dnsp(dnsp)
    if found is None:
        raise _not_found(dnsp, code)
    return found


def _today(store: Store, dnsp: str, code: str) -> Tariff:
    """The version in effect today, on the distributor's date."""
    distributor = _distributor(store, dnsp, code)
    tariff = store.version(dnsp, code, distributor.local_date(clock.utcnow()))
    if tariff is None:
        raise _not_found(dnsp, code)
    return tariff


def _with_plus(value: str) -> str:
    """A `+` sent unencoded arrives as a space. Put it back, in anything that starts with a year."""
    if not value[:4].isdigit():
        return value
    return value[:DATE_LENGTH] + value[DATE_LENGTH:].replace(" ", "+")


def _moment(name: str, value: str) -> datetime:
    """The ISO 8601 datetime sent."""
    value = _with_plus(value)
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(400, f"{name}: '{value}' is not an ISO 8601 datetime") from None


def _in_zone(name: str, value: str, moment: datetime, zone: ZoneInfo) -> datetime:
    """The same instant on the zone's clock. By way of UTC, so a time it skips is the one shown."""
    try:
        return moment.astimezone(UTC).astimezone(zone)
    except OverflowError:
        raise _out_of_range(name, value) from None


def _out_of_range(name: str, value: str) -> HTTPException:
    return HTTPException(400, f"{name}: '{_with_plus(value)}' is outside the supported dates")


@api.get("/health")
def get_health() -> Health:
    return Health(status="ok", service="oec-tariff-service", version=VERSION)


@api.get("/dnsps")
def list_dnsps(store: StoreDep) -> list[Dnsp]:
    return store.dnsps(clock.utcnow())


@api.get("/tariffs/{dnsp}")
def list_tariffs(dnsp: str, store: StoreDep) -> list[TariffSummary]:
    distributor = store.dnsp(dnsp)
    tariffs = distributor and store.tariffs(dnsp, distributor.local_date(clock.utcnow()))
    if not tariffs:
        raise HTTPException(404, f"No tariffs found for DNSP '{dnsp}'")
    summary = set(TariffSummary.model_fields)
    return [TariffSummary(**tariff.model_dump(include=summary)) for tariff in tariffs]


@api.get("/tariffs/{dnsp}/{code}")
def get_tariff(dnsp: str, code: str, store: StoreDep) -> Tariff:
    return _today(store, dnsp, code)


@api.get("/tariffs/{dnsp}/{code}/history")
def get_tariff_history(dnsp: str, code: str, store: StoreDep) -> list[Tariff]:
    history = store.history(dnsp, code)
    if not history:
        raise _not_found(dnsp, code)
    return history


@api.get("/calculate/current-rate")
def get_current_rate(
    dnsp: str, tariff: str, sent: Annotated[str, Query(alias="datetime")], store: StoreDep
) -> CurrentRate:
    distributor = _distributor(store, dnsp, tariff)
    zone = ZoneInfo(distributor.timezone)
    moment = _moment("datetime", sent)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone)
    try:
        moment = _in_zone("datetime", sent, moment, zone)
        version = store.version(dnsp, tariff, moment.date())
        if version is None:
            if not store.history(dnsp, tariff):
                raise _not_found(dnsp, tariff)
            raise HTTPException(
                404, f"Tariff '{tariff}' has no version in effect on {moment.date()}"
            )
        basis = Clock(zone, version.time_basis, distributor.state.value)
        return CurrentRate(
            dnsp=dnsp,
            tariff=tariff,
            datetime=moment,
            rates=pricing.rates_at(version, basis, moment),
            demand_charges=pricing.demand_charges_at(version, basis, moment),
            exports=pricing.exports_at(version, basis, moment),
        )
    except OverflowError:
        raise _out_of_range("datetime", sent) from None


@api.get("/calculate/demand-surcharge")
def get_demand_surcharge(
    dnsp: str,
    tariff: str,
    peak_demand: Annotated[float, Query(ge=0, allow_inf_nan=False)],
    store: StoreDep,
) -> DemandSurcharge:
    peak_demand += 0.0  # -0.0 becomes 0.0
    version = _today(store, dnsp, tariff)
    if not version.demand_charges:
        raise HTTPException(400, f"Tariff '{tariff}' has no demand charge")
    charge = pricing.charge_groups(version)[0]
    rate, hours = charge[0].rate, pricing.window_hours(charge)
    monthly = peak_demand * rate
    if not math.isfinite(monthly):
        raise HTTPException(400, "peak_demand: is too large to price")
    return DemandSurcharge(
        dnsp=dnsp,
        tariff=tariff,
        peak_demand=peak_demand,
        unit=charge[0].unit,
        rate=rate,
        monthly_charge=round(monthly, 2),
        window_hours_per_month=hours,
        surcharge_per_kwh=round(rate / hours, 5) if peak_demand else 0.0,
    )


@api.get("/calculate/demand-windows")
def get_demand_windows(
    dnsp: str, tariff: str, start: str, end: str, store: StoreDep
) -> DemandWindows:
    distributor = _distributor(store, dnsp, tariff)
    history = store.history(dnsp, tariff)
    if not history:
        raise _not_found(dnsp, tariff)
    first, last = _moment("start", start), _moment("end", end)
    for name, value, moment in (("start", start, first), ("end", end, last)):
        if moment.tzinfo is None:
            raise HTTPException(400, f"{name}: '{value}' has no UTC offset")
    zone = ZoneInfo(distributor.timezone)
    first, last = _in_zone("start", start, first, zone), _in_zone("end", end, last, zone)
    try:
        # Datetimes of one zone subtract as wall clocks, so compare them as instants.
        length = timedelta(seconds=last.timestamp() - first.timestamp())
        if length <= timedelta(0):
            raise HTTPException(400, "end: must be after start")
        if length > MAX_RANGE:
            raise HTTPException(400, "end: must be at most 31 days after start")
        timeline, charges = windows.in_range(distributor, history, first, last)
    except OverflowError:
        # The range is at most 31 days, so only one end is near the edge of the calendar.
        late = last.year == MAXYEAR
        raise _out_of_range(*(("end", end) if late else ("start", start))) from None
    except windows.NoVersionError as none:
        raise HTTPException(
            404, f"Tariff '{tariff}' has no version in effect on {none}"
        ) from None
    return DemandWindows(
        dnsp=dnsp, tariff=tariff, start=first, end=last, windows=timeline, charges=charges
    )


@router.get("/openapi.json")
def get_document() -> FileResponse:
    """The contract itself, not a document derived from the code."""
    return FileResponse(DOCUMENT, media_type="application/json")


@router.get("/docs")
def get_docs() -> HTMLResponse:
    return get_swagger_ui_html(openapi_url="/openapi.json", title="Tariff Data Service")


router.include_router(api)
