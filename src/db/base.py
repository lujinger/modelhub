"""数据库引擎与会话：异步 SQLAlchemy 2.0，单一权威 DATABASE_URL（见 D-002）。

引擎在模块导入时创建（create_async_engine 不建立连接，首次使用才连接），
因此 import 本模块不会触发数据库访问，安全用于应用启动与测试。
"""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from src.core.config import get_settings

settings = get_settings()

# SQLite 需要禁用同线程检查（FastAPI 事件循环可能跨线程访问连接）；PG 不需要。
_connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,  # 开发期打印 SQL，便于学习与排查；生产自动关闭
    future=True,
    connect_args=_connect_args,
)

# 会话工厂：expire_on_commit=False 避免提交后访问已分离对象时报 DetachedInstanceError
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)

class Base(DeclarativeBase):
    """所有 ORM 模型的声明基类（数据事实源的根）。"""

    pass

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI 依赖注入：每个请求分配一个独立 session，请求结束自动关闭。

    用法：在路由参数中声明 db: AsyncSession = Depends(get_db)
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()