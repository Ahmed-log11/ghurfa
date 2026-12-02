"""
errors.py

Owner: Ahmed
Purpose: One error format for every route: {"error": {"code": ..., "message": ...}} (docs/API.md section 4).
Routes raise ApiError; main.py registers the handlers.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from backend.schemas.api import ErrorCode, ErrorDetail, ErrorResponse


class ApiError(Exception):
    def __init__(self, status_code: int, code: ErrorCode, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message


def error_json(status_code: int, code: ErrorCode, message: str) -> JSONResponse:
    body = ErrorResponse(error=ErrorDetail(code=code, message=message))
    return JSONResponse(status_code=status_code, content=body.model_dump())


_DIMENSION_FIELDS = {"width_cm", "length_cm", "height_cm"}


def _validation_message(exc: RequestValidationError) -> tuple[ErrorCode, str]:
    first = exc.errors()[0]
    field = str(first["loc"][-1]) if first.get("loc") else ""
    if field == "body":  # model-level validator, no single field
        field = ""
    code: ErrorCode = "invalid_dimensions" if field in _DIMENSION_FIELDS else "invalid_request"
    msg = first["msg"].removeprefix("Value error, ")
    message = f"{field}: {msg}" if field else msg
    return code, message


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return error_json(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        code, message = _validation_message(exc)
        return error_json(422, code, message)
