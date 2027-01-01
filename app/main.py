"""OEC Tariff Data Service: one application serving each version of the API."""

from collections.abc import Callable

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.config import VERSION
from app.middleware import limiter
from app.v1 import wiring as v1
from app.v2 import errors as v2_errors
from app.v2 import routes as v2

# Each version serves its own document and documentation page.
app = FastAPI(title="Tariff Data Service", version=VERSION, openapi_url=None)


def _by_version(frozen: Callable, current: Callable) -> Callable[[Request, Exception], Response]:
    """Answer an error under /api/v1 as v1 did, and any other as v2 does."""

    def handle(request: Request, exc: Exception) -> Response:
        return (frozen if v1.serves(request.url.path) else current)(request, exc)

    return handle


app.state.limiter = limiter
for error, frozen, current in (
    (RateLimitExceeded, v1.too_many_requests, v2_errors.too_many_requests),
    (RequestValidationError, v1.bad_parameter, v2_errors.bad_parameter),
    (Exception, v1.server_error, v2_errors.server_error),
):
    app.add_exception_handler(error, _by_version(frozen, current))
app.add_middleware(SlowAPIMiddleware)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)

app.include_router(v2.router)
v1.install(app)
