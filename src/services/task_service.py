"""任务业务服务：提交/查询/列任务/取结果，对齐 06 契约 §6。

依赖 TaskBackend 协议（D-016）与 StorageBackend（D-019）；
IDOR 防护在 get_task/get_result：越权或不存在统一抛 TaskNotFound → 404（D-020）。
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import exceptions as exc
from src.core.storage import LocalStorage
from src.db.base import AsyncSessionLocal
from src.models.task import InferenceTask
from src.services.model_registry import get_registry
from src.services.task_backend import TaskBackend, get_task_backend

def _to_out(t: InferenceTask) -> dict:
    return {
        "task_id": t.id,
        "model": t.model_name,
        "status": t.status,
        "result_path": t.result_path,
        "error": t.error_msg,
        "elapsed_ms": t.elapsed_ms,
        "created_at": t.created_at,
        "finished_at": t.finished_at,
    }

class TaskService:
    def __init__(self, backend: TaskBackend, storage: LocalStorage):
        self._backend = backend
        self._storage = storage
        self._registry = get_registry()

    async def submit(
        self, db: AsyncSession, user_id: int, image_bytes: bytes, model_name: str | None = None
    ) -> dict:
        # 提交前校验模型存在且可用（与同步推理一致：404 vs 503 分清；失败不创建 doomed 任务）
        target = model_name or self._registry.active_name()
        if not target:
            raise exc.InferenceUnavailable("no active model")
        if self._registry.get_raw(target) is None:
            raise exc.ModelNotFound("model not found")
        if not self._registry.is_available(target):
            raise exc.InferenceUnavailable("model weight not available")

        task = InferenceTask(user_id=user_id, model_name=target, status="pending")
        db.add(task)
        await db.flush()  # 拿到 task.id（UUID 的 Python default 在 flush 时生成）
        rel = self._storage.save(user_id, task.id, image_bytes, suffix=".png")
        task.input_path = rel
        await db.commit()

        self._backend.submit(task.id)  # 入队后立即返回，不等结果
        return {"task_id": task.id, "status": "pending", "model": target}

    async def get_task(self, db: AsyncSession, task_id: str, user_id: int) -> dict:
        task = await db.get(InferenceTask, task_id)
        # 不存在 或 不属于当前用户 → 统一 404，防枚举（D-020）
        if task is None or task.user_id != user_id:
            raise exc.TaskNotFound("task not found")
        return _to_out(task)

    async def list_tasks(self, db: AsyncSession, user_id: int, limit: int = 20) -> dict:
        stmt = (
            select(InferenceTask)
            .where(InferenceTask.user_id == user_id)
            .order_by(InferenceTask.created_at.desc())
            .limit(limit)
        )
        rows = (await db.execute(stmt)).scalars().all()
        return {"tasks": [_to_out(t) for t in rows], "total": len(rows)}

    async def get_result(self, db: AsyncSession, task_id: str, user_id: int) -> bytes:
        task = await db.get(InferenceTask, task_id)
        if task is None or task.user_id != user_id:
            raise exc.TaskNotFound("task not found")
        if task.status != "succeeded" or not task.result_path:
            raise exc.TaskNotFinished("task not finished")
        return self._storage.load(task.result_path)

async def fail_hanging_tasks() -> None:
    """启动时把残留的 pending/running 任务标 failed（进程重启导致未完成，不静默悬挂，D-018）。"""
    session = AsyncSessionLocal()
    try:
        stmt = select(InferenceTask).where(InferenceTask.status.in_(["pending", "running"]))
        rows = (await session.execute(stmt)).scalars().all()
        if not rows:
            return
        for t in rows:
            t.status = "failed"
            t.error_msg = "service restarted"
            t.finished_at = datetime.utcnow()
        await session.commit()
    finally:
        await session.close()

# ---------- 单例 ----------
_service: TaskService | None = None

def get_task_service() -> TaskService:
    global _service
    if _service is None:
        from src.core.config import get_settings

        _service = TaskService(
            backend=get_task_backend(),
            storage=LocalStorage(get_settings().STORAGE_ROOT),
        )
    return _service
