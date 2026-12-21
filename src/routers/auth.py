"""认证路由：薄控制器，只做参数接收与调用 service，不含业务逻辑。

路径对齐 03 契约：
  POST /api/v1/auth/register   201
  POST /api/v1/auth/login      200
  GET  /api/v1/auth/me         200  需 Bearer token
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.deps import get_current_user
from src.db.base import get_db
from src.models.user import User
from src.schemas.user import Token, UserCreate, UserLogin, UserOut
from src.services import auth_service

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
async def register(user_in: UserCreate, db: AsyncSession = Depends(get_db)):
    """注册：免认证。响应体由 UserOut 保证不含 password_hash（T3 锁定）。"""
    user = await auth_service.register(db, user_in)
    return user

@router.post("/login", response_model=Token)
async def login(
    creds: tuple[str, str] = Depends(_login_credentials),
    db: AsyncSession = Depends(get_db),
):
    """登录：免认证。同时接受 JSON body（03 契约）与 form-encoded（Swagger UI 授权）。
    用户名不存在与密码错误抛同一异常，防枚举（T7 锁定）。"""
    username, password = creds
    user = await auth_service.authenticate(db, username, password)
    return auth_service.issue_token(user)

@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)):
    """获取当前用户：需 Bearer token。"""
    return current_user