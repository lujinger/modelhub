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


@pytest.fixture()
def client():
    """带应用生命周期的测试客户端（触发 startup/shutdown 事件）。"""
    with TestClient(app) as c:
        yield c