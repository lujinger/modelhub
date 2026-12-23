"""FastAPI 依赖注入：get_current_user 从 Authorization 头提取 bearer token。"""
from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.db.base import get_db
from src.models.user import User
from src.services import auth_service
from src.services.model_registry import get_registry as _get_registry

# auto_error=False：未带 token 时不自动抛 FastAPI 的 401，
# 由我们统一抛 NotAuthenticated，保证 detail 文案与 03 契约完全一致。
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login", auto_error=False)

async def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    if not token:
        from src.core import exceptions as exc

        raise exc.NotAuthenticated("not authenticated")
    return await auth_service.get_current_user(db, token)


def get_registry():
    """注入模型注册表单例（进程级，激活状态为内存态，见 D-007）。"""
    return _get_registry()


def get_model_service():
    """注入 ModelService 单例（懒加载模型、热切换、线程安全，见 D-013）。
    测试可通过 app.dependency_overrides[get_model_service] 替换为 mock。"""
    from src.services.model_service import get_model_service as _gs

    return _gs()


def get_task_service():
    """注入 TaskService 单例（提交/查询任务，见 06 契约）。"""
    from src.services.task_service import get_task_service as _gs

    return _gs()


def get_storage():
    """注入存储后端（LocalStorage，路径隔离，见 D-019）。每次读取 settings 以支持测试 monkeypatch。"""
    from src.core.storage import LocalStorage

    return LocalStorage(get_settings().STORAGE_ROOT)


def get_task_backend():
    """注入任务后端单例（InProcessTaskBackend，见 D-016），由 main lifespan 启停。"""
    from src.services.task_backend import get_task_backend as _gb

    return _gb()


def get_limiter():
    """注入限流器单例（Redis 优先，失败降级内存，D-021）。"""
    from src.core.rate_limit import get_limiter as _gl

    return _gl()


async def rate_limit_by_ip(request: Request):
    """匿名接口（login/register）按 IP 限流，防暴力破解与批量注册（06 评审点 5）。"""
    from src.core import exceptions as exc

    settings = get_settings()
    if not settings.RATE_LIMIT_ENABLED:
        return
    ip = request.client.host if request.client else "unknown"
    if not get_limiter().allow(f"ip:{ip}", settings.RATE_LIMIT_PER_MINUTE, window=60):
        raise exc.RateLimited("rate limit exceeded", retry_after=60)


async def rate_limit_by_user(user: User = Depends(get_current_user)):
    """已认证接口按 user_id 限流（06 评审点 5）。"""
    from src.core import exceptions as exc

    settings = get_settings()
    if not settings.RATE_LIMIT_ENABLED:
        return
    if not get_limiter().allow(f"user:{user.id}", settings.RATE_LIMIT_PER_MINUTE, window=60):
        raise exc.RateLimited("rate limit exceeded", retry_after=60)


async def check_quota(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """配额检查：当日任务数达上限则拒（D-022，基于任务表 count）。仅异步提交调用。"""
    from datetime import datetime

    from sqlalchemy import func, select

    from src.core import exceptions as exc
    from src.models.task import InferenceTask

    settings = get_settings()
    today_start = datetime.combine(datetime.utcnow().date(), datetime.min.time())
    stmt = select(func.count()).select_from(InferenceTask).where(
        InferenceTask.user_id == user.id, InferenceTask.created_at >= today_start
    )
    count = (await db.execute(stmt)).scalar_one()
    if count >= settings.DEFAULT_DAILY_QUOTA:
        raise exc.QuotaExceeded("quota exceeded")