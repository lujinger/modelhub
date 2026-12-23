"""任务相关输入输出契约，对齐 06 契约 §5。"""
from datetime import datetime

from pydantic import BaseModel

class TaskOut(BaseModel):
    task_id: str
    model: str
    status: str
    result_path: str | None
    error: str | None
    elapsed_ms: int | None
    created_at: datetime
    finished_at: datetime | None

class TaskListOut(BaseModel):
    tasks: list[TaskOut]
    total: int

class AsyncInferenceOut(BaseModel):
    task_id: str
    status: str
