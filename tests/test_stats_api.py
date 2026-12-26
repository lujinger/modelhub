"""统计大盘契约测试：覆盖 08 契约 T61~T65。造任务数据 → 断言聚合正确。"""
from datetime import datetime

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.task import InferenceTask

# T61：未认证 → 401
def test_stats_requires_auth(client: TestClient):
    r = client.get("/api/v1/stats")
    assert r.status_code == 401

# T62：认证后 → 200，字段齐全
def test_stats_authed_200_fields(client: TestClient, auth_headers):
    r = client.get("/api/v1/stats", headers=auth_headers)
    assert r.status_code == 200
    body = r.json()
    for key in [
        "total_users", "total_tasks", "succeeded_tasks", "failed_tasks",
        "pending_tasks", "success_rate", "avg_elapsed_ms", "tasks_by_model",
        "tasks_last_7_days",
    ]:
        assert key in body, key
    assert len(body["tasks_last_7_days"]) == 7

# T63：造数据后聚合值正确（成功率/平均耗时/按模型分布）
async def test_stats_aggregation_correct(client: TestClient, auth_headers, db_session: AsyncSession):
    from src.services import auth_service

    user = await auth_service.get_user_by_username(db_session, "tester")
    uid = user.id
    specs = [
        ("baseline", "succeeded", 50),
        ("baseline", "succeeded", 70),
        ("attention", "failed", None),
        ("mobile", "succeeded", 30),
    ]
    for model, status, elapsed in specs:
        db_session.add(
            InferenceTask(
                user_id=uid, model_name=model, status=status,
                elapsed_ms=elapsed, created_at=datetime.utcnow(),
            )
        )
    await db_session.commit()

    body = client.get("/api/v1/stats", headers=auth_headers).json()
    assert body["total_tasks"] == 4
    assert body["succeeded_tasks"] == 3
    assert body["failed_tasks"] == 1
    assert body["pending_tasks"] == 0
    assert abs(body["success_rate"] - 0.75) < 1e-6
    assert body["avg_elapsed_ms"] == 50.0  # (50+70+30)/3
    assert body["tasks_by_model"] == {"baseline": 2, "attention": 1, "mobile": 1}

# T64：近 7 天无数据天补 0、按日期升序；今天有数据则末尾天计数正确
async def test_stats_last_7_days_fills_zeros(client: TestClient, auth_headers, db_session: AsyncSession):
    from src.services import auth_service

    user = await auth_service.get_user_by_username(db_session, "tester")
    db_session.add(
        InferenceTask(user_id=user.id, model_name="baseline", status="succeeded",
                      elapsed_ms=10, created_at=datetime.utcnow())
    )
    await db_session.commit()
    body = client.get("/api/v1/stats", headers=auth_headers).json()
    days = body["tasks_last_7_days"]
    assert days[-1]["count"] == 1          # 今天（末尾）
    assert all(d["count"] == 0 for d in days[:-1])  # 其余 6 天补 0
    dates = [d["date"] for d in days]
    assert dates == sorted(dates)        # 按日期升序

# T65：空库零值不报错（success_rate=0、avg_elapsed_ms=None、7 天全 0）
def test_stats_empty_db_zero_values(client: TestClient, auth_headers):
    body = client.get("/api/v1/stats", headers=auth_headers).json()
    assert body["total_tasks"] == 0
    assert body["success_rate"] == 0
    assert body["avg_elapsed_ms"] is None
    assert body["tasks_by_model"] == {}
    assert all(d["count"] == 0 for d in body["tasks_last_7_days"])