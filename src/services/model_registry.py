"""模型注册表：配置驱动的模型资产元数据管理（v0.2.0，见 04 契约）。

职责边界（D-008）：本模块只管理「有哪些模型、当前激活谁、权重在不在」，
不 import torch、不加载权重。实际加载与推理由 v0.3.0 的 ModelService 负责。
激活状态为进程内内存态（D-007）：重启后回到 YAML 的 default_active。
"""
from __future__ import annotations

import os
import threading
from typing import Any

import yaml

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.logging import logger

class ModelRegistry:
    """模型注册表：加载 YAML 元数据，维护当前激活模型名（内存态、线程安全）。"""

    def __init__(self, registry_path: str | None = None):
        self._path = registry_path or get_settings().MODEL_REGISTRY_PATH
        self._lock = threading.RLock()
        self._models: dict[str, dict[str, Any]] = {}
        self._default_active: str | None = None
        self._active_name: str | None = None
        self._load()

    # ---------- 加载 ----------
    def _load(self) -> None:
        """从 YAML 加载模型元数据，并解析初始激活模型。"""
        with open(self._path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        self._default_active = data.get("default_active")
        raw_models = data.get("models", []) or []
        self._models = {m["name"]: m for m in raw_models}
        # 权重路径可移植化（D-030）：相对路径基于 MODEL_WEIGHTS_DIR 解析；绝对路径原样向后兼容
        for cfg in self._models.values():
            wp = cfg.get("weight_path")
            if wp:
                cfg["weight_path"] = self._resolve_weight_path(wp)
        self._active_name = self._resolve_initial_active()
        logger.info(
            f"model registry loaded: {len(self._models)} models, "
            f"default_active={self._default_active}, active={self._active_name}"
        )

    def reload(self) -> None:
        """重新加载 YAML 并重置激活到初始态（供测试隔离与运行时热更新）。"""
        with self._lock:
            self._load()

    # ---------- 只读查询 ----------
    def active_name(self) -> str | None:
        with self._lock:
            return self._active_name

    def list_models(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._to_info(name) for name in self._models]

    def get_model(self, name: str) -> dict[str, Any]:
        with self._lock:
            if name not in self._models:
                raise exc.ModelNotFound("model not found")
            return self._to_info(name)

    def get_raw(self, name: str) -> dict[str, Any] | None:
        """取模型原始配置（含 weight_path/kwargs 等内部字段）；不存在返回 None。"""
        with self._lock:
            return self._models.get(name)

    def is_available(self, name: str) -> bool:
        """判断指定模型权重文件是否存在；模型不存在返回 False。"""
        with self._lock:
            cfg = self._models.get(name)
            return bool(cfg) and self._is_available(cfg)

    # ---------- 激活 ----------
    def activate(self, name: str) -> str:
        """切换激活模型。失败抛异常前不改动 _active_name，天然回滚（04 契约 §5.3）。"""
        with self._lock:
            if name not in self._models:
                raise exc.ModelNotFound("model not found")
            if not self._is_available(self._models[name]):
                raise exc.ModelUnavailable("model weight not available")
            self._active_name = name
            logger.info(f"active model switched -> {name}")
            return name

    # ---------- 内部 ----------
    def _resolve_weight_path(self, weight_path: str) -> str:
        """解析权重路径：绝对路径原样（向后兼容）；相对路径拼 MODEL_WEIGHTS_DIR。
        防路径穿越：相对路径解析后若逃逸基目录则原样返回（必不存在 → 不可用，不加载任意文件）。"""
        if os.path.isabs(weight_path):
            return os.path.normpath(weight_path)
        base = get_settings().MODEL_WEIGHTS_DIR or "."
        base_real = os.path.realpath(base)
        resolved = os.path.normpath(os.path.join(base_real, weight_path))
        if resolved != base_real and not resolved.startswith(base_real + os.sep):
            logger.warning(f"weight path escapes base dir, ignored: {weight_path}")
            return weight_path
        return resolved

    def _is_available(self, cfg: dict[str, Any]) -> bool:
        weight_path = cfg.get("weight_path")
        return bool(weight_path) and os.path.exists(weight_path)

    def _resolve_initial_active(self) -> str | None:
        """初始激活：default_active 存在则用之；否则取第一个可用模型；都没有则 None（不崩）。"""
        if self._default_active and self._default_active in self._models:
            return self._default_active
        for name, cfg in self._models.items():
            if self._is_available(cfg):
                return name
        return None

    def _to_info(self, name: str) -> dict[str, Any]:
        cfg = self._models[name]
        return {
            "name": name,
            "display_name": cfg.get("display_name", name),
            "architecture": cfg.get("architecture", ""),
            "task": cfg.get("task", ""),
            "description": cfg.get("description", ""),
            "is_active": name == self._active_name,
            "available": self._is_available(cfg),
            "params_m": cfg.get("params_m"),
            "flops_g": cfg.get("flops_g"),
            "input_size": cfg.get("input_size", [0, 0]),
        }

# ---------- 单例（线程安全懒加载，双重检查锁定） ----------
_registry: ModelRegistry | None = None
_registry_init_lock = threading.Lock()

def get_registry() -> ModelRegistry:
    """进程级单例：首次调用时加载 YAML，之后复用。"""
    global _registry
    if _registry is None:
        with _registry_init_lock:
            if _registry is None:
                _registry = ModelRegistry()
    return _registry