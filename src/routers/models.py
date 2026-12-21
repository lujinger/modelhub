"""模型路由：薄控制器，只做参数接收与调用 registry，不含业务逻辑。

路径对齐 04 契约，全部接口需 Bearer token：
  GET  /api/v1/models                  200  模型清单
  GET  /api/v1/models/{name}           200  模型详情
  POST /api/v1/models/{name}/activate  200  切换激活模型
"""
from fastapi import APIRouter, Depends

from src.core.deps import get_current_user, get_registry
from src.models.user import User
from src.schemas.model import ModelActivateOut, ModelInfo, ModelListOut
from src.services.model_registry import ModelRegistry

router = APIRouter()

@router.get("", response_model=ModelListOut)
async def list_models(
    _: User = Depends(get_current_user),
    registry: ModelRegistry = Depends(get_registry),
):
    return {"active": registry.active_name(), "models": registry.list_models()}

@router.get("/{name}", response_model=ModelInfo)
async def get_model(
    name: str,
    _: User = Depends(get_current_user),
    registry: ModelRegistry = Depends(get_registry),
):
    return registry.get_model(name)

@router.post("/{name}/activate", response_model=ModelActivateOut)
async def activate_model(
    name: str,
    _: User = Depends(get_current_user),
    registry: ModelRegistry = Depends(get_registry),
):
    active = registry.activate(name)
    return {"active": active}