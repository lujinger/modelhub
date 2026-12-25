from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.logging import logger, setup_logging
from src.core.metrics import MetricsMiddleware
from src.db.base import engine
from src.db.migrate import run_migrations_on_startup
from src.routers import auth_router, inference_router, models_router, stats_router, tasks_router
from src.services.task_backend import get_task_backend
from src.services.task_service import fail_hanging_tasks
import src.models  # noqa: F401  触发模型注册到 Base.metadata，不依赖迁移是否执行

settings = get_settings()
setup_logging(level="DEBUG" if settings.DEBUG else "INFO", json_logs=settings.is_production)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期：非生产自动迁移 → 启动任务后端 → 扫描悬挂任务 → 关闭时停止后端。"""
    logger.info(f"Starting {settings.APP_NAME} | env={settings.APP_ENV} debug={settings.DEBUG}")
    if not settings.is_production:
        await run_migrations_on_startup()
    # 异步任务后端：启动线程池；把重启前残留的 pending/running 任务标 failed（不静默悬挂，D-018）
    backend = get_task_backend()
    backend.start()
    await fail_hanging_tasks()
    yield
    backend.stop()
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
# 指标中间件放最外层：所有 HTTP 请求（含 4xx/5xx）都被采集，path 归一化为路由模板防标签爆炸
app.add_middleware(MetricsMiddleware)


@app.exception_handler(exc.AppError)
async def _app_error_handler(request: Request, e: exc.AppError):
    """领域异常统一转为 {"detail": ...}，对齐 03 契约错误格式（不泄露堆栈）。
    headers（如 429 的 Retry-After）透传。"""
    return JSONResponse(
        status_code=e.status_code, content={"detail": e.detail}, headers=e.headers
    )


app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(models_router, prefix="/api/v1/models", tags=["models"])
app.include_router(inference_router, prefix="/api/v1/inference", tags=["inference"])
app.include_router(tasks_router, prefix="/api/v1/tasks", tags=["tasks"])
app.include_router(stats_router, prefix="/api/v1/stats", tags=["stats"])


@app.get("/metrics", tags=["system"])
async def metrics():
    """Prometheus 指标抓取端点：免认证（D-034），生产靠网络策略不放公网。"""
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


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
