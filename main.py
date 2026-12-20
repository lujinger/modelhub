from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.core.config import get_settings
from src.core.logging import logger, setup_logging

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


@app.get("/health", tags=["system"])
async def health():
    """健康检查：部署与负载均衡探活用。"""
    return {"status": "ok", "app": settings.APP_NAME, "env": settings.APP_ENV}


@app.get("/", tags=["system"])
async def root():
    return {"message": f"Welcome to {settings.APP_NAME}", "docs": "/docs"}
