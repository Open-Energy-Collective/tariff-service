"""The /api/v2 endpoints. docs/spec/openapi.yaml describes them."""

import math
import re
from datetime import MAXYEAR, UTC, date, datetime, timedelta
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
    AppliedTariff,
    DemandCostEstimate,
    DemandWindow,
    Dnsp,
    Health,
    Tariff,
    TariffSummary,
)
from app.v2.store import Distributor, Store

DOCUMENT = Path(__file__).parent / "generated" / "openapi.json"
DOCS_SCRIPT = (Path(__file__).parent / "docs.js").read_text(encoding="utf-8")
# A browser asks again each time, so it never shows an old contract.
NO_CACHE = {"Cache-Control": "no-cache"}
MAX_RANGE = timedelta(days=31)
DATE_LENGTH = len("2027-01-13T")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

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


def _no_version(code: str, day: object) -> HTTPException:
    return HTTPException(404, f"Tariff '{code}' has no version in effect on {day}")


def _on(store: Store, dnsp: str, code: str, day: date) -> Tariff:
    """The version in effect on `day`."""
    tariff = store.version(dnsp, code, day)
    if tariff is None:
        raise _no_version(code, day) if store.history(dnsp, code) else _not_found(dnsp, code)
    return tariff


def _day(name: str, value: str) -> date:
    """The ISO 8601 date sent."""
    try:
        if DATE.fullmatch(value):
            return date.fromisoformat(value)
    except ValueError:
        pass
    raise HTTPException(400, f"{name}: '{value}' is not a date, YYYY-MM-DD")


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


def _local(name: str, value: str, zone: ZoneInfo) -> datetime:
    """The datetime sent, on the zone's clock. With no UTC offset it is already read on it.

    By way of UTC, so a time the clock skips is the one it shows.
    """
    moment = _moment(name, value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=zone)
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


@api.get("/calculate/applied-tariff")
def get_applied_tariff(
    dnsp: str, code: str, sent: Annotated[str, Query(alias="datetime")], store: StoreDep
) -> AppliedTariff:
    distributor = _distributor(store, dnsp, code)
    zone = ZoneInfo(distributor.timezone)
    try:
        moment = _local("datetime", sent, zone)
        version = _on(store, dnsp, code, moment.date())
        basis = Clock(zone, version.time_basis, distributor.state.value)
        return AppliedTariff(
            dnsp=dnsp,
            code=code,
            datetime=moment,
            rates=pricing.rates_at(version, basis, moment),
            demand_charges=pricing.demand_charges_at(version, basis, moment),
            exports=pricing.exports_at(version, basis, moment),
        )
    except OverflowError:
        raise _out_of_range("datetime", sent) from None


@api.get("/calculate/demand-cost")
def get_demand_cost(
    dnsp: str,
    code: str,
    peak_demand: Annotated[float, Query(ge=0, allow_inf_nan=False)],
    store: StoreDep,
    sent: Annotated[str | None, Query(alias="date")] = None,
) -> DemandCostEstimate:
    peak_demand += 0.0  # -0.0 becomes 0.0
    distributor = _distributor(store, dnsp, code)
    day = distributor.local_date(clock.utcnow()) if sent is None else _day("date", sent)
    version = _on(store, dnsp, code, day)
    if not version.demand_charges:
        raise HTTPException(400, f"Tariff '{code}' has no demand charge")
    # Held highest rate first.
    billed = [c for c in version.demand_charges if pricing.billed_in(c, day.month)]
    charge = billed[0] if billed else None
    rate = hours = charged = 0.0
    if charge:
        rate, hours = pricing.monthly_rate(charge), pricing.window_hours(charge)
        charged = pricing.charged_demand(charge, peak_demand)
    monthly = charged * rate
    if not math.isfinite(monthly):
        raise HTTPException(400, "peak_demand: is too large to price")
    return DemandCostEstimate(
        dnsp=dnsp,
        code=code,
        date=day,
        peak_demand=peak_demand,
        charged_demand=charged,
        monthly_cost=round(monthly, 2),
        window_hours_per_month=hours,
        cost_per_kwh=round(rate / hours, 5) if charged else 0.0,
        demand_charge=charge,
    )


@api.get("/calculate/demand-windows")
def get_demand_windows(
    dnsp: str, code: str, start: str, end: str, store: StoreDep
) -> list[DemandWindow]:
    distributor = _distributor(store, dnsp, code)
    history = store.history(dnsp, code)
    if not history:
        raise _not_found(dnsp, code)
    zone = ZoneInfo(distributor.timezone)
    first, last = _local("start", start, zone), _local("end", end, zone)
    try:
        # Datetimes of one zone subtract as wall clocks, so compare them as instants.
        length = timedelta(seconds=last.timestamp() - first.timestamp())
        if length <= timedelta(0):
            raise HTTPException(400, "end: must be after start")
        if length > MAX_RANGE:
            raise HTTPException(400, "end: must be at most 31 days after start")
        return windows.in_range(distributor, history, first, last)
    except OverflowError:
        # The range is at most 31 days, so only one end is near the edge of the calendar.
        late = last.year == MAXYEAR
        raise _out_of_range(*(("end", end) if late else ("start", start))) from None
    except windows.NoVersionError as none:
        raise _no_version(code, none) from None


@router.get("/openapi.json")
def get_document() -> FileResponse:
    """The contract itself, not a document derived from the code."""
    return FileResponse(DOCUMENT, media_type="application/json", headers=NO_CACHE)


@router.get("/docs")
def get_docs() -> HTMLResponse:
    """The viewer, with model links and the contract's sections added by docs.js."""
    page = get_swagger_ui_html(openapi_url="/openapi.json", title="Tariff Data Service")
    html = page.body.decode().replace("</body>", f"<script>\n{DOCS_SCRIPT}</script>\n</body>")
    return HTMLResponse(html, headers=NO_CACHE)


router.include_router(api)
