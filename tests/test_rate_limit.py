"""限流与配额契约测试：覆盖 06 契约 T41~T43。

限流默认被 conftest 关闭，本文件显式开启并注入干净的 MemoryRateLimiter（无 Redis 也全绿）。
"""
import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from main import app
from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.deps import check_quota, get_model_service
from src.core.rate_limit import MemoryRateLimiter, get_limiter, reset_limiter
from src.models.audit import AuditLog
from src.models.task import InferenceTask

class _FakeModelService:
    def status(self):
        return {"model": "baseline", "loaded": False, "available": True}

    async def infer(self, image_bytes: bytes, model_name: str | None = None):
        return {
            "model": model_name or "baseline",
            "elapsed_ms": 1,
            "input_size": [256, 256],
            "result": "Zg==",
            "result_format": "png",
        }

@pytest.fixture()
def enable_rate_limit(monkeypatch):
    """开启限流 + 阈值 2 + 注入干净 MemoryRateLimiter（覆盖 deps 模块引用）。"""
    monkeypatch.setattr(get_settings(), "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(get_settings(), "RATE_LIMIT_PER_MINUTE", 2)
    mem = MemoryRateLimiter()
    monkeypatch.setattr("src.core.deps.get_limiter", lambda: mem)
    app.dependency_overrides[get_model_service] = _FakeModelService
    yield mem
    app.dependency_overrides.pop(get_model_service, None)

# T41：超限流阈值 → 429 + Retry-After 头
def test_rate_limit_429_with_retry_after(client: TestClient, auth_headers, enable_rate_limit):
    files = {"file": ("x.png", b"fake-image-bytes", "image/png")}
    for _ in range(2):
        r = client.post("/api/v1/inference", headers=auth_headers, files=files)
        assert r.status_code == 200
    r = client.post("/api/v1/inference", headers=auth_headers, files=files)
    assert r.status_code == 429
    assert r.json()["detail"] == "rate limit exceeded"
    assert "retry-after" in {k.lower() for k in r.headers}

# T42：Redis 不可达时自动降级内存计数，服务不崩（不返 503）
def test_limiter_falls_back_to_memory_when_redis_unreachable(monkeypatch):
    monkeypatch.setattr(get_settings(), "REDIS_URL", "redis://127.0.0.1:1")  # 不可达端口
    reset_limiter()
    try:
        lim = get_limiter()
        assert isinstance(lim, MemoryRateLimiter), "应降级为内存限流器"
        # 内存限流器正常工作（不抛异常、不返 503）
        assert lim.allow("t42", 1, 60) is True
        assert lim.allow("t42", 1, 60) is False
    finally:
        reset_limiter()

# T43：超日配额 → 抛 QuotaExceeded（端到端校验依赖逻辑）
async def test_quota_exceeded(db_session, monkeypatch):
    monkeypatch.setattr(get_settings(), "DEFAULT_DAILY_QUOTA", 1)
    from src.schemas.user import UserCreate
    from src.services import auth_service

    user = await auth_service.register(
        db_session, UserCreate(username="quser", email="q@e.com", password="Passw0rd!")
    )
    # 当日已有 1 条任务 → 达到配额上限
    db_session.add(InferenceTask(user_id=user.id, model_name="baseline", status="succeeded"))
    await db_session.commit()

    with pytest.raises(exc.QuotaExceeded):
        await check_quota(user=user, db=db_session)