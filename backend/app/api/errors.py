"""API errors with a stable ``code`` next to the English ``detail``.

The desktop window shows its own translated sentence for the code and keeps
``detail`` as technical information.
"""

from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

STATUS_CODES = {
    400: "invalid",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    409: "conflict",
    413: "too_large",
    422: "invalid",
    503: "unavailable",
}


class ApiError(HTTPException):
    def __init__(self, status_code: int, code: str, detail: str) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code


def reconstruction_code(message: str) -> str:
    """Code for a failed reconstruction, from the engine's own message."""
    lowered = message.lower()
    if "no shapes found" in lowered or "flat colour" in lowered:
        return "no_shapes"
    if "vectorforge cli" in lowered:
        return "geometry_core"
    if "too large" in lowered or "exceeds" in lowered or "pixels" in lowered:
        return "image_too_large"
    if "image" in lowered or "base64" in lowered:
        return "image_unreadable"
    return "reconstruction_failed"


def register_error_handler(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def with_code(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = getattr(exc, "code", None) or STATUS_CODES.get(exc.status_code, "error")
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "code": code},
            headers=exc.headers,
        )
