"""模型注册表契约测试：覆盖 04 契约测试矩阵 T12 ~ T20。"""
import pytest
from fastapi.testclient import TestClient

from src.services.model_registry import ModelRegistry, get_registry

# T12：GET /models 返回全部模型，is_active 唯一 true，active 一致
def test_list_models_active_unique(client: TestClient, auth_headers):
    resp = client.get("/api/v1/models", headers=auth_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert {m["name"] for m in body["models"]} == {"baseline", "attention", "mobile"}
    active_flags = [m["is_active"] for m in body["models"]]
    assert sum(active_flags) == 1
    active_name = next(m["name"] for m in body["models"] if m["is_active"])
    assert body["active"] == active_name
    for m in body["models"]:  # D-010 通用字段
        assert "architecture" in m and "task" in m

# T13：GET /models/{name} 详情正确
def test_get_model_detail(client: TestClient, auth_headers):
    resp = client.get("/api/v1/models/baseline", headers=auth_headers)
    assert resp.status_code == 200
    m = resp.json()
    assert m["name"] == "baseline"
    assert m["architecture"] == "unet"
    assert m["task"] == "segmentation"
    assert m["input_size"] == [256, 256]

# T14：GET 不存在 → 404
def test_get_model_not_found_404(client: TestClient, auth_headers):
    resp = client.get("/api/v1/models/nonexistent", headers=auth_headers)
    assert resp.status_code == 404
    assert resp.json()["detail"] == "model not found"

# T15：activate 成功后 active 切换
def test_activate_switches_active(client: TestClient, auth_headers):
    resp = client.post("/api/v1/models/mobile/activate", headers=auth_headers)
    assert resp.status_code == 200
    assert resp.json()["active"] == "mobile"
    body = client.get("/api/v1/models", headers=auth_headers).json()
    assert body["active"] == "mobile"
    assert next(m for m in body["models"] if m["name"] == "mobile")["is_active"] is True

# T16：activate 不存在 → 404，active 不变
def test_activate_not_found_404(client: TestClient, auth_headers):
    before = client.get("/api/v1/models", headers=auth_headers).json()["active"]
    resp = client.post("/api/v1/models/ghost/activate", headers=auth_headers)
    assert resp.status_code == 404
    after = client.get("/api/v1/models", headers=auth_headers).json()["active"]
    assert after == before

# T17：available=false 的模型 activate → 409，active 不变（回滚）
def test_activate_unavailable_409(client: TestClient, auth_headers, monkeypatch):
    reg = get_registry()
    real = reg._is_available

    def fake(cfg):
        return False if cfg.get("name") == "mobile" else real(cfg)

    monkeypatch.setattr(reg, "_is_available", fake)
    before = client.get("/api/v1/models", headers=auth_headers).json()["active"]
    resp = client.post("/api/v1/models/mobile/activate", headers=auth_headers)
    assert resp.status_code == 409
    assert resp.json()["detail"] == "model weight not available"
    after = client.get("/api/v1/models", headers=auth_headers).json()["active"]
    assert after == before

# T18：/models 系列接口未带 token → 401
@pytest.mark.parametrize(
    "method, path",
    [
        ("get", "/api/v1/models"),
        ("get", "/api/v1/models/baseline"),
        ("post", "/api/v1/models/baseline/activate"),
    ],
)
def test_models_require_auth(client: TestClient, method, path):
    resp = getattr(client, method)(path)
    assert resp.status_code == 401
    assert resp.json()["detail"] == "not authenticated"

# T19：权重缺失 → 模型仍在清单但 available=false（临时 YAML，不依赖真实文件）
def test_missing_weight_marked_unavailable(tmp_path):
    real_weight = tmp_path / "real.pth"
    real_weight.write_bytes(b"x")
    missing = tmp_path / "missing.pth"  # 故意不创建
    cfg = tmp_path / "models.yaml"
    cfg.write_text(
        "default_active: ok\n"
        "models:\n"
        "  - name: ok\n"
        f"    weight_path: {real_weight.as_posix()}\n"
        "  - name: ghost\n"
        f"    weight_path: {missing.as_posix()}\n",
        encoding="utf-8",
    )
    reg = ModelRegistry(registry_path=str(cfg))
    models = {m["name"]: m for m in reg.list_models()}
    assert "ghost" in models  # 缺失仍可见
    assert models["ghost"]["available"] is False
    assert models["ok"]["available"] is True

# T20：default_active 缺失时不崩，退化为第一个可用模型
def test_no_default_active_falls_back(tmp_path):
    real_weight = tmp_path / "real.pth"
    real_weight.write_bytes(b"x")
    cfg = tmp_path / "models.yaml"
    cfg.write_text(
        "models:\n"
        "  - name: only\n"
        f"    weight_path: {real_weight.as_posix()}\n",
        encoding="utf-8",
    )
    reg = ModelRegistry(registry_path=str(cfg))
    assert reg.active_name() == "only"
    assert reg.list_models()[0]["is_active"] is True

# T21：模型规模指标已实测回填（非空且为正），锁死「新增模型必须填 params_m/flops_g」
def test_model_stats_are_backfilled(client: TestClient, auth_headers):
    resp = client.get("/api/v1/models", headers=auth_headers)
    assert resp.status_code == 200
    for m in resp.json()["models"]:
        assert m["params_m"] is not None and m["params_m"] > 0, (
            f"{m['name']} 的 params_m 未回填"
        )
        assert m["flops_g"] is not None and m["flops_g"] > 0, (
            f"{m['name']} 的 flops_g 未回填"
        )