"""预处理契约测试：覆盖 05 契约测试矩阵 T21~T24。

无需 torch；需 opencv（preprocess 懒加载 cv2）。cv2 缺失时整文件 skip。
锁定训练-推理一致性：输出形状、通道、归一化范围、FOV 行为。
"""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")  # 无 opencv 时跳过整文件

from src.models.predictors.preprocess import preprocess_for_inference  # noqa: E402

def _png_bytes(shape=(300, 400, 3), value=200):
    """生成一张指定形状/灰度值的 PNG 字节串。"""
    img = np.full(shape, value, dtype=np.uint8)
    ok, buf = cv2.imencode(".png", img)
    assert ok
    return buf.tobytes()

# T21：输出形状 (1,1,H,W)、float32、值范围 [0,1]
def test_preprocess_output_shape_and_range():
    cfg = {"input_size": [256, 256], "grayscale": True, "normalize": True, "apply_fov": False}
    arr, (orig_w, orig_h) = preprocess_for_inference(_png_bytes(), cfg)
    assert arr.shape == (1, 1, 256, 256)
    assert arr.dtype == np.float32
    assert arr.min() >= 0.0 and arr.max() <= 1.0
    assert (orig_w, orig_h) == (400, 300)  # 原图尺寸保留

# T22：3 通道彩色输入被转灰度（输出单通道）
def test_preprocess_rgb_to_grayscale():
    cfg = {"input_size": [128, 128], "grayscale": True, "normalize": True, "apply_fov": False}
    arr, _ = preprocess_for_inference(_png_bytes(shape=(100, 100, 3)), cfg)
    assert arr.shape == (1, 1, 128, 128)

# T23：任意输入尺寸都 resize 到 input_size
@pytest.mark.parametrize("size", [[64, 64], [256, 256], [512, 512]])
def test_preprocess_resize_to_input_size(size):
    cfg = {"input_size": size, "grayscale": True, "normalize": True, "apply_fov": False}
    arr, _ = preprocess_for_inference(_png_bytes(shape=(300, 200)), cfg)
    assert arr.shape[2:] == tuple(size)

# T24：apply_fov=True 时掩码只减不增（sum <= 未应用 FOV），且形状一致
def test_preprocess_apply_fov_invariant():
    cfg_on = {"input_size": [256, 256], "grayscale": True, "normalize": True, "apply_fov": True}
    cfg_off = {"input_size": [256, 256], "grayscale": True, "normalize": True, "apply_fov": False}
    data = _png_bytes(shape=(256, 256), value=200)
    arr_on, _ = preprocess_for_inference(data, cfg_on)
    arr_off, _ = preprocess_for_inference(data, cfg_off)
    assert arr_on.shape == arr_off.shape
    assert arr_on.sum() <= arr_off.sum() + 1e-3  # FOV 掩码∈[0,1]，相乘只减不增
