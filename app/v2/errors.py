"""Every v2 error is the contract's Error: one text `detail`."""

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded

from app.v2.generated.models import Error


def _error(status: int, detail: str) -> JSONResponse:
    return JSONResponse(Error(detail=detail).model_dump(), status_code=status)


def bad_parameter(request: Request, exc: RequestValidationError) -> JSONResponse:
    """400, naming each parameter that is missing or cannot be read."""
    return _error(400, ". ".join(f"{e['loc'][-1]}: {e['msg']}" for e in exc.errors()))


def too_many_requests(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    """429, with the limiter's headers, Retry-After among them."""
    response = _error(429, f"Rate limit exceeded: {exc.detail}")
    return request.app.state.limiter._inject_headers(response, request.state.view_rate_limit)


def server_error(request: Request, exc: Exception) -> JSONResponse:
    """500, saying nothing of the cause. The server logs it."""
    return _error(500, "Internal server error")
