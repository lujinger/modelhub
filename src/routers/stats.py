"""统计路由：薄控制器，对齐 08 契约 §4。GET /api/v1/stats 需 Bearer token。"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.deps import get_current_user
from src.db.base import get_db
from src.models.user import User
from src.schemas.stats import StatsOut
from src.services.stats_service import get_stats

router = APIRouter()

@router.get("", response_model=StatsOut)
async def stats(
    _: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """运营统计聚合：复用 users / inference_tasks，不新建表（D-032）。"""
    return await get_stats(db)