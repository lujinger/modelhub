"""统计聚合服务（08 契约 §4 / D-032）：复用已有表，不新建表、不写前端。

数据来源：users / inference_tasks。近 7 天用逐天 count（>= and <），
完全跨 SQLite/PG，不依赖 date() 方言函数。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.task import InferenceTask
from src.models.user import User
from src.schemas.stats import DailyStat, StatsOut

async def get_stats(db: AsyncSession) -> StatsOut:
    total_users = (await db.execute(select(func.count()).select_from(User))).scalar_one()

    rows = (
        await db.execute(
            select(InferenceTask.status, func.count()).group_by(InferenceTask.status)
        )
    ).all()
    status_counts = {s: (c or 0) for s, c in rows}
    total_tasks = sum(status_counts.values())
    succeeded = status_counts.get("succeeded", 0)
    failed = status_counts.get("failed", 0)
    pending = total_tasks - succeeded - failed  # pending + running 等未终态

    success_rate = (succeeded / total_tasks) if total_tasks else 0.0

    avg_raw = (
        await db.execute(
            select(func.avg(InferenceTask.elapsed_ms)).where(
                InferenceTask.status == "succeeded",
                InferenceTask.elapsed_ms.isnot(None),
            )
        )
    ).scalar()
    avg_elapsed_ms = float(avg_raw) if avg_raw is not None else None

    model_rows = (
        await db.execute(
            select(InferenceTask.model_name, func.count()).group_by(
                InferenceTask.model_name
            )
        )
    ).all()
    tasks_by_model = {m: (c or 0) for m, c in model_rows}

    today = datetime.utcnow().date()
    daily: list[DailyStat] = []
    for i in range(6, -1, -1):
        day = today - timedelta(days=i)
        day_start = datetime.combine(day, datetime.min.time())
        day_end = day_start + timedelta(days=1)
        cnt = (
            await db.execute(
                select(func.count())
                .select_from(InferenceTask)
                .where(
                    InferenceTask.created_at >= day_start,
                    InferenceTask.created_at < day_end,
                )
            )
        ).scalar()
        daily.append(DailyStat(date=day.isoformat(), count=cnt or 0))

    return StatsOut(
        total_users=total_users,
        total_tasks=total_tasks,
        succeeded_tasks=succeeded,
        failed_tasks=failed,
        pending_tasks=pending,
        success_rate=round(success_rate, 4),
        avg_elapsed_ms=avg_elapsed_ms,
        tasks_by_model=tasks_by_model,
        tasks_last_7_days=daily,
    )