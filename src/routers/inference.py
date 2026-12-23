"""推理路由：薄控制器，只做入口校验（文件类型/大小）与调用 service。

路径对齐 05 契约 §6，需 Bearer token：
  POST /api/v1/inference          200  同步推理（multipart 字段 file，可选 ?model=）
  GET  /api/v1/inference/status   200  模型加载状态（不触发加载）
"""
from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.deps import (
    check_quota,
    get_current_user,
    get_model_service,
    get_task_service,
    rate_limit_by_user,
)
from src.db.base import get_db
from src.models.user import User
from src.schemas.inference import InferenceOut, InferenceStatus
from src.schemas.task import AsyncInferenceOut
from src.services.audit_service import log_audit
from src.services.model_service import ModelService
from src.services.task_service import TaskService

router = APIRouter()

_ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/tiff"}


async def _read_valid_image(file: UploadFile) -> bytes:
    """同步/异步推理共用的入口校验：类型 + 大小 + 非空。业务无关，放控制器层。"""
    if file.content_type not in _ALLOWED_CONTENT_TYPES:
        raise exc.InvalidFile("invalid file type")
    max_size = get_settings().MAX_UPLOAD_SIZE
    if file.size is not None and file.size > max_size:
        raise exc.InvalidFile("file too large")
    image_bytes = await file.read()
    if len(image_bytes) > max_size:
        raise exc.InvalidFile("file too large")
    if not image_bytes:
        raise exc.InvalidFile("invalid file type")
    return image_bytes


@router.post("", response_model=InferenceOut)
async def infer(
    request: Request,
    file: UploadFile = File(...),
    model: str | None = Query(default=None, description="覆盖激活模型，留空用当前 active"),
    current_user: User = Depends(get_current_user),
    _: None = Depends(rate_limit_by_user),
    service: ModelService = Depends(get_model_service),
    db: AsyncSession = Depends(get_db),
):
    """同步推理：上传图像 → 当前激活模型分割 → base64 PNG 掩码（v0.3.0 行为保留，D-017）。
    叠加按用户限流（D-021）；配额仅异步，此处不查（同步不落任务表）。"""
    image_bytes = await _read_valid_image(file)
    result = await service.infer(image_bytes, model_name=model)
    await log_audit(
        db, "inference_submit", user_id=current_user.id, target=result.get("model"),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        detail={"mode": "sync"},
    )
    return result


@router.post("/async", response_model=AsyncInferenceOut, status_code=202)
async def infer_async(
    request: Request,
    file: UploadFile = File(...),
    model: str | None = Query(default=None, description="覆盖激活模型，留空用当前 active"),
    user: User = Depends(get_current_user),
    _: None = Depends(rate_limit_by_user),
    __: None = Depends(check_quota),
    task_service: TaskService = Depends(get_task_service),
    db: AsyncSession = Depends(get_db),
):
    """异步推理：提交任务立即返回 task_id（06 §6.1）。叠加限流+配额+审计。"""
    image_bytes = await _read_valid_image(file)
    out = await task_service.submit(db, user.id, image_bytes, model_name=model)
    await log_audit(
        db, "inference_submit", user_id=user.id, target=out.get("model", ""),
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        detail={"mode": "async", "task_id": out["task_id"]},
    )
    return out

@router.get("/status", response_model=InferenceStatus)
async def inference_status(
    _: User = Depends(get_current_user),
    service: ModelService = Depends(get_model_service),
):
    """模型加载状态（只读，不触发加载），见 05 契约 §6.2。"""
    return service.status()
