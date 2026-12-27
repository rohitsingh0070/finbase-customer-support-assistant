"""FastAPI entry point for the FinBase Customer Support Assistant (Stage 1)."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from .config import get_settings
from .routes.admin_dashboard import router as admin_dashboard_router
from .routes.admin_documents import router as admin_documents_router
from .routes.auth import router as auth_router
from .routes.chat import router as chat_router
from .services.query_embedding import (
    load_query_embedding_config,
    load_query_embedding_model,
)
from .services.retrieval import RetrievalConfig, _get_existing_collection

logger = logging.getLogger(__name__)
settings = get_settings()


class RootResponse(BaseModel):
    """Response payload for the root welcome endpoint."""

    message: str
    application: str
    version: str
    environment: str


class HealthResponse(BaseModel):
    """Response payload for the service health endpoint."""

    status: str
    application: str
    environment: str


@asynccontextmanager
async def lifespan(application: FastAPI):
    """Pre-warm the query embedding model and ChromaDB client at startup."""
    if settings.environment != "test":
        try:
            emb_cfg = load_query_embedding_config()
            load_query_embedding_model(
                model_name=emb_cfg.model_name, device=emb_cfg.device
            )
            _get_existing_collection(RetrievalConfig())
            logger.info("Pre-warmed embedding model and ChromaDB collection.")
        except Exception as exc:
            logger.warning("Startup warm-up skipped: %s", exc)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Stage 1 foundation API for the FinBase AI-Powered Customer "
            "Support Assistant."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-CSRF-Token"],
    )

    @application.exception_handler(HTTPException)
    async def http_exception_handler(
        request: Request, exc: HTTPException
    ) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "status": "error",
                "error_type": "http_error",
                "message": str(exc.detail),
            },
        )

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {}
        message = first_err.get("msg", "Invalid request payload.")
        return JSONResponse(
            status_code=422,
            content={
                "status": "error",
                "error_type": "validation_error",
                "message": message,
            },
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "error_type": "internal_error",
                "message": "An unexpected internal server error occurred.",
            },
        )

    application.include_router(auth_router)
    application.include_router(chat_router)
    application.include_router(admin_documents_router)
    application.include_router(admin_dashboard_router)

    @application.get("/", response_model=RootResponse, tags=["General"])
    async def read_root() -> RootResponse:
        """Return basic information about the FinBase backend service."""
        return RootResponse(
            message="Welcome to the FinBase Customer Support Assistant API.",
            application=settings.app_name,
            version=settings.app_version,
            environment=settings.environment,
        )

    @application.get("/health", response_model=HealthResponse, tags=["Health"])
    async def health_check() -> HealthResponse:
        """Report whether the backend service is running and reachable."""
        return HealthResponse(
            status="healthy",
            application=settings.app_name,
            environment=settings.environment,
        )

    return application


app = create_app()
