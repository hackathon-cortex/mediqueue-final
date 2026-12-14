"""FastAPI application entrypoint."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
    async def health_check() -> dict[str, str]:
        """Return service health status."""
        return {
            "status": "ok",
            "service": "roshan-hms-backend",
            "environment": settings.APP_ENV,
        }

    return application


app = create_app()
