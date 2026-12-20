from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from src.core.config import get_settings
from src.core.logging import logger, setup_logging
from src.db.base import engine

settings = get_settings()
setup_logging(level="DEBUG" if settings.DEBUG else "INFO", json_logs=settings.is_production)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：启动/关闭时打点，后续可在此预热模型、建立连接池。"""
    logger.info(f"Starting {settings.APP_NAME} | env={settings.APP_ENV} debug={settings.DEBUG}")
    yield
    logger.info("Shutting down application")


app = FastAPI(
    title=settings.APP_NAME,
    debug=settings.DEBUG,
    lifespan=lifespan,
    docs_url="/docs" if not settings.is_production else None,
    redoc_url=None,
)

# CORS：开发期放开，生产应收敛到具体域名
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.DEBUG else [],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health", tags=["system"])
async def health():
    """健康检查：免认证 + 探库（SELECT 1），见 03 契约 §1。"""
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        logger.exception("health check: db probe failed")
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "db": "down", "version": settings.APP_VERSION},
        )
    return {"status": "ok", "db": "ok", "version": settings.APP_VERSION}


@app.get("/", tags=["system"])
async def root():
    return {"message": f"Welcome to {settings.APP_NAME}", "docs": "/docs"}
