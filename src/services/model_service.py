"""ModelService：模型加载与推理的进程级单例（05 契约 D-013）。

职责：
  - 按注册表 active 模型懒加载权重（首次推理才加载，启动不拖慢）
  - 热切换：注册表 active 变化后，下次推理自动重新加载，旧模型卸载
  - 线程安全：加载与推理共用 RLock，并发推理串行化（v0.3.0 单实例可接受）
  - 失败降级：新模型加载失败时保留旧模型可用，抛 InferenceUnavailable 但服务不崩

不碰 HTTP、不碰文件校验（那是 router 的事）；torch 阻塞调用放线程（infer 里 to_thread）。
"""
from __future__ import annotations

import asyncio
import threading
import time

from src.core import exceptions as exc
from src.core.logging import logger
from src.core.metrics import observe_inference
from src.models.predictors import TorchPredictor
from src.models.predictors.preprocess import (
    encode_mask_png,
    preprocess_for_inference,
)
from src.services.model_registry import ModelRegistry

class ModelService:
    def __init__(self, registry: ModelRegistry):
        self._registry = registry
        self._lock = threading.RLock()
        self._predictor: TorchPredictor | None = None
        self._loaded_name: str | None = None

    # ---------- 状态查询（只读，/inference/status 用，不触发加载） ----------
    def status(self) -> dict:
        with self._lock:
            active = self._registry.active_name()
            return {
                "model": active,
                "loaded": active is not None and active == self._loaded_name,
                "available": active is not None and self._registry.is_available(active),
            }

    # ---------- 推理入口（async，阻塞部分放线程） ----------
    async def infer(self, image_bytes: bytes, model_name: str | None = None) -> dict:
        target = model_name or self._registry.active_name()
        if not target:
            raise exc.InferenceUnavailable("no active model")

        # 校验目标模型存在且权重可用（与 activate 一致，404 vs 503 分清）
        cfg = self._registry.get_raw(target)  # 取原始配置（含内部字段）
        if cfg is None:
            raise exc.ModelNotFound("model not found")
        if not self._registry.is_available(target):
            raise exc.InferenceUnavailable("model weight not available")

        # 同步部分（加载+推理）放工作线程，避免阻塞事件循环
        result = await asyncio.to_thread(self._infer_sync, image_bytes, target, cfg)
        return result

    # ---------- 同步实现（在工作线程执行，持有锁） ----------
    def _infer_sync(self, image_bytes: bytes, target: str, cfg: dict) -> dict:
        with self._lock:
            # 热切换：当前加载的不是目标模型 → 重新加载（失败保留旧模型）
            if self._loaded_name != target:
                logger.info(f"loading model: {target}")
                new_predictor = TorchPredictor(cfg)  # 失败抛 InferenceUnavailable，旧模型保留
                self._predictor = new_predictor
                self._loaded_name = target
                logger.info(f"model loaded: {target}")

            start = time.perf_counter()
            success = False
            try:
                input_array, original_size = preprocess_for_inference(image_bytes, cfg)
                mask = self._predictor.predict(input_array, original_size)
                success = True
                return {
                    "model": target,
                    "elapsed_ms": int((time.perf_counter() - start) * 1000),
                    "input_size": cfg.get("input_size", [256, 256]),
                    "result": encode_mask_png(mask),
                    "result_format": "png",
                }
            finally:
                # 推理埋点（成功/失败都记）：同步与异步共用此路径，指标自动全覆盖（08 §5）
                observe_inference(target, success, int((time.perf_counter() - start) * 1000))

    def reload(self) -> None:
        """测试用：强制卸载已加载模型，下一次推理重新加载。"""
        with self._lock:
            self._predictor = None
            self._loaded_name = None

# ---------- 单例 ----------
_service: ModelService | None = None
_service_lock = threading.Lock()

def get_model_service() -> ModelService:
    """进程级单例。"""
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                from src.services.model_registry import get_registry

                _service = ModelService(get_registry())
    return _service
