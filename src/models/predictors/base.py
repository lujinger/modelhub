"""TorchPredictor：单个模型的加载与前向推理封装（05 契约 D-011/D-012）。

职责边界：只管「给定模型配置 → 加载权重 → 跑一次前向 → 出二值掩码」，
不管该用哪个模型、不管线程安全、不管 HTTP——这些是 ModelService 和 router 的事。
torch 懒加载（D-012）：未安装 torch 时仅构造/预测抛错，不影响服务其余部分导入。
"""
from __future__ import annotations

import numpy as np

from src.core import exceptions as exc
from src.models.predictors.nets import get_net_class

class TorchPredictor:
    """封装一个已加载权重的 PyTorch 模型，提供 predict()。"""

    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = None
        self._device = "cpu"
        self._load()

    def _load(self) -> None:
        """按注册表 architecture 取模型类，构造并加载 state_dict。失败抛 InferenceUnavailable。"""
        import torch
        import torch.nn as nn

        architecture = self.cfg.get("architecture")
        net_cls = get_net_class(architecture)
        if net_cls is None:
            raise exc.ModelNotFound(f"model architecture not found: {architecture}")

        kwargs = self.cfg.get("kwargs") or {}
        try:
            model = net_cls(
                in_channels=self.cfg.get("in_channels", 1),
                out_channels=self.cfg.get("out_channels", 1),
                **kwargs,
            )
        except TypeError as e:
            raise exc.InferenceUnavailable(f"failed to build model: {e}") from e

        weight_path = self.cfg.get("weight_path")
        try:
            state = torch.load(weight_path, map_location=self._device, weights_only=False)
        except Exception as e:
            raise exc.InferenceUnavailable(f"failed to load weight: {e}") from e

        # 兼容 state_dict 保存 与 整模型保存两种方式
        if isinstance(state, nn.Module):
            state = state.state_dict()
        try:
            model.load_state_dict(state)
        except Exception as e:
            raise exc.InferenceUnavailable(f"weight mismatch: {e}") from e

        model.eval()
        self.model = model

    def predict(self, input_array: np.ndarray, original_size: tuple[int, int]) -> np.ndarray:
        """前向推理 + sigmoid 阈值 + resize 回原图尺寸，返回 (H,W) uint8 二值掩码(0/255)。"""
        import cv2
        import torch

        if self.model is None:
            raise exc.InferenceUnavailable("model not loaded")

        with torch.no_grad():
            tensor = torch.from_numpy(input_array).to(self._device)
            logits = self.model(tensor)
            prob = torch.sigmoid(logits)

        threshold = float(self.cfg.get("threshold", 0.5))
        mask = (prob.cpu().numpy()[0, 0] > threshold).astype(np.uint8) * 255

        # resize 回原图尺寸（INTER_NEAREST 保持二值）
        orig_w, orig_h = original_size
        if (orig_w, orig_h) != mask.shape[::-1]:
            mask = cv2.resize(mask, (orig_w, orig_h), interpolation=cv2.INTER_NEAREST)
        return mask
