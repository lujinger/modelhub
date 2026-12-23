"""审计日志 ORM 模型 = 数据事实源，对齐 06 契约 §4.2。

记录敏感/异常动作摘要（D-023）：与业务流水（inference_tasks）和运行时日志（loguru）解耦。
detail 用 JSON 存结构化附加信息；SQLite 存为 TEXT，PG 用 JSONB（跨库一套模型）。
"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, JSON, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base

# 主键：PG 用 BIGINT，SQLite 必须渲染为 INTEGER 才触发 rowid 自增（同 users 表约定）
from sqlalchemy.dialects import sqlite

_PK = BigInteger().with_variant(sqlite.INTEGER(), "sqlite")

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(_PK, primary_key=True, autoincrement=True)
    user_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    target: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detail: Mapped[dict | None] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )