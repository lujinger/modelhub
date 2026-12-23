"""推理任务 ORM 模型 = 数据事实源，对齐 06 契约 §4.1。

任务状态机：pending → running → succeeded / failed（D-018）。
task_id 用 UUID 对外暴露（D-020/评审点7），不用自增 id 防枚举；
user_id 外键到 users.id，复合索引 (user_id, created_at) 支撑配额统计与列表查询。
"""
import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from src.db.base import Base

class InferenceTask(Base):
    __tablename__ = "inference_tasks"

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False, index=True
    )
    model_name: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    input_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    result_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=datetime.utcnow, server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        # 配额统计(当日 count)与「我的任务」列表都按 user + 时间倒序，复合索引覆盖
        Index("ix_inference_tasks_user_created", "user_id", "created_at"),
    )