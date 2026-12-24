"""Refresh token 业务（07 契约 D-024/D-025）。

批次 1 先实现 issue_refresh（签发 + 落库），让 login 能返回 refresh_token；
批次 2 补齐 rotate（轮换+重放检测+乐观锁并发）/ revoke / revoke_all。

纪律：DB 只存 sha256 哈希，返回给调用方的是明文 token（仅此一次）。
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.security import create_access_token, generate_refresh_token, hash_token
from src.models.refresh_token import RefreshToken
from src.models.user import User
from src.services.audit_service import log_audit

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


async def rotate(
    db: AsyncSession, refresh_token: str, *, ip: str | None = None, ua: str | None = None
) -> tuple[str, str]:
    """轮换：用旧 refresh token 换新 access + 新 refresh（D-025）。

    返回 (new_access_token, new_refresh_token)。失败统一抛 InvalidRefreshToken（不区分原因，D-027）。

    并发控制（评审点 3）：条件 UPDATE 只更新 revoked_at IS NULL 的行，检查 rowcount——
      rowcount=1 → 我抢到轮换权；rowcount=0 → 被并发请求抢先 → 401（前端重试）。
    跨 SQLite/PG 行为一致，不用 FOR UPDATE（SQLite 不支持）。

    重放检测：SELECT 时若 revoked_at 已非空 → 正常客户端绝不会用已作废 token，判定重放 →
      吊销该用户全部 token + 记安全审计，但对外仍抛 InvalidRefreshToken（不暴露检测到重放）。
    """
    row = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token))
        )
    ).scalar_one_or_none()

    if row is None or row.expires_at < datetime.utcnow():
        raise exc.InvalidRefreshToken("invalid refresh token")
    if row.revoked_at is not None:
        # 重放安全事件：对内强响应（全量吊销 + 审计），对外平静（同一 401，D-027）
        await log_audit(
            db, "refresh_reuse", user_id=row.user_id, ip=ip, user_agent=ua,
            detail={"reason": "reused_revoked_token"},
        )
        await revoke_all(db, row.user_id)
        raise exc.InvalidRefreshToken("invalid refresh token")

    # 乐观锁：只有一个并发请求能把这行从 active 改成 revoked
    result = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.id == row.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.utcnow())
    )
    await db.commit()
    if (result.rowcount or 0) == 0:
        # 被并发请求抢先轮换 → 401，前端用新返回的 token 重试
        raise exc.InvalidRefreshToken("invalid refresh token")

    user = await db.get(User, row.user_id)
    if user is None:
        raise exc.InvalidRefreshToken("invalid refresh token")

    new_refresh = await issue_refresh(db, user.id, ip=ip, ua=ua)
    await log_audit(
        db, "refresh", user_id=user.id, ip=ip, user_agent=ua, detail={"success": True}
    )
    return create_access_token(user.id), new_refresh


async def revoke(
    db: AsyncSession, refresh_token: str, *, user_id: int | None = None
) -> None:
    """吊销指定 refresh token（单设备登出，D-028）。无效/越权统一抛 InvalidRefreshToken 防枚举。"""
    row = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == hash_token(refresh_token))
        )
    ).scalar_one_or_none()
    if row is None or row.revoked_at is not None:
        raise exc.InvalidRefreshToken("invalid refresh token")
    if user_id is not None and row.user_id != user_id:
        # 防越权吊销他人 token：对外不区分，统一 401
        raise exc.InvalidRefreshToken("invalid refresh token")
    await db.execute(
        update(RefreshToken).where(RefreshToken.id == row.id).values(revoked_at=datetime.utcnow())
    )
    await db.commit()


async def revoke_all(db: AsyncSession, user_id: int) -> int:
    """吊销该用户全部 active refresh token（全设备登出/重放响应，D-028），返回吊销行数。"""
    result = await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.utcnow())
    )
    await db.commit()
    return result.rowcount or 0
