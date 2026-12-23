"""任务路由：薄控制器，对齐 06 契约 §6.2~6.4。全部需 Bearer token，IDOR 防护在 service 层。"""
from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.deps import get_current_user, get_db, get_task_service
from src.models.user import User
from src.schemas.task import TaskListOut, TaskOut
from src.services.task_service import TaskService

router = APIRouter()

@router.get("", response_model=TaskListOut)
async def list_tasks(
    limit: int = Query(20, ge=1, le=100, description="返回最近 N 条"),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    service: TaskService = Depends(get_task_service),
):
    """列出当前用户的任务（按创建时间倒序），SQL 层过滤 user_id，仅返回本人任务。"""
    return await service.list_tasks(db, user.id, limit)

@router.get("/{task_id}", response_model=TaskOut)
async def get_task(
    task_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    service: TaskService = Depends(get_task_service),
):
    """查单个任务；越权或不存在统一 404（D-020）。"""
    return await service.get_task(db, task_id, user.id)

@router.get("/{task_id}/result")
async def get_result(
    task_id: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    service: TaskService = Depends(get_task_service),
):
    """下载任务结果图（PNG）；未完成 409，越权/不存在 404。"""
    data = await service.get_result(db, task_id, user.id)
    return Response(
        content=data,
        media_type="image/png",
        headers={"Content-Disposition": f'attachment; filename="{task_id}.png"'},
    )
