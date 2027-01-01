"""/api/v1, frozen as 0.14.0 served it, and will be switched off on 30 January 2027 (#152).

This package, seed/v1 and tests/v1 hold everything v1 needs, so the switch-off is a deletion.
"""

from functools import lru_cache

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import RATE_LIMIT_PER_MINUTE, VERSION
from app.v1.routers import calculate, dnsps, docs, tariffs

PREFIX = "/api/v1"
TITLE = "Tariff Data Service v1 (deprecated, will be switched off on 30 January 2027)"
DEPRECATION_HEADERS = {
    "Deprecation": "@1798848000",  # 2027-01-02T00:00:00Z, RFC 9745
    "Sunset": "Sat, 30 Jan 2027 00:00:00 GMT",  # RFC 8594
    "Link": '</docs>; rel="successor-version"',
}
DESCRIPTION = (
    "**Deprecated.** `/api/v2` replaces this version, which will be switched off on "
    "30 January 2027. Tariffs added from 0.15.0 are on `/api/v2` only.\n\n"
    "Public REST API serving curated Australian DNSP network tariff data: "
    "time-of-use rates, demand charges, and export tariffs sourced from "
    "official AER-approved Network Price Lists. Free and unauthenticated. "
    "Part of the Open Energy Collective platform.\n\n"
    "### Dates, clocks and versions\n"
    "- A tariff has one or more versions, each with its own prices. A version applies "
    "from its `effective_from` date up to, but not including, its `effective_to` "
    "date, which is the next version's `effective_from`. The newest version's "
    "`effective_to` is null.\n"
    "- The **version in effect** on a date is the version whose `effective_from` is on "
    "or before that date and whose `effective_to` is null or after it. A tariff with "
    "no version in effect on a date is left out of the tariff list, and its detail, "
    "`current-rate`, `demand-surcharge` and `demand-windows` return 404 for that "
    "date.\n"
    "- Dates are the DNSP's local date (its `timezone`), so a version starts and ends "
    "at local midnight. **Today** is the current date on that clock.\n"
    "- The tariff list, tariff detail, demand-surcharge and demand-methodology serve "
    "each tariff's version in effect today. `current-rate` uses the version in effect "
    "on the local date of the requested `datetime`, and `demand-windows` the version "
    "in effect on each local date in its range.\n"
    "- Windows, months and public holidays are judged on the tariff's `time_basis` "
    "clock: `local` includes daylight saving, `standard` is standard time all year.\n"
    "- `current-rate` reads a datetime without a UTC offset on the DNSP's local "
    "clock; `demand-windows` requires an offset.\n"
    "- Two time bases are not held as their source words them. AusNet NASN12 states "
    "its demand window in \"ADST\" and is served as local time. Essential Energy Far "
    "West meters on Eastern Standard Time, and Type 5 meters on summer time, are not "
    "served: such a consumer gets local-time windows.\n\n"
    "### Rate limiting\n"
    f"Requests are limited to **{RATE_LIMIT_PER_MINUTE} per minute, per IP "
    "address**, counted for each path. Exceeding the limit returns "
    "`429 Too Many Requests` with a `Retry-After` header indicating how "
    "many seconds to wait before retrying."
)

router = APIRouter()
router.include_router(dnsps.router)
router.include_router(tariffs.router)
router.include_router(calculate.router)
router.include_router(docs.router)


@router.get(f"{PREFIX}/health", tags=["Health"])
def health() -> dict[str, str]:
    """Service health check."""
    return {"status": "ok", "service": "oec-tariff-service", "version": VERSION}


def serves(path: str) -> bool:
    """Whether the path is v1's, served or not."""
    return path == PREFIX or path.startswith(f"{PREFIX}/")


def too_many_requests(request: Request, exc: RateLimitExceeded) -> Response:
    """429 with an `error`, as slowapi answers by default."""
    return _rate_limit_exceeded_handler(request, exc)


def bad_parameter(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 with a list, as FastAPI answers by default."""
    return JSONResponse({"detail": jsonable_encoder(exc.errors())}, status_code=422)


def server_error(request: Request, exc: Exception) -> PlainTextResponse:
    """500 as Starlette answers by default. DeprecationHeaders does not see this response."""
    return PlainTextResponse(
        "Internal Server Error", status_code=500, headers=DEPRECATION_HEADERS
    )


class DeprecationHeaders:
    """Adds the three headers to every response under /api/v1, a refused one included."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not serves(scope["path"]):
            await self.app(scope, receive, send)
            return

        async def send_deprecated(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(DEPRECATION_HEADERS)
            await send(message)

        await self.app(scope, receive, send_deprecated)


@lru_cache
def document() -> dict:
    """The OpenAPI document of v1, every operation marked deprecated."""
    spec = get_openapi(
        title=TITLE, version=VERSION, description=DESCRIPTION, routes=router.routes,
        contact={
            "name": "Open Energy Collective", "url": "https://openenergy.org.au",
            "email": "info@openenergy.org.au",
        },
        license_info={"name": "MIT", "url": "https://opensource.org/licenses/MIT"},
    )  # fmt: skip
    for operations in spec["paths"].values():
        for operation in operations.values():
            operation["deprecated"] = True
    return spec


def install(app: FastAPI) -> None:
    """Serve v1 and its documentation. Call it after every other middleware is added."""
    app.include_router(router)
    app.add_middleware(DeprecationHeaders)

    @app.get("/v1/openapi.json", include_in_schema=False)
    def v1_document() -> JSONResponse:
        return JSONResponse(document())

    @app.get("/v1/docs", include_in_schema=False)
    def v1_docs() -> HTMLResponse:
        return get_swagger_ui_html(openapi_url="/v1/openapi.json", title=TITLE)
