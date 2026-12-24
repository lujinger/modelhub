"""领域异常：与 HTTP 层解耦。

service 抛出 AppError 子类，main.py 的统一处理器再转为 {"detail": ...} 响应。
这样业务逻辑不依赖 FastAPI，可独立单测，且错误格式全项目一致（见 03 契约）。
"""

class AppError(Exception):
    """所有业务异常的基类。headers 供 429 等携带 Retry-After（06 §6.6）。"""

    status_code: int = 400
    headers: dict | None = None

    def __init__(self, detail: str, headers: dict | None = None):
        self.detail = detail
        self.headers = headers
        super().__init__(detail)

class DuplicateUsername(AppError):
    status_code = 409

class DuplicateEmail(AppError):
    status_code = 409

class InvalidCredentials(AppError):
    """用户名不存在 或 密码错误，统一用此异常——防止用户名枚举（见 03 契约）。"""

    status_code = 401

class AccountDisabled(AppError):
    status_code = 403

class NotAuthenticated(AppError):
    status_code = 401


class InvalidRefreshToken(AppError):
    """refresh token 无效/过期/已吊销/重放——统一用此异常，不区分原因防枚举（07 契约 D-027）。"""

    status_code = 401


class ModelNotFound(AppError):
    """模型不存在（name 未在注册表中），见 04 契约 §5.4。"""

    status_code = 404


class ModelUnavailable(AppError):
    """模型存在但权重缺失，不可激活，见 04 契约 §5.4。"""

    status_code = 409


class InvalidFile(AppError):
    """上传文件非法（类型/大小），见 05 契约 §6.1。"""

    status_code = 400


class InferenceUnavailable(AppError):
    """推理不可用（无激活模型/权重缺失/torch 缺失/加载失败），见 05 契约 §6.1。"""

    status_code = 503


class RateLimited(AppError):
    """触发限流，携带 Retry-After 头（D-021，06 §6.6）。"""

    status_code = 429

    def __init__(self, detail: str, retry_after: int = 60):
        super().__init__(detail, headers={"Retry-After": str(retry_after)})


class QuotaExceeded(AppError):
    """超出每日推理配额（D-022，06 §6.6）。"""

    status_code = 429


class TaskNotFound(AppError):
    """任务不存在 或 不属于当前用户，统一返 404——防止任务枚举（D-020）。"""

    status_code = 404


class TaskNotFinished(AppError):
    """下载结果时任务尚未成功完成，见 06 契约 §6.4。"""

    status_code = 409