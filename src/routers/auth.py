"""认证路由：薄控制器，只做参数接收与调用 service，不含业务逻辑。

路径对齐 03 契约：
  POST /api/v1/auth/register   201
  POST /api/v1/auth/login      200
  GET  /api/v1/auth/me         200  需 Bearer token
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core import exceptions as exc
from src.core.config import get_settings
from src.core.deps import get_current_user, rate_limit_by_ip
from src.db.base import get_db
from src.models.user import User
from src.schemas.user import (
    LogoutRequest,
    RefreshRequest,
    RefreshResponse,
    Token,
    UserCreate,
    UserLogin,
    UserOut,
)
from src.services import auth_service, refresh_service
from src.services.audit_service import log_audit

router = APIRouter()


async def _login_credentials(request: Request):
    """从请求提取用户名密码：兼容 JSON body（03 契约）与 form-encoded（Swagger UI 授权）。

    关键：不在路由参数声明 Body()，否则 FastAPI 会强制把请求体当 JSON 解析，
    导致 Swagger UI 发来的 form-encoded 授权请求在校验阶段被拦成 422，
    根本到不了本依赖。这里按 content-type 手动分流，两条路径都能通。
    """
    ctype = request.headers.get("content-type", "")
    if "application/x-www-form-urlencoded" in ctype:
        form = await request.form()
        username = form.get("username")
        password = form.get("password")
    else:
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(status_code=422, detail="invalid request body")
        if not isinstance(body, dict):
            raise HTTPException(status_code=422, detail="invalid request body")
        username = body.get("username")
        password = body.get("password")

    # 复用 UserLogin 做字段校验（缺失/类型错 → 422），保持与 JSON 契约一致的校验行为
    try:
        validated = UserLogin(username=username, password=password)
    except ValidationError as e:
        raise HTTPException(status_code=422, detail=e.errors())
    return (validated.username, validated.password)


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(
    request: Request,
    user_in: UserCreate,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(rate_limit_by_ip),
):
    """注册：免认证，按 IP 限流。响应体由 UserOut 保证不含 password_hash（T3 锁定）。"""
    user = await auth_service.register(db, user_in)
    await log_audit(
        db, "register", user_id=user.id, target=user.username,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )
    return user

@router.post("/login", response_model=Token)
async def login(
    request: Request,
    creds: tuple[str, str] = Depends(_login_credentials),
    db: AsyncSession = Depends(get_db),
    _: None = Depends(rate_limit_by_ip),
):
    """登录：免认证，按 IP 限流防暴力破解。成功与失败都记审计（T44），防枚举仍统一异常。"""
    username, _password = creds
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    try:
        user = await auth_service.authenticate(db, username, _password)
    except Exception:
        # 失败也留痕：撞库迹象可在审计中追溯（不泄露是否存在，detail 只含 success=False）
        await log_audit(db, "login", target=username, ip=ip, user_agent=ua,
                        detail={"success": False})
        raise
    await log_audit(db, "login", user_id=user.id, target=username, ip=ip, user_agent=ua,
                    detail={"success": True})
    token_data = auth_service.issue_token(user)
    token_data["refresh_token"] = await refresh_service.issue_refresh(
        db, user.id, ip=ip, ua=ua
    )
    return token_data

@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)):
    """获取当前用户：需 Bearer token。"""
    return current_user


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(
    request: Request,
    body: RefreshRequest,
    db: AsyncSession = Depends(get_db),
    _: None = Depends(rate_limit_by_ip),
):
    """用 refresh token 换新 token 对（轮换，D-025）。免认证、按 IP 限流防爆破（T59）。
    失败统一 401 不区分原因（D-027）；重放检测在内层触发全量吊销+审计，对外不暴露。"""
    ip = request.client.host if request.client else None
    ua = request.headers.get("user-agent")
    try:
        access, refresh_tok = await refresh_service.rotate(
            db, body.refresh_token, ip=ip, ua=ua
        )
    except exc.InvalidRefreshToken:
        # 失败留痕：detail 只含 success=False，不泄露具体原因（防枚举）
        await log_audit(
            db, "refresh", ip=ip, user_agent=ua, detail={"success": False}
        )
        raise
    return {
        "access_token": access,
        "token_type": "bearer",
        "expires_in": get_settings().ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        "refresh_token": refresh_tok,
    }


@router.post("/logout")
async def logout(
    body: LogoutRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """单设备登出：吊销指定 refresh token（D-028）。无效/越权统一 401 防枚举。"""
    await refresh_service.revoke(db, body.refresh_token, user_id=current_user.id)
    await log_audit(db, "logout", user_id=current_user.id, detail={"success": True})
    return {"detail": "logged out"}


@router.post("/logout-all")
async def logout_all(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """全设备登出：吊销该用户全部 active refresh token（D-028）。"""
    n = await refresh_service.revoke_all(db, current_user.id)
    await log_audit(db, "logout_all", user_id=current_user.id, detail={"revoked": n})
    return {"detail": "all sessions logged out"}