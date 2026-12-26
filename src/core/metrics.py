"""监控指标（08 契约 D-031）：prometheus-client 定义指标 + ASGI 中间件采集 HTTP。

纪律：
- HTTP 路径归一化为路由模板（/api/v1/tasks/{task_id}），防标签爆炸
- 推理指标在 ModelService 埋点（observe_inference），同步异步共用 infer 路径，自动全覆盖
- /metrics 免认证由 main.py 挂载，生产靠网络策略保护（D-034）
"""
from __future__ import annotations

import time

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

__all__ = [
    "MetricsMiddleware",
    "observe_inference",
    "update_model_gauges",
    "CONTENT_TYPE_LATEST",
    "generate_latest",
]

HTTP_REQUESTS_TOTAL = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "path", "status"]
)
HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds", "HTTP request duration in seconds", ["method", "path"]
)
INFERENCE_REQUESTS_TOTAL = Counter(
    "inference_requests_total", "Total inference requests", ["model", "status"]
)
INFERENCE_DURATION = Histogram(
    "inference_duration_seconds", "Inference duration in seconds", ["model"]
)
ACTIVE_MODELS = Gauge("active_models", "Number of currently loaded models")
REGISTERED_MODELS = Gauge("registered_models", "Number of registered models")

def observe_inference(model: str, success: bool, elapsed_ms: int) -> None:
    """推理埋点：ModelService 调用，成功/失败都记（同步与异步共用）。"""
    INFERENCE_REQUESTS_TOTAL.labels(
        model=model, status="success" if success else "fail"
    ).inc()
    INFERENCE_DURATION.labels(model=model).observe(max(elapsed_ms, 0) / 1000.0)

def update_model_gauges(registered: int, loaded: int) -> None:
    """更新模型规模 gauge（启动与模型变更时调用）。"""
    REGISTERED_MODELS.set(registered)
    ACTIVE_MODELS.set(loaded)

def _normalize_path(scope: dict) -> str:
    """取路由模板路径；未匹配（404 等）退化为原始 path，避免高基数标签爆炸。"""
    route = scope.get("route")
    path = getattr(route, "path", None)
    if path:
        return path
    return scope.get("path", "/")

class MetricsMiddleware:
    """纯 ASGI 中间件：记录 HTTP 请求量与延迟，含 4xx/5xx（不被异常处理器吞掉）。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        start = time.perf_counter()
        status_code = 500

        async def _send(message):
            nonlocal status_code
            if message.get("type") == "http.response.start":
                status_code = message.get("status", 500)
            await send(message)

        try:
            await self.app(scope, receive, _send)
        finally:
            method = scope.get("method", "GET")
            path = _normalize_path(scope)
            duration = max(time.perf_counter() - start, 0.0)
            HTTP_REQUESTS_TOTAL.labels(
                method=method, path=path, status=str(status_code)
            ).inc()
            HTTP_REQUEST_DURATION.labels(method=method, path=path).observe(duration)