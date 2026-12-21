"""模型注册表输入输出契约（pydantic），对齐 04 契约 §4。"""
from pydantic import BaseModel

class ModelInfo(BaseModel):
    """单个模型元信息。name 是部署实例稳定键，architecture/task 是通用标识（D-010）。"""
    name: str
    display_name: str
    architecture: str
    task: str
    description: str
    is_active: bool
    available: bool
    params_m: float | None = None
    flops_g: float | None = None
    input_size: list[int]

class ModelListOut(BaseModel):
    """模型清单响应：active 指向当前激活模型 name，models 为全部模型。"""
    active: str | None
    models: list[ModelInfo]

class ModelActivateOut(BaseModel):
    """激活成功响应。"""
    active: str