"""异步任务 API 契约测试：覆盖 06 契约 T33~T40、T48。

用真实 InProcessTaskBackend（线程池）+ 真实任务表 + 真实 LocalStorage（临时目录），
仅把 model_service 替换为秒回的假服务（monkeypatch task_backend 模块引用，worker 线程可见），
然后轮询任务状态——测的是真实异步闭环，无 torch 也全绿。
"""
import asyncio
import base64
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from main import app
from src.core.config import get_settings
from src.core.deps import get_task_service
from src.core.storage import LocalStorage
from src.services.task_backend import get_task_backend
from src.services.task_service import TaskService

def _png_bytes():
    import numpy as np

    cv2 = pytest.importorskip("cv2")
    ok, buf = cv2.imencode(".png", np.full((32, 32, 3), 100, dtype=np.uint8))
    return buf.tobytes()

class _FakeModelService:
    """假推理服务：worker 线程通过 monkeypatch 拿到它，秒回结果。"""

    def __init__(self):
        self.raises: Exception | None = None

    async def infer(self, image_bytes: bytes, model_name: str | None = None):
        if self.raises is not None:
            raise self.raises
        return {
            "model": model_name or "baseline",
            "elapsed_ms": 5,
            "result": base64.b64encode(b"fake-mask-png").decode(),
            "result_format": "png",
        }

@pytest.fixture()
def fake_model(monkeypatch):
    """替换 worker 调用的 model_service（模块级引用，worker 线程共享同进程内存可见）。"""
    fake = _FakeModelService()
    monkeypatch.setattr("src.services.task_backend.get_model_service", lambda: fake)
    return fake

@pytest.fixture()
def task_api(tmp_path, monkeypatch, fake_model):
    """让请求路径的 task_service 与 worker 都使用临时存储目录；注入真实 backend。"""
    monkeypatch.setattr(get_settings(), "STORAGE_ROOT", str(tmp_path))
    svc = TaskService(backend=get_task_backend(), storage=LocalStorage(str(tmp_path)))
    app.dependency_overrides[get_task_service] = lambda: svc
    yield svc
    app.dependency_overrides.pop(get_task_service, None)

def _auth_for(client: TestClient, username: str) -> dict:
    """注册并登录一个用户，返回 Bearer 头（用于构造第二个用户做 IDOR）。"""
    client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": f"{username}@e.com", "password": "Passw0rd!"},
    )
    r = client.post("/api/v1/auth/login", data={"username": username, "password": "Passw0rd!"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}

def _wait_task(client: TestClient, headers: dict, task_id: str, timeout: float = 5.0):
    """轮询任务直到终态；测试用，模拟前端轮询。"""
    start = time.time()
    while time.time() - start < timeout:
        r = client.get(f"/api/v1/tasks/{task_id}", headers=headers)
        assert r.status_code == 200, f"unexpected {r.status_code}: {r.text}"
        body = r.json()
        if body["status"] in ("succeeded", "failed"):
            return body
        time.sleep(0.05)
    raise AssertionError("task did not reach terminal state in time")

# T33：异步提交 → 202，返 task_id，响应 status=pending
def test_async_submit_returns_202(client: TestClient, auth_headers, task_api):
    resp = client.post(
        "/api/v1/inference/async",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "pending"
    assert isinstance(body["task_id"], str) and len(body["task_id"]) == 36

# T34 + T39：任务执行后流转到 succeeded，耗时与时间戳齐全
def test_async_task_completes_to_succeeded(client: TestClient, auth_headers, task_api):
    tid = client.post(
        "/api/v1/inference/async",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    ).json()["task_id"]
    body = _wait_task(client, auth_headers, tid)
    assert body["status"] == "succeeded"
    assert body["elapsed_ms"] == 5
    assert body["model"] == "baseline"
    assert body["created_at"] is not None
    assert body["finished_at"] is not None

# T38：成功后下载结果图 → 200 image/png，内容与假结果一致
def test_result_download_after_success(client: TestClient, auth_headers, task_api):
    tid = client.post(
        "/api/v1/inference/async",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    ).json()["task_id"]
    _wait_task(client, auth_headers, tid)
    r = client.get(f"/api/v1/tasks/{tid}/result", headers=auth_headers)
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert r.content == b"fake-mask-png"

# T38：任务未完成时下载 → 409（用 DB 直接造 pending 任务，确定性）
def test_result_not_finished_409(client: TestClient, auth_headers, task_api, db_session):
    from src.models.task import InferenceTask

    me = client.get("/api/v1/auth/me", headers=auth_headers).json()

    async def _make_pending():
        t = InferenceTask(
            id=str(uuid.uuid4()), user_id=me["id"], model_name="baseline", status="pending"
        )
        db_session.add(t)
        await db_session.commit()
        return t.id

    tid = asyncio.get_event_loop().run_until_complete(_make_pending())
    r = client.get(f"/api/v1/tasks/{tid}/result", headers=auth_headers)
    assert r.status_code == 409
    assert r.json()["detail"] == "task not finished"

# T40：推理失败时任务标 failed、error_msg 有值，服务不崩，可继续提交
def test_async_failure_marks_failed(client: TestClient, auth_headers, task_api, fake_model):
    fake_model.raises = RuntimeError("model exploded")
    tid = client.post(
        "/api/v1/inference/async",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    ).json()["task_id"]
    body = _wait_task(client, auth_headers, tid)
    assert body["status"] == "failed"
    assert "model exploded" in body["error"]
    # 服务未崩：恢复后仍可提交
    fake_model.raises = None
    tid2 = client.post(
        "/api/v1/inference/async",
        headers=auth_headers,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    ).json()["task_id"]
    assert _wait_task(client, auth_headers, tid2)["status"] == "succeeded"

# T35：IDOR——用户 B 查用户 A 的任务 → 404（不是 403）
def test_idor_other_user_task_404(client: TestClient, task_api):
    h_a = _auth_for(client, "alice")
    h_b = _auth_for(client, "bob")
    tid = client.post(
        "/api/v1/inference/async",
        headers=h_a,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    ).json()["task_id"]
    r = client.get(f"/api/v1/tasks/{tid}", headers=h_b)
    assert r.status_code == 404
    assert r.json()["detail"] == "task not found"

# T36：查不存在的任务 → 404
def test_task_not_found_404(client: TestClient, auth_headers, task_api):
    r = client.get(f"/api/v1/tasks/{uuid.uuid4()}", headers=auth_headers)
    assert r.status_code == 404
    assert r.json()["detail"] == "task not found"

# T37：列表仅返回当前用户的任务，按创建时间倒序
def test_list_tasks_only_own_and_desc(client: TestClient, task_api):
    h_a = _auth_for(client, "carol")
    h_b = _auth_for(client, "dave")
    created = []
    for _ in range(2):
        tid = client.post(
            "/api/v1/inference/async",
            headers=h_a,
            files={"file": ("x.png", _png_bytes(), "image/png")},
        ).json()["task_id"]
        created.append(tid)
        time.sleep(0.02)  # 拉开 created_at（微秒级），稳定倒序断言
    client.post(
        "/api/v1/inference/async",
        headers=h_b,
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    r = client.get("/api/v1/tasks", headers=h_a)
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == 2
    assert [t["task_id"] for t in body["tasks"]] == list(reversed(created))  # 最新在前
    # dave 的列表只有自己的 1 条
    assert client.get("/api/v1/tasks", headers=h_b).json()["total"] == 1

# T48：未带 token 调异步推理 → 401
def test_async_requires_auth(client: TestClient, task_api):
    r = client.post(
        "/api/v1/inference/async",
        files={"file": ("x.png", _png_bytes(), "image/png")},
    )
    assert r.status_code == 401
    assert r.json()["detail"] == "not authenticated"
