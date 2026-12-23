"""审计服务（D-023）：结构化写 audit_logs，与运行时日志解耦。

纪律：
- 审计失败绝不影响主请求（try/except 兜底 + logger.exception）
- 不记录敏感字段——调用方只传 action/target/detail 摘要，不传密码/token 原文
- 匿名动作 user_id=None
"""
from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.logging import logger
from src.models.audit import AuditLog

async def log_audit(
    db: AsyncSession,
    action: str,
    *,
    user_id: int | None = None,
    target: str | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
    detail: dict | None = None,
) -> None:
    """写一条审计记录。任何异常只记日志、回滚，绝不抛出（审计不能拖垮主链路）。"""
    try:
        db.add(
            AuditLog(
                user_id=user_id,
                action=action,
                target=target,
                ip=ip,
                user_agent=(user_agent or "")[:255] or None,
                detail=detail,
            )
        )
        await db.commit()
    except Exception:
        logger.exception("audit log write failed")
        await db.rollback()