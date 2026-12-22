"""端到端真实推理测试：覆盖 05 契约 T31（有 torch + 权重时运行，否则 skip）。

不参与无 torch 环境的默认全绿门禁；验证真实权重加载 + 推理管线能跑通。
"""
import os

import pytest

torch = pytest.importorskip("torch")  # noqa: F841

BASELINE_WEIGHT = r"E:\retina_segmentation_app\outputs\unet_best.pth"

def test_e2e_baseline_inference_runs(client, auth_headers):
    if not os.path.exists(BASELINE_WEIGHT):
        pytest.skip("baseline weight not found, skip e2e")

    import numpy as np
    import cv2

    # 合成一张类视网膜灰度图（亮圆在暗背景上），保证管线跑通
    img = np.zeros((256, 256, 3), dtype=np.uint8)
    cv2.circle(img, (128, 128), 100, (180, 180, 180), -1)
    ok, buf = cv2.imencode(".png", img)
    assert ok

    resp = client.post(
        "/api/v1/inference",
        headers=auth_headers,
        files={"file": ("x.png", buf.tobytes(), "image/png")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "baseline"
    assert body["result_format"] == "png"
    import base64
    decoded = base64.b64decode(body["result"])
    assert len(decoded) > 0
