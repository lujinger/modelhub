"""启动时自动迁移：Alembic 是 schema 的唯一事实源（方案 B，见 D-002）。

非生产环境在应用启动时自动 upgrade 到最新迁移，保证本地 dev 与生产 schema
走同一套版本化脚本；生产由部署阶段单独执行 alembic upgrade head（避免多实例
并发跑迁移），不在 app 启动内执行。
"""
import asyncio

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text

from src.core.config import get_settings
from src.core.logging import logger
from src.db.base import engine

_ALEMBIC_INI = "alembic.ini"
# 旧版 create_all 可能预置的核心业务表（用于识别「有 schema 但无版本戳」的历史库）
_LEGACY_TABLES = ("users",)


def _make_config() -> Config:
    cfg = Config(_ALEMBIC_INI)
    # 单一权威 URL：从应用配置注入，env.py 也会再次覆盖，保证一致
    cfg.set_main_option("sqlalchemy.url", get_settings().DATABASE_URL)
    return cfg


async def _current_version() -> str | None:
    """读取 alembic_version.version_num；表不存在或为空均返回 None。

    注意：「版本表存在」不等于「已迁移」——表可能存在但没有有效记录，
    必须读到具体版本号才能判断真实迁移状态。
    """
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version_num FROM alembic_version"))
            row = result.fetchone()
            return row[0] if row else None
    except Exception:
        return None


async def _has_legacy_tables() -> bool:
    """是否存在旧版 create_all 预置的业务表（但尚无版本戳）。"""
    async with engine.connect() as conn:
        table_names = await conn.run_sync(lambda c: inspect(c).get_table_names())
    return any(t in table_names for t in _LEGACY_TABLES)


async def run_migrations_on_startup() -> None:
    """启动时迁移到 head。仅非生产调用；迁移失败让应用启动失败（fail-fast）。"""
    # 测试环境由 conftest 的 create_all 负责建表（保证与模型定义一致），
    # 这里跳过 alembic：否则 create_all 已建表但 alembic_version 残留旧版本戳，
    # 会触发 upgrade 撞「table already exists」（两套建表机制在同库冲突）。
    if get_settings().APP_ENV == "test":
        return

    cfg = _make_config()
    head = ScriptDirectory.from_config(cfg).get_current_head()
    current = await _current_version()

    # alembic command 是同步的，且 env.py 内部用 asyncio.run()；
    # 当前处于 FastAPI 事件循环内，必须放到工作线程执行，避免「循环内再开循环」报错。
    if current == head:
        logger.info("database already at head, skip migration")
    elif current is None and await _has_legacy_tables():
        # 旧版 create_all 建的库：有业务表但无版本戳，直接 upgrade 会撞「表已存在」
        logger.info("legacy schema without version stamp -> alembic stamp head")
        await asyncio.to_thread(command.stamp, cfg, "head")
    else:
        logger.info("running alembic upgrade head")
        await asyncio.to_thread(command.upgrade, cfg, "head")
    logger.info("migrations applied")