"""routers 聚合导出：在 main.py 统一挂载。"""
from src.routers.auth import router as auth_router
from src.routers.inference import router as inference_router
from src.routers.models import router as models_router
from src.routers.stats import router as stats_router
from src.routers.tasks import router as tasks_router

__all__ = ["auth_router", "models_router", "inference_router", "tasks_router", "stats_router"]