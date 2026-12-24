"""Refresh token 契约测试：覆盖 07 契约 T52~T60。全部无需 torch，绿门禁。"""
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from src.core.security import hash_token
from src.models.audit import AuditLog
from src.models.refresh_token import RefreshToken

def _login(client: TestClient, username: str) -> dict:
    """注册 + 登录，返回含 access_token / refresh_token 的完整响应。"""
    client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@e.com", "password": "Passw0rd!"},
    )
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": "Passw0rd!"},
    )
    assert r.status_code == 200, r.text
    return r.json()

# T52：login 响应含 refresh_token，且 access_token 仍正常（回归不破坏）
def test_login_returns_refresh_token(client: TestClient):
    body = _login(client, "u52")
    assert body["refresh_token"]
    assert body["access_token"]

# T53：合法 refresh → 200，返回新 access + 新 refresh，且新 refresh ≠ 旧（轮换生效）
def test_refresh_returns_new_pair_and_rotates(client: TestClient):
    old = _login(client, "u53")["refresh_token"]
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert r.status_code == 200
    data = r.json()
    assert data["access_token"]
    assert data["refresh_token"]
    assert data["refresh_token"] != old

# T54：旧 refresh token 用一次后失效，第二次 → 401
def test_old_refresh_invalid_after_use(client: TestClient):
    old = _login(client, "u54")["refresh_token"]
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": old}).status_code == 200
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": old})
    assert r.status_code == 401
    assert r.json()["detail"] == "invalid refresh token"

# T55：无效 refresh token（乱码/空/形似）→ 统一 401，不区分原因（防枚举）
def test_invalid_refresh_token_401_unified(client: TestClient):
    for bad in ["garbage", "", "eyJhbGciOi.not-a-real-jwt"]:
        r = client.post("/api/v1/auth/refresh", json={"refresh_token": bad})
        assert r.status_code == 401, bad
        assert r.json()["detail"] == "invalid refresh token"

# T56：重放检测 → 401 + 该用户全部 token 被吊销 + 审计 refresh_reuse
async def test_replay_detection_revokes_all_and_audits(client: TestClient, db_session):
    rt1 = _login(client, "u56")["refresh_token"]
    # 第二个设备也登录，拿到 rt2（同一用户两个 active token）
    rt2 = _login(client, "u56")["refresh_token"]
    # 用 rt1 轮换一次 → rt1 作废
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt1}).status_code == 200
    # 重放已作废的 rt1 → 触发重放检测：吊销全部 + 审计 refresh_reuse
    r = client.post("/api/v1/auth/refresh", json={"refresh_token": rt1})
    assert r.status_code == 401
    # 全量吊销生效：rt2 也被吊销（直接查库验证，不再调 /refresh，否则会再产生一条 refresh_reuse）
    rt2_row = (
        await db_session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(rt2))
        )
    ).scalar_one()
    assert rt2_row.revoked_at is not None
    # 审计留痕：恰好 1 条 refresh_reuse（验证 rt2 走查库，没触发第二次）
    rows = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "refresh_reuse"))
    ).scalars().all()
    assert len(rows) == 1

# T57：/logout 只吊销指定 token，不影响该用户其他设备
async def test_logout_revokes_one_not_others(client: TestClient, db_session):
    b1 = _login(client, "u57")
    rt1, at1 = b1["refresh_token"], b1["access_token"]
    rt2 = _login(client, "u57")["refresh_token"]
    headers = {"Authorization": f"Bearer {at1}"}
    r = client.post("/api/v1/auth/logout", headers=headers, json={"refresh_token": rt1})
    assert r.status_code == 200
    # 验证 rt1 已吊销：直接查库（不调 /refresh——用已作废 token 调 /refresh 会触发 replay→revoke_all，误伤 rt2）
    rt1_row = (
        await db_session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(rt1))
        )
    ).scalar_one()
    assert rt1_row.revoked_at is not None
    # rt2 仍有效（单设备登出不波及其他设备）
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt2}).status_code == 200

# T58：/logout-all 吊销该用户全部 refresh token
def test_logout_all_revokes_all(client: TestClient):
    b1 = _login(client, "u58")
    rt1, at1 = b1["refresh_token"], b1["access_token"]
    rt2 = _login(client, "u58")["refresh_token"]
    headers = {"Authorization": f"Bearer {at1}"}
    r = client.post("/api/v1/auth/logout-all", headers=headers)
    assert r.status_code == 200
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt1}).status_code == 401
    assert client.post("/api/v1/auth/refresh", json={"refresh_token": rt2}).status_code == 401

# ---------- T59：限流 ----------
@pytest.fixture()
def enable_refresh_rate_limit(monkeypatch):
    """开启限流 + 阈值 3（login 消耗 register+login 共 2 次，故再 1 次 refresh 成功、第 2 次 429）。"""
    from src.core.config import get_settings
    from src.core.rate_limit import MemoryRateLimiter

    monkeypatch.setattr(get_settings(), "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(get_settings(), "RATE_LIMIT_PER_MINUTE", 3)
    limiter = MemoryRateLimiter()  # 必须是同一实例，否则每次请求新建空限流器，计数永不累积
    monkeypatch.setattr("src.core.deps.get_limiter", lambda: limiter)
    yield

# T59：/refresh 受限流约束 → 429
def test_refresh_rate_limited_429(client: TestClient, enable_refresh_rate_limit):
    rt = _login(client, "u59")["refresh_token"]
    # 第 1 次 refresh 成功（IP 配额：register+login=2，本次=3，达上限）
    r1 = client.post("/api/v1/auth/refresh", json={"refresh_token": rt})
    assert r1.status_code == 200
    rt = r1.json()["refresh_token"]
    # 第 2 次超限 → 429
    r2 = client.post("/api/v1/auth/refresh", json={"refresh_token": rt})
    assert r2.status_code == 429

# T60：并发刷新竞争——同一 refresh token 两个并发请求，恰好一个 200 一个 401，不产生重复有效 token
async def test_concurrent_refresh_race_one_wins(client: TestClient, db_session):
    rt = _login(client, "u60")["refresh_token"]

    def do_refresh():
        return client.post("/api/v1/auth/refresh", json={"refresh_token": rt})

    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(lambda _: do_refresh(), range(2)))

    codes = sorted(r.status_code for r in results)
    assert codes == [200, 401], codes  # 恰好一胜一负

    # 找到该用户，验证只有 1 个 active token（乐观锁保证没有重复签发）
    row = (
        await db_session.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(rt))
        )
    ).scalar_one()
    active = (
        await db_session.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == row.user_id, RefreshToken.revoked_at.is_(None)
            )
        )
    ).scalars().all()
    assert len(active) == 1