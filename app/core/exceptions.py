"""Custom errors and handlers.

Every error the API returns has the same JSON shape:
    {"detail": "human message", "code": "MACHINE_CODE"}
"""

import logging

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base error for our own code. Raise it from services and routes."""

    def __init__(
        self,
        detail: str,
        code: str = "APP_ERROR",
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> None:
        super().__init__(detail)
        self.detail = detail
        self.code = code
        self.status_code = status_code


class NotFoundError(AppError):
    def __init__(self, detail: str = "Resource not found") -> None:
        super().__init__(detail, "NOT_FOUND", status.HTTP_404_NOT_FOUND)


class ConflictError(AppError):
    """The request is valid but the resource is not in the right state."""

    def __init__(self, detail: str, code: str = "CONFLICT") -> None:
        super().__init__(detail, code, status.HTTP_409_CONFLICT)


class ExternalServiceError(AppError):
    """OpenAI, YouTube or SMTP failed."""

    def __init__(self, detail: str, code: str = "EXTERNAL_SERVICE_ERROR",
                 status_code: int = status.HTTP_502_BAD_GATEWAY) -> None:
        super().__init__(detail, code, status_code)


def _error(status_code: int, detail: str, code: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail, "code": code})


def register_exception_handlers(app: FastAPI) -> None:
    """Attach all error handlers to the FastAPI app."""

    @app.exception_handler(AppError)
    async def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return _error(exc.status_code, exc.detail, exc.code)

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        return _error(exc.status_code, str(exc.detail), code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        first = errors[0] if errors else {}
        location = ".".join(str(part) for part in first.get("loc", []))
        message = f"{location}: {first.get('msg', 'Invalid request')}"
        return _error(status.HTTP_422_UNPROCESSABLE_ENTITY, message, "VALIDATION_ERROR")

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error: %s", exc)
        return _error(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "Something went wrong. Please try again.",
            "INTERNAL_ERROR",
        )