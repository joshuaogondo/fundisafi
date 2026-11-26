from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.auth import router as auth_router
from app.api.fundis import router as fundis_router
from app.api.jobs import router as jobs_router
from app.api.payments import router as payments_router
from app.api.reviews import router as reviews_router
from app.api.skills import router as skills_router
from app.api.ussd import router as ussd_router
from app.config import get_settings
from app.database import close_db, engine


settings = get_settings()
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    """Handle application startup and shutdown resources."""

    yield
    await close_db()


app = FastAPI(
    title=settings.app_name,
    debug=settings.debug,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

for router in (
    auth_router,
    skills_router,
    fundis_router,
    jobs_router,
    payments_router,
    reviews_router,
    ussd_router,
):
    app.include_router(router)

app.mount(
    "/static",
    StaticFiles(directory=FRONTEND_DIR),
    name="static",
)


@app.get("/", response_class=FileResponse, include_in_schema=False)
async def root() -> FileResponse:
    """Serve the browser application."""

    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/health", tags=["health"])
async def health() -> dict[str, str]:
    """Return service status after checking database connectivity."""

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connection is unavailable.",
        ) from None

    return {"status": "healthy", "database": "connected"}
