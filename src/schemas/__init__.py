"""schemas 聚合导出。"""
from src.schemas.inference import InferenceOut, InferenceStatus
from src.schemas.model import ModelActivateOut, ModelInfo, ModelListOut
from src.schemas.stats import DailyStat, StatsOut
from src.schemas.task import AsyncInferenceOut, TaskListOut, TaskOut
from src.schemas.user import Token, UserCreate, UserLogin, UserOut

__all__ = [
    "UserCreate",
    "UserLogin",
    "UserOut",
    "Token",
    "ModelInfo",
    "ModelListOut",
    "ModelActivateOut",
    "InferenceOut",
    "InferenceStatus",
    "StatsOut",
    "DailyStat",
    "TaskOut",
    "TaskListOut",
    "AsyncInferenceOut",
]