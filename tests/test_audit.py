"""审计日志契约测试：覆盖 06 契约 T44~T46。审计写库不影响主响应，失败兜底。"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from src.models.audit import AuditLog

async def _login_audit_rows(db_session) -> list[AuditLog]:
    return (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "login"))
    ).scalars().all()

# T44：login 成功与失败都写 audit_logs（detail 含 success）
async def test_login_audit_success_and_failure(client: TestClient, db_session):
    client.post(
        "/api/v1/auth/register",
        json={"username": "aud", "email": "aud@e.com", "password": "Passw0rd!"},
    )
    client.post("/api/v1/auth/login", json={"username": "aud", "password": "Passw0rd!"})
    client.post("/api/v1/auth/login", json={"username": "aud", "password": "wrong-pass"})

    rows = await _login_audit_rows(db_session)
    successes = [r for r in rows if r.detail and r.detail.get("success") is True]
    failures = [r for r in rows if r.detail and r.detail.get("success") is False]
    assert len(successes) == 1
    assert len(failures) == 1
    assert rows[0].target == "aud"

# T45：activate 写 audit_logs（action=activate，target=model name）
async def test_activate_audit(client: TestClient, auth_headers, db_session):
    client.post("/api/v1/models/baseline/activate", headers=auth_headers)
    rows = (
        await db_session.execute(select(AuditLog).where(AuditLog.action == "activate"))
    ).scalars().all()
    assert len(rows) == 1
    assert rows[0].target == "baseline"
    assert rows[0].user_id is not None  # 已认证操作，user_id 非空

# T46：未认证访问不产生 user_id 非空的审计记录
async def test_unauthenticated_no_user_audit(client: TestClient, db_session):
    client.get("/api/v1/models")  # 401
    client.post(
        "/api/v1/inference",
        files={"file": ("x.png", b"x", "image/png")},
    )  # 401
    rows = (
        await db_session.execute(select(AuditLog).where(AuditLog.user_id.isnot(None)))
    ).scalars().all()
    assert len(rows) == 0