"""推理预处理：训练-推理一致性的单一事实源（05 契约 §2）。

流程对齐 retina_project/data/preprocess.py（训练）与 inference_utils.py（旧推理）：
  解码(BGR) → 灰度 → resize(INTER_CUBIC) → /255 归一化 → (可选)生成并乘 FOV 掩码 → (1,1,H,W)

cv2 懒加载（D-012）：未安装 opencv 时仅本函数抛错，不影响其余模块导入。
"""
from __future__ import annotations

import numpy as np

def generate_fov_mask(gray: np.ndarray) -> np.ndarray:
    """自动生成视场（FOV）掩码：输入灰度图 (H,W)，输出 0/1 float32 掩码。

    逻辑复刻自 retina_project/data/preprocess.py._auto_generate_fov_mask，
    保证训练时乘入输入图的 FOV 与推理时一致。
    """
    import cv2

    blurred = cv2.GaussianBlur(gray, (7, 7), 0)
    _, thresh = cv2.threshold(blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if (thresh > 0).sum() < thresh.size * 0.3:
        thresh = 255 - thresh
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (15, 15))
    closed = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel)
    opened = cv2.morphologyEx(closed, cv2.MORPH_OPEN, kernel)
    contours, _ = cv2.findContours(opened, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return np.ones_like(gray, dtype=np.float32)
    largest = max(contours, key=cv2.contourArea)
    hull = cv2.convexHull(largest)
    mask = np.zeros_like(gray)
    cv2.drawContours(mask, [hull], -1, 255, -1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    if mask.sum() < 0.3 * mask.size and len(largest) >= 5:
        ellipse = cv2.fitEllipse(largest)
        mask_e = np.zeros_like(gray)
        cv2.ellipse(mask_e, ellipse, 255, -1)
        mask = mask_e
    return (mask > 0).astype(np.float32)

def preprocess_for_inference(image_bytes: bytes, cfg: dict) -> tuple[np.ndarray, tuple[int, int]]:
    """把上传图片转成模型输入张量。

    Args:
        image_bytes: 上传文件的原始字节
        cfg: 注册表中该模型的配置（含 input_size/grayscale/normalize/apply_fov）

    Returns:
        (input_array shape (1, C, H, W) float32 范围[0,1], 原图尺寸 (orig_w, orig_h))

    Raises:
        ValueError: 图片无法解码
    """
    import cv2

    arr = np.frombuffer(image_bytes, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)  # BGR
    if img is None:
        raise ValueError("invalid image: cannot decode")

    orig_h, orig_w = img.shape[:2]
    target_size = tuple(cfg.get("input_size", [256, 256]))

    gray_for_fov = None
    if cfg.get("grayscale", True):
        if len(img.shape) == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray_for_fov = img
    else:
        gray_for_fov = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    img = cv2.resize(img, target_size, interpolation=cv2.INTER_CUBIC)

    if cfg.get("normalize", True):
        img = img.astype(np.float32) / 255.0
    else:
        img = img.astype(np.float32)

    if cfg.get("apply_fov", False):
        fov = generate_fov_mask(gray_for_fov)
        fov = cv2.resize(fov, target_size, interpolation=cv2.INTER_NEAREST)
        img = img * fov

    # 组装 (1, C, H, W)
    if img.ndim == 2:
        tensor = img[np.newaxis, np.newaxis, :, :]  # (1,1,H,W)
    else:
        tensor = img.transpose(2, 0, 1)[np.newaxis, ...].astype(np.float32)  # (1,C,H,W)

    return tensor, (orig_w, orig_h)

def encode_mask_png(mask: np.ndarray) -> str:
    """把二值掩码 (H,W) uint8 编码为 base64 PNG 字符串。"""
    import base64

    import cv2

    ok, buf = cv2.imencode(".png", mask)
    if not ok:
        raise ValueError("failed to encode mask to png")
    return base64.b64encode(buf.tobytes()).decode("ascii")
