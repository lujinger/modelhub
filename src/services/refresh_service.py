"""Refresh token 业务（07 契约 D-024/D-025）。

批次 1 先实现 issue_refresh（签发 + 落库），让 login 能返回 refresh_token；
批次 2 补齐 rotate（轮换+重放检测+乐观锁并发）/ revoke / revoke_all。

纪律：DB 只存 sha256 哈希，返回给调用方的是明文 token（仅此一次）。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import get_settings
from src.core.security import generate_refresh_token, hash_token
from src.models.refresh_token import RefreshToken

async def issue_refresh(
    db: AsyncSession, user_id: int, *, ip: str | None = None, ua: str | None = None
) -> str:
    """签发一个 refresh token：生成明文 → 存哈希 → 落库 → 返回明文（仅此一次）。"""
    settings = get_settings()
    token = generate_refresh_token()
    expires_at = datetime.utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    db.add(
        RefreshToken(
            token_hash=hash_token(token),
            user_id=user_id,
            expires_at=expires_at,
            ip=ip,
            user_agent=(ua or "")[:255] or None,
        )
    )
    await db.commit()
    return token
