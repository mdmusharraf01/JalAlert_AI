
"""JalAlert AI backend entry point."""

import logging
from datetime import datetime, timezone
from typing import Literal

from fastapi.middleware.cors import CORSMiddleware
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.api.v1.router import api_router
from backend.api.v1.endpoints.health import router as health_router
from backend.core.config import get_settings
from backend.core.logging import setup_logging
from backend.schemas.common import ApiError

# Load application settings once during initialization.
settings = get_settings()

# Configure application logging.
setup_logging(debug=settings.debug)

logger = logging.getLogger(__name__)

# Preserve these constants for existing imports and tests.
API_TITLE = settings.api_title
API_DESCRIPTION = settings.api_description
API_VERSION = settings.api_version


class ApiInfo(BaseModel):
    """Basic information about the API."""

    name: str
    description: str
    version: str
    docs_url: str
    health_url: str


app = FastAPI(
    title=API_TITLE,
    description=API_DESCRIPTION,
    version=API_VERSION,
    debug=settings.debug,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["Accept", "Content-Type"],
)

@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(
    request: Request,
    exc: StarletteHTTPException,
) -> JSONResponse:
    """Return HTTP exceptions using the standard API error structure."""

    if exc.status_code == 404:
        code = "not_found"
    elif exc.status_code == 422:
        code = "validation_error"
    else:
        code = "http_error"

    if isinstance(exc.detail, str):
        error = exc.detail
        details = None
    else:
        error = "The request could not be completed."
        details = jsonable_encoder(exc.detail)

    payload = ApiError(
        error=error,
        code=code,
        details=details,
    )

    return JSONResponse(
        status_code=exc.status_code,
        content=payload.model_dump(),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_exception(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Return sanitized request validation errors."""

    validation_details = [
        {
            "location": list(error["loc"]),
            "message": error["msg"],
            "type": error["type"],
        }
        for error in exc.errors()
    ]

    payload = ApiError(
        error="Request validation failed.",
        code="validation_error",
        details=validation_details,
    )

    return JSONResponse(
        status_code=422,
        content=jsonable_encoder(payload.model_dump()),
    )


@app.exception_handler(Exception)
async def handle_unexpected_exception(
    request: Request,
    exc: Exception,
) -> JSONResponse:
    """Log unexpected errors and return a generic server response."""

    logger.error(
        "Unhandled exception while processing %s %s",
        request.method,
        request.url.path,
        exc_info=(type(exc), exc, exc.__traceback__),
    )

    payload = ApiError(
        error="An unexpected internal server error occurred.",
        code="internal_server_error",
        details=None,
    )

    return JSONResponse(
        status_code=500,
        content=payload.model_dump(),
    )


# Register versioned API routes and the root-level health route.
app.include_router(api_router, prefix="/api/v1")
app.include_router(health_router)


@app.get("/", response_model=ApiInfo, tags=["service"])
def read_root() -> ApiInfo:
    """Return basic API information."""

    return ApiInfo(
        name=API_TITLE,
        description=API_DESCRIPTION,
        version=API_VERSION,
        docs_url="/docs",
        health_url="/health",
    )
