"""推理 API 契约测试：覆盖 05 契约测试矩阵 T25~T30。

通过 dependency_overrides 注入 FakeModelService，无需 torch / 真实权重，
保证无 torch 环境下契约测试也能全绿。
"""
import base64

import pytest
from fastapi.testclient import TestClient

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.deps import get_model_service

def _png_bytes():
    import numpy as np

    cv2 = pytest.importorskip("cv2")
    ok, buf = cv2.imencode(".png", np.full((64, 64, 3), 100, dtype=np.uint8))
    return buf.tobytes()

class FakeModelService:
    """可配置行为的假服务，用于验证路由契约。"""
    def __init__(self):
        self.infer_raises: Exception | None = None
        self.infer_result = {
            "model": "baseline",
            "elapsed_ms": 10,
            "input_size": [256, 256],
            "result": base64.b64encode(b"fake-png-bytes").decode(),
            "result_format": "png",
        }

    def status(self):
        return {"model": "baseline", "loaded": False, "available": True}

    async def infer(self, image_bytes: bytes, model_name: str | None = None):
        if self.infer_raises is not None:
            raise self.infer_raises
        if model_name == "ghost":
            raise exc.ModelNotFound("model not found")
        return self.infer_result

@pytest.fixture()
def fake_service():
    svc = FakeModelService()
    from main import app
    app.dependency_overrides[get_model_service] = lambda: svc
    yield svc
    app.dependency_overrides.pop(get_model_service, None)

# T25：合法图像推理 → 200，result 可解码，model 字段正确
def test_inference_valid_image_200(client: TestClient, auth_headers, fake_service):
    resp = client.post(
        "/api/v1/inference",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "baseline"
    assert body["result_format"] == "png"
    assert base64.b64decode(body["result"])  # 可解码

# T26：非法文件类型 → 400
def test_inference_invalid_type_400(client: TestClient, auth_headers, fake_service):
    resp = client.post(
        "/api/v1/inference",
        headers=auth_headers,
        files={"file": ("x.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "invalid file type"

# T27：文件过大 → 400（通过调小上限避免构造 10MB）
def test_inference_too_large_400(client: TestClient, auth_headers, fake_service, monkeypatch):
    monkeypatch.setattr(get_settings(), "MAX_UPLOAD_SIZE", 5)
    resp = client.post(
        "/api/v1/inference",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"] == "file too large"

# T28：未带 token → 401
def test_inference_requires_auth(client: TestClient):
    resp = client.post(
        "/api/v1/inference",
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "not authenticated"

# T29：指定不存在的 model → 404
def test_inference_model_not_found_404(client: TestClient, auth_headers, fake_service):
    resp = client.post(
        "/api/v1/inference?model=ghost",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 404
    assert resp.json()["detail"] == "model not found"

# T30：推理不可用（torch 缺失/加载失败）→ 503
def test_inference_unavailable_503(client: TestClient, auth_headers, fake_service):
    fake_service.infer_raises = exc.InferenceUnavailable("inference unavailable")
    resp = client.post(
        "/api/v1/inference",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 503
    assert resp.json()["detail"] == "inference unavailable"

# 状态接口不触发加载，返回当前状态
def test_inference_status(client: TestClient, auth_headers, fake_service):
    resp = client.get("/api/v1/inference/status", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["model"] == "baseline"
    assert body["loaded"] is False
