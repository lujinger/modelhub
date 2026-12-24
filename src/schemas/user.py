"""用户相关输入输出契约（pydantic），对齐 03 API 契约。

铁律：schemas 只做数据形状与校验，不含业务逻辑；
UserOut 不定义 password_hash 字段——从源头杜绝敏感信息泄露（T3 测试锁定）。
"""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

# 03 契约：username 3~50 字符，仅字母、数字、下划线
_USERNAME_PATTERN = r"^[A-Za-z0-9_]+$"

class UserCreate(BaseModel):
    """注册请求体。"""
    username: str = Field(min_length=3, max_length=50, pattern=_USERNAME_PATTERN)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)

class UserLogin(BaseModel):
    """登录请求体。"""
    username: str
    password: str

class UserOut(BaseModel):
    """用户信息响应：注册成功 / /me 返回，绝不包含 password_hash。"""
    model_config = ConfigDict(from_attributes=True)  # 可从 ORM 实例构造

    id: int
    username: str
    email: EmailStr
    created_at: datetime

class Token(BaseModel):
    """登录成功响应（v0.4.1 起含 refresh_token；新增字段为向后兼容增量，D-006）。"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str


class RefreshRequest(BaseModel):
    """刷新请求：用 refresh token 换新 token 对。"""
    refresh_token: str


class RefreshResponse(BaseModel):
    """刷新成功响应：轮换后的新 access + 新 refresh。"""
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    refresh_token: str


class LogoutRequest(BaseModel):
    """单设备登出请求：吊销指定 refresh token。"""
    refresh_token: str