"""pytest 全局配置：测试数据库隔离 + 夹具。

关键：DATABASE_URL / APP_ENV 必须在导入应用模块前设置，
因为 get_settings() 是 lru_cache，首次调用即固化；环境变量优先级高于 .env。
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite:///./test.db")
os.environ.setdefault("APP_ENV", "test")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

import src.models  # noqa: F401  确保模型注册到 metadata
from src.db.base import AsyncSessionLocal, Base, engine
from main import app


@pytest.fixture(scope="session", autouse=True)
def _ensure_schema():
    """会话级：清理并重建 test.db 的 schema（drop_all + create_all）。"""
    import asyncio

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    yield


@pytest.fixture()
async def db_session():
    """提供一个独立 AsyncSession，测试结束自动关闭。"""
    session = AsyncSessionLocal()
    try:
        yield session
    finally:
        await session.close()


@pytest.fixture(autouse=True)
async def _clean_tables():
    """每个测试前清空所有业务表，保证用例间数据隔离。"""
    async with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(delete(table))
    yield


@pytest.fixture(autouse=True)
def _reset_registry():
    """每个测试前重置注册表：重新加载 YAML，激活模型回到 default_active，
    避免 activate 类测试的内存态污染后续用例（D-007 内存态的测试隔离）。"""
    from src.services.model_registry import get_registry

    get_registry().reload()
    yield


@pytest.fixture(autouse=True)
def _reset_model_service():
    """每个测试前卸载 ModelService 已加载的模型，避免加载态污染后续用例（D-013）。"""
    from src.services.model_service import get_model_service

    get_model_service().reload()
    yield


@pytest.fixture(autouse=True)
def _disable_rate_limit(monkeypatch):
    """测试默认关闭限流，避免既有契约测试被限流计数污染；test_rate_limit 自行开启。"""
    from src.core.config import get_settings

    monkeypatch.setattr(get_settings(), "RATE_LIMIT_ENABLED", False)
    yield


@pytest.fixture()
def auth_headers(db_session):
    """签发一个有效用户的 Bearer token，供需认证的接口测试复用。"""
    import asyncio

    from src.core.security import create_access_token
    from src.schemas.user import UserCreate
    from src.services import auth_service

    async def _make():
        try:
            user = await auth_service.register(
                db_session,
                UserCreate(username="tester", email="tester@example.com", password="Passw0rd!"),
            )
        except Exception:
            user = await auth_service.get_user_by_username(db_session, "tester")
        return create_access_token(user.id)

    token = asyncio.get_event_loop().run_until_complete(_make())
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def client():
    """带应用生命周期的测试客户端（触发 startup/shutdown 事件）。"""
    with TestClient(app) as c:
        yield c