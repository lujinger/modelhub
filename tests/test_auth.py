"""auth 接口 HTTP 级契约测试：覆盖 03 契约测试矩阵 T3 ~ T10。"""
from fastapi.testclient import TestClient

from src.core.security import create_access_token, hash_password
from src.models.user import User
from src.services import auth_service
from src.schemas.user import UserCreate

def _register(client: TestClient, username="alice", email="alice@example.com", password="Passw0rd!"):
    return client.post(
        "/api/v1/auth/register",
        json={"username": username, "email": email, "password": password},
    )

# T3：注册成功响应不包含 password_hash
def test_register_response_excludes_password_hash(client: TestClient):
    resp = _register(client)
    assert resp.status_code == 201
    body = resp.json()
    assert body["username"] == "alice"
    assert "password_hash" not in body
    assert "password" not in body

# T4：重复 username 注册 → 409
def test_register_duplicate_username_409(client: TestClient):
    _register(client, username="alice", email="a@example.com")
    resp = _register(client, username="alice", email="b@example.com")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "username already taken"

# T5：重复 email 注册 → 409
def test_register_duplicate_email_409(client: TestClient):
    _register(client, username="alice", email="a@example.com")
    resp = _register(client, username="bob", email="a@example.com")
    assert resp.status_code == 409
    assert resp.json()["detail"] == "email already registered"

# 参数校验失败 → 422
def test_register_invalid_payload_422(client: TestClient):
    resp = client.post(
        "/api/v1/auth/register",
        json={"username": "ab", "email": "bad", "password": "short"},
    )
    assert resp.status_code == 422

# T6：登录成功返回 access_token
def test_login_returns_token(client: TestClient):
    _register(client)
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "alice", "password": "Passw0rd!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 3600
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 0

# 回归：Swagger UI OAuth2 授权走 form-encoded，必须也能登录成功（不复发 Authorize 422）
def test_login_via_form_encoded_returns_token(client: TestClient):
    _register(client)
    resp = client.post(
        "/api/v1/auth/login",
        data={"username": "alice", "password": "Passw0rd!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert isinstance(body["access_token"], str) and len(body["access_token"]) > 0

# T7：错误密码返回 401 且不泄露用户是否存在
def test_login_wrong_password_401_no_enumeration(client: TestClient):
    _register(client)
    # 密码错误
    resp = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "wrong"}
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "invalid credentials"
    # 用户不存在 → 同样的状态码和文案，无法区分
    resp2 = client.post(
        "/api/v1/auth/login", json={"username": "ghost", "password": "whatever"}
    )
    assert resp2.status_code == resp.status_code
    assert resp2.json()["detail"] == resp.json()["detail"]

# T8：被禁用账号登录 → 403
def test_login_disabled_account_403(client: TestClient, db_session):
    _register(client)
    import asyncio

    async def _disable():
        u = await auth_service.get_user_by_username(db_session, "alice")
        u.is_active = False
        await db_session.commit()

    asyncio.get_event_loop().run_until_complete(_disable())

    resp = client.post(
        "/api/v1/auth/login", json={"username": "alice", "password": "Passw0rd!"}
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "account disabled"

# T9：/me 携带有效 token 返回用户信息
def test_me_with_valid_token(client: TestClient, db_session):
    _register(client)
    import asyncio

    async def _get_token():
        u = await auth_service.get_user_by_username(db_session, "alice")
        return create_access_token(u.id)

    token = asyncio.get_event_loop().run_until_complete(_get_token())
    resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["username"] == "alice"
    assert "password_hash" not in body

# T10：/me 未携带 token → 401
def test_me_without_token_401(client: TestClient):
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "not authenticated"

# T10 扩展：/me 携带无效 token → 401
def test_me_with_invalid_token_401(client: TestClient):
    resp = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer garbage"})
    assert resp.status_code == 401