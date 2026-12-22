"""推理路由：薄控制器，只做入口校验（文件类型/大小）与调用 service。

路径对齐 05 契约 §6，需 Bearer token：
  POST /api/v1/inference          200  同步推理（multipart 字段 file，可选 ?model=）
  GET  /api/v1/inference/status   200  模型加载状态（不触发加载）
"""
from fastapi import APIRouter, Depends, File, Query, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401  (保留导入习惯一致性)

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.deps import get_current_user, get_model_service
from src.models.user import User
from src.schemas.inference import InferenceOut, InferenceStatus
from src.services.model_service import ModelService

router = APIRouter()

_ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/tiff"}

@router.post("", response_model=InferenceOut)
async def infer(
    file: UploadFile = File(...),
    model: str | None = Query(default=None, description="覆盖激活模型，留空用当前 active"),
    _: User = Depends(get_current_user),
    service: ModelService = Depends(get_model_service),
):
    """同步推理：上传图像 → 当前激活模型分割 → base64 PNG 掩码。"""
    # 入口校验：类型 + 大小（业务无关，放控制器层）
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

    return await service.infer(image_bytes, model_name=model)

@router.get("/status", response_model=InferenceStatus)
async def inference_status(
    _: User = Depends(get_current_user),
    service: ModelService = Depends(get_model_service),
):
    """模型加载状态（只读，不触发加载），见 05 契约 §6.2。"""
    return service.status()
