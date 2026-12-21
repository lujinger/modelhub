"""用户 ORM 模型 = 数据事实源，对齐 02 数据模型契约。"""
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, String, func, text
from sqlalchemy.dialects import sqlite
from sqlalchemy.orm import Mapped, mapped_column

# 主键 id：PG 用 BIGINT，SQLite 必须渲染为 INTEGER 才触发 rowid 自增
# （SQLite 仅认 INTEGER PRIMARY KEY 为自增别名，BIGINT 会导致 NOT NULL 失败）
_PK = BigInteger().with_variant(sqlite.INTEGER(), "sqlite")

from src.db.base import Base

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(_PK, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    # 事实型状态：管理员手动操作的结果，非可派生状态，允许存储（见 02 设计说明）
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    is_superuser: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    # PG / SQLite 不支持列级 ON UPDATE，由 SQLAlchemy onupdate 在应用层刷新（见 02 修正）
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), onupdate=func.now()
    )