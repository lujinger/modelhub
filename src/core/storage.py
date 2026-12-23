"""结果文件存储抽象（D-019）：StorageBackend 协议 + LocalStorage 实现。

输入图与结果图落盘到 STORAGE_ROOT，按 {user_id}/{task_id}{suffix} 隔离；
task_id 保存前校验为合法 UUID，load 时二次校验解析路径仍在 root 下，双重防路径穿越。
v0.5.0 可新增 S3Storage 实现，业务层（task_service）零改动。
"""
from __future__ import annotations

from pathlib import Path
from typing import Protocol
import re

# UUID 带连字符 36 位；用于校验 task_id，防止路径穿越（06 D-019 / T50）
_TASK_ID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

class StorageBackend(Protocol):
    def save(self, user_id: int, task_id: str, data: bytes, suffix: str = ".png") -> str: ...
    def load(self, rel_path: str) -> bytes: ...

class LocalStorage:
    """本地文件系统存储：root/{user_id}/{task_id}{suffix}。"""

    def __init__(self, root: str):
        self._root = Path(root)

    @staticmethod
    def _validate_task_id(task_id: str) -> None:
        if not _TASK_ID_RE.match(task_id):
            raise ValueError("invalid task id")

    def _user_dir(self, user_id: int) -> Path:
        if not str(user_id).isdigit():  # user_id 来自 DB 为正整数，二次防御
            raise ValueError("invalid user id")
        return self._root / str(user_id)

    def save(self, user_id: int, task_id: str, data: bytes, suffix: str = ".png") -> str:
        self._validate_task_id(task_id)
        d = self._user_dir(user_id)
        d.mkdir(parents=True, exist_ok=True)
        p = d / f"{task_id}{suffix}"
        p.write_bytes(data)
        return f"{user_id}/{task_id}{suffix}"  # 返回相对路径，存任务表

    def load(self, rel_path: str) -> bytes:
        root_resolved = self._root.resolve()
        p = (self._root / rel_path).resolve()
        # 防路径穿越：解析后的绝对路径必须仍在 root 之下
        if not p.is_relative_to(root_resolved):
            raise ValueError("path traversal")
        return p.read_bytes()
