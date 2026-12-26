"""统计大盘输出契约，对齐 08 契约 §4。"""
from pydantic import BaseModel

class DailyStat(BaseModel):
    date: str
    count: int

class StatsOut(BaseModel):
    total_users: int
    total_tasks: int
    succeeded_tasks: int
    failed_tasks: int
    pending_tasks: int
    success_rate: float
    avg_elapsed_ms: float | None
    tasks_by_model: dict[str, int]
    tasks_last_7_days: list[DailyStat]