"""健康检查契约测试：覆盖 03 契约 §1 与测试矩阵 T1 / T2。"""
import pytest
from fastapi.testclient import TestClient

import main as main_module
from src.core.config import get_settings

# T1：健康检查免认证、探库成功返回 200 且响应体符合契约
def test_health_ok_without_auth(client: TestClient):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["version"] == get_settings().APP_VERSION
    # 契约承诺：不泄露堆栈/敏感信息
    assert "detail" not in body or "Traceback" not in str(body)

# T2：数据库不可达时返回 503，且不抛出异常堆栈给前端
def test_health_db_down_returns_503(client: TestClient, monkeypatch: pytest.MonkeyPatch):
    class _FailingEngine:
        def connect(self, *args, **kwargs):
            # 模拟建立连接时失败（真实场景：DB 不可达会在获取连接时抛错）
            raise ConnectionError("simulated db down")

    # AsyncEngine.connect 是只读描述符，无法在实例上 setattr；
    # 改为替换 main 模块命名空间中的 engine 引用（health() 实际读取该名字）。
    monkeypatch.setattr(main_module, "engine", _FailingEngine())

    resp = client.get("/api/health")
    assert resp.status_code == 503
    body = resp.json()
    assert body["status"] == "degraded"
    assert body["db"] == "down"
    assert body["version"] == get_settings().APP_VERSION