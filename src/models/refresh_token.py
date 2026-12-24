"""Refresh token ORM 模型 = 数据事实源，对齐 07 契约 §4。

设计要点（D-024/D-025）：
- token_hash 唯一：查 token 走唯一索引；DB 只存 sha256，不存明文。
- revoked_at 为 null = active；非 null = 已作废（轮换/登出/重放）。
- 并发轮换用条件 UPDATE（WHERE id=? AND revoked_at IS NULL）+ 检查 rowcount，
  跨 SQLite/PG 行为一致，不用 FOR UPDATE（07 契约评审点 3）。
"""
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.dialects import sqlite
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base

# 主键：PG 用 BIGINT，SQLite 必须渲染为 INTEGER 才触发 rowid 自增（同 users/audit 表）
_PK = BigInteger().with_variant(sqlite.INTEGER(), "sqlite")

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(_PK, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False, index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(255), nullable=True)
