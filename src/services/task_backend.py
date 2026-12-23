"""任务后端抽象（D-016）：TaskBackend 协议 + InProcessTaskBackend 实现。

worker 是纯函数 run_task_worker(task_id)，不依赖请求上下文（自开 session、自取 model_service）；
InProcessTaskBackend（进程内线程池，v0.4.0）与未来 CeleryTaskBackend（v0.5.0）共用它，
task_service 只依赖协议，不依赖具体实现——业务层在 v0.5.0 换 Celery 时零改动。
"""
from __future__ import annotations

import asyncio
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Protocol

from src.core.logging import logger
from src.db.base import AsyncSessionLocal
from src.models.task import InferenceTask
from src.services.model_service import get_model_service  # noqa: F401  测试 monkeypatch 此引用

# ---------- worker 纯函数（两套 backend 共用） ----------
async def run_task_worker(task_id: str) -> None:
    """取任务 → 调 ModelService 推理 → 写任务表。运行在独立线程，自开 session。"""
    session = AsyncSessionLocal()
    try:
        task = await session.get(InferenceTask, task_id)
        if task is None:
            return
        task.status = "running"
        task.started_at = datetime.utcnow()
        await session.commit()

        try:
            from src.core.config import get_settings
            from src.core.storage import LocalStorage

            storage = LocalStorage(get_settings().STORAGE_ROOT)
            image_bytes = storage.load(task.input_path) if task.input_path else b""
            result = await get_model_service().infer(image_bytes, model_name=task.model_name)

            rel_path = storage.save(
                task.user_id, task.id, base64.b64decode(result["result"]), suffix=".png"
            )
            task.status = "succeeded"
            task.result_path = rel_path
            task.elapsed_ms = result["elapsed_ms"]
            task.finished_at = datetime.utcnow()
        except Exception as e:  # noqa: BLE001  worker 兜底：任何失败都落 failed，不崩线程
            logger.exception(f"task {task_id} failed")
            task.status = "failed"
            task.error_msg = str(e)[:500]
            task.finished_at = datetime.utcnow()
        await session.commit()
    finally:
        await session.close()

def _run_in_thread(task_id: str) -> None:
    """线程入口：为 worker 开独立事件循环（线程内本无事件循环，必须自建）。"""
    asyncio.run(run_task_worker(task_id))

# ---------- 后端协议与进程内实现 ----------
class TaskBackend(Protocol):
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def submit(self, task_id: str) -> None: ...

class InProcessTaskBackend:
    """进程内线程池实现：提交任务到 ThreadPoolExecutor，worker 在独立线程跑独立事件循环。"""

    def __init__(self, max_workers: int):
        self._max_workers = max_workers
        self._executor: ThreadPoolExecutor | None = None

    def start(self) -> None:
        if self._executor is None:
            self._executor = ThreadPoolExecutor(
                max_workers=self._max_workers, thread_name_prefix="task-worker"
            )

    def stop(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=True)
            self._executor = None

    def submit(self, task_id: str) -> None:
        if self._executor is None:
            raise RuntimeError("task backend not started")
        self._executor.submit(_run_in_thread, task_id)

# ---------- 单例 ----------
_backend: InProcessTaskBackend | None = None

def get_task_backend() -> InProcessTaskBackend:
    global _backend
    if _backend is None:
        from src.core.config import get_settings

        _backend = InProcessTaskBackend(get_settings().TASK_WORKER_THREADS)
    return _backend
