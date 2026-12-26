"""监控指标契约测试：覆盖 08 契约 T66~T68。无需 torch、无需 Prometheus server。"""
from fastapi.testclient import TestClient

from src.core.metrics import HTTP_REQUESTS_TOTAL

def _counter_value(path: str, method: str = "GET") -> float:
    for sample in HTTP_REQUESTS_TOTAL.collect():
        for s in sample.samples:
            if s.labels.get("path") == path and s.labels.get("method") == method:
                return float(s.value)
    return 0.0

# T66：/metrics 免认证可达，200，内容类型为 prometheus 文本格式
def test_metrics_endpoint_reachable(client: TestClient):
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "text/plain" in r.headers["content-type"]

# T67：/metrics 输出包含关键指标名
def test_metrics_contains_key_names(client: TestClient):
    body = client.get("/metrics").text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body

# T68：发一次 HTTP 请求后，http_requests_total 对应计数增长（中间件非空壳）
def test_middleware_increments_counter(client: TestClient):
    path = "/api/health"
    before = _counter_value(path)
    client.get(path)
    after = _counter_value(path)
    assert after > before, f"counter 未增长: before={before} after={after}"