"""安全模块：密码哈希（bcrypt）与 JWT 签发/校验，对齐 02/03 契约。

选型说明：直接使用 bcrypt 库而非 passlib。passlib 1.7.4 已停止维护，且与
bcrypt>=4.1 不兼容（运行时访问已被移除的 bcrypt.__about__ 会抛 AttributeError），
现代项目直接用 bcrypt 更稳健。
"""
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
from jose import JWTError, jwt

from src.core.config import get_settings

settings = get_settings()

def hash_password(password: str) -> str:
    """返回 bcrypt 哈希串；每次调用含随机 salt，同一明文两次哈希不同。"""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")

def verify_password(password: str, hashed: str) -> bool:
    """校验明文是否匹配哈希；恒定时间比较，异常返回 False 而非抛出。"""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False

def create_access_token(subject: str | int, expires_minutes: int | None = None) -> str:
    """签发 JWT。subject 通常为用户 id；过期时间默认取配置（60 分钟，见 03 契约）。"""
    minutes = (
        expires_minutes
        if expires_minutes is not None
        else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    )
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "sub": str(subject),
        "iat": now,
        "exp": now + timedelta(minutes=minutes),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)

def decode_access_token(token: str) -> dict[str, Any] | None:
    """解码并校验 JWT；无效/过期/篡改返回 None，不抛异常（调用方据此判断未认证）。"""
    try:
        return jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
    except JWTError:
        return None

# ---------- refresh token（opaque + 存哈希，07 契约 D-024） ----------
import hashlib
import secrets


def generate_refresh_token() -> str:
    """生成不透明随机串（43 字符，URL 安全），熵 ~256bit，防猜测。"""
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """token → sha256 十六进制（64 字符）。DB 只存哈希，泄露库 ≠ 泄露 token。"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()