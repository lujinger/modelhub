"""认证路由：薄控制器，只做参数接收与调用 service，不含业务逻辑。

路径对齐 03 契约：
  POST /api/v1/auth/register   201
  POST /api/v1/auth/login      200
  GET  /api/v1/auth/me         200  需 Bearer token
"""
from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.deps import get_current_user
from src.db.base import get_db
from src.models.user import User
from src.schemas.user import Token, UserCreate, UserLogin, UserOut
from src.services import auth_service

router = APIRouter()

@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(user_in: UserCreate, db: AsyncSession = Depends(get_db)):
    """注册：免认证。响应体由 UserOut 保证不含 password_hash（T3 锁定）。"""
    user = await auth_service.register(db, user_in)
    return user

@router.post("/login", response_model=Token)
async def login(user_in: UserLogin, db: AsyncSession = Depends(get_db)):
    """登录：免认证。用户名不存在与密码错误抛同一异常，防枚举（T7 锁定）。"""
    user = await auth_service.authenticate(db, user_in.username, user_in.password)
    return auth_service.issue_token(user)

@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)):
    """获取当前用户：需 Bearer token。"""
    return current_user