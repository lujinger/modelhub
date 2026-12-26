"""应用配置管理：基于 pydantic-settings，支持 .env 与多环境隔离。"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=True,
    )

    # 应用
    APP_NAME: str = "modelhub"
    APP_VERSION: str = "v0.5.0"
    APP_ENV: str = "dev"  # dev / test / prod
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # 数据库（本地默认 SQLite，生产通过环境变量切 PostgreSQL，见 D-002）
    DATABASE_URL: str = "sqlite+aiosqlite:///./dev.db"

    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"

    # 认证
    JWT_SECRET: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7        # refresh token 有效期（07 契约 D-024）

    # 文件存储
    STORAGE_ROOT: str = "./storage"

    # 模型服务
    DEFAULT_MODEL: str = "baseline"
    MODEL_REGISTRY_PATH: str = "./configs/models.yaml"
    MAX_UPLOAD_SIZE: int = 10 * 1024 * 1024  # 推理上传文件上限 10MB（05 契约 §6.1）
    # 权重基目录（D-030）：models.yaml 中的相对 weight_path 据此解析；
    # 绝对路径原样用（向后兼容）。本地默认指向训练资产目录，容器通过环境变量覆盖为 /models。
    MODEL_WEIGHTS_DIR: str | None = "E:\\retina_segmentation_app"

    # v0.4.0 异步与安全治理（06 契约）
    RATE_LIMIT_ENABLED: bool = True          # 限流总开关（测试可关）
    RATE_LIMIT_PER_MINUTE: int = 20          # 每用户每分钟推理请求上限（06 D-021）
    DEFAULT_DAILY_QUOTA: int = 100           # 每用户每日推理次数上限（06 D-022）
    TASK_WORKER_THREADS: int = 4             # InProcessTaskBackend 线程池大小（06 D-016）

    # 部署（08 契约 D-033）：容器启动是否自动跑迁移；单实例默认开，生产多实例关
    RUN_MIGRATIONS_ON_STARTUP: bool = True

    @property
    def is_production(self) -> bool:
        return self.APP_ENV == "prod"

@lru_cache
def get_settings() -> Settings:
    """单例配置：进程内只读取一次 .env，避免重复 IO。"""
    return Settings()
