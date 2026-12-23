"""FastAPI 依赖注入：get_current_user 从 Authorization 头提取 bearer token。"""
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from src.db.base import get_db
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