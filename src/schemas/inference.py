"""推理接口输入输出契约（pydantic），对齐 05 契约 §5。"""
from pydantic import BaseModel

class InferenceOut(BaseModel):
    """推理成功响应：result 为 base64 编码的 PNG 分割掩码。"""
    model: str
    elapsed_ms: int
    input_size: list[int]
    result: str
    result_format: str = "png"

class InferenceStatus(BaseModel):
    """模型加载状态（/inference/status，05 契约 §6.2）。"""
    model: str | None
    loaded: bool
    available: bool