"""认证业务逻辑：注册查重、登录验密（防枚举）、解析当前用户。

业务逻辑集中于此，routers 只做参数校验与调用（薄控制器）。
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import exceptions as exc
from src.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from src.models.user import User
from src.schemas.user import UserCreate

async def get_user_by_username(db: AsyncSession, username: str) -> User | None:
    result = await db.execute(select(User).where(User.username == username))
    return result.scalar_one_or_none()

async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    result = await db.execute(select(User).where(User.email == email))
    return result.scalar_one_or_none()

async def register(db: AsyncSession, user_in: UserCreate) -> User:
    """注册：先查重（username / email 各自 409），再哈希密码入库。"""
    if await get_user_by_username(db, user_in.username):
        raise exc.DuplicateUsername("username already taken")
    if await get_user_by_email(db, user_in.email):
        raise exc.DuplicateEmail("email already registered")

    user = User(
        username=user_in.username,
        email=user_in.email,
        password_hash=hash_password(user_in.password),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user

async def authenticate(db: AsyncSession, username: str, password: str) -> User:
    """登录验密。安全点：用户不存在 与 密码错误 抛同一个异常，不区分（防枚举）。"""
    user = await get_user_by_username(db, username)
    if user is None or not verify_password(password, user.password_hash):
        raise exc.InvalidCredentials("invalid credentials")
    if not user.is_active:
        raise exc.AccountDisabled("account disabled")
    return user

async def get_current_user(db: AsyncSession, token: str) -> User:
    """从 token 解析当前用户；无效/过期/用户不存在或被禁 → NotAuthenticated。"""
    payload = decode_access_token(token)
    if not payload or "sub" not in payload:
        raise exc.NotAuthenticated("not authenticated")
    try:
        user_id = int(payload["sub"])
    except (TypeError, ValueError):
        raise exc.NotAuthenticated("not authenticated")

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise exc.NotAuthenticated("not authenticated")
    return user

def issue_token(user: User) -> dict:
    """签发登录响应所需的 token 信息（对齐 03 契约：access_token / token_type / expires_in）。"""
    from src.core.config import get_settings

    settings = get_settings()
    return {
        "access_token": create_access_token(user.id),
        "token_type": "bearer",
        "expires_in": settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    }