"""auth_service 业务逻辑测试：覆盖 T4 / T5 / T7 / T8 及注册、token 解析。"""
import pytest

from src.core import exceptions as exc
from src.core.security import create_access_token, hash_password
from src.models.user import User
from src.schemas.user import UserCreate
from src.services import auth_service

# ---- 注册 ----
@pytest.mark.asyncio
async def test_register_creates_user_with_hashed_password(db_session):
    user = await auth_service.register(
        db_session, UserCreate(username="alice", email="alice@example.com", password="Passw0rd!")
    )
    assert user.id is not None
    assert user.password_hash.startswith("$2")  # bcrypt 哈希，非明文
    assert user.password_hash != "Passw0rd!"

# T4：重复 username 注册 → 409
@pytest.mark.asyncio
async def test_register_duplicate_username_409(db_session):
    await auth_service.register(
        db_session, UserCreate(username="alice", email="a@example.com", password="Passw0rd!")
    )
    with pytest.raises(exc.DuplicateUsername):
        await auth_service.register(
            db_session, UserCreate(username="alice", email="b@example.com", password="Passw0rd!")
        )

# T5：重复 email 注册 → 409
@pytest.mark.asyncio
async def test_register_duplicate_email_409(db_session):
    await auth_service.register(
        db_session, UserCreate(username="alice", email="a@example.com", password="Passw0rd!")
    )
    with pytest.raises(exc.DuplicateEmail):
        await auth_service.register(
            db_session, UserCreate(username="bob", email="a@example.com", password="Passw0rd!")
        )

# ---- 登录防枚举（T7）----
@pytest.mark.asyncio
async def test_login_nonexistent_and_wrong_password_same_error(db_session):
    """用户名不存在 与 密码错误 必须抛同一个异常（防用户名枚举）。"""
    await auth_service.register(
        db_session, UserCreate(username="alice", email="a@example.com", password="Passw0rd!")
    )
    with pytest.raises(exc.InvalidCredentials):
        await auth_service.authenticate(db_session, "nobody", "whatever")
    with pytest.raises(exc.InvalidCredentials):
        await auth_service.authenticate(db_session, "alice", "wrong-pass")

@pytest.mark.asyncio
async def test_login_success_returns_user(db_session):
    await auth_service.register(
        db_session, UserCreate(username="alice", email="a@example.com", password="Passw0rd!")
    )
    user = await auth_service.authenticate(db_session, "alice", "Passw0rd!")
    assert user.username == "alice"

# T8：被禁用账号登录 → 403
@pytest.mark.asyncio
async def test_login_disabled_account_403(db_session):
    await auth_service.register(
        db_session, UserCreate(username="alice", email="a@example.com", password="Passw0rd!")
    )
    user = await auth_service.get_user_by_username(db_session, "alice")
    user.is_active = False
    await db_session.commit()
    with pytest.raises(exc.AccountDisabled):
        await auth_service.authenticate(db_session, "alice", "Passw0rd!")

# ---- 当前用户解析 ----
@pytest.mark.asyncio
async def test_get_current_user_valid_token(db_session):
    user = await auth_service.register(
        db_session, UserCreate(username="alice", email="a@example.com", password="Passw0rd!")
    )
    token = create_access_token(user.id)
    found = await auth_service.get_current_user(db_session, token)
    assert found.id == user.id

@pytest.mark.asyncio
async def test_get_current_user_invalid_token_401(db_session):
    with pytest.raises(exc.NotAuthenticated):
        await auth_service.get_current_user(db_session, "garbage-token")

@pytest.mark.asyncio
async def test_get_current_user_token_for_nonexistent_user_401(db_session):
    token = create_access_token(999999)  # 不存在的用户 id
    with pytest.raises(exc.NotAuthenticated):
        await auth_service.get_current_user(db_session, token)