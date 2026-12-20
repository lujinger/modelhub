"""schemas 契约测试：锁定 03 字段校验规则 + password_hash 不泄露。"""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.schemas.user import UserCreate, UserOut

# ---- 合法输入 ----
def test_user_create_valid():
    u = UserCreate(username="alice_01", email="alice@example.com", password="Passw0rd!")
    assert u.username == "alice_01"

# ---- username 校验（03 契约：3~50，仅字母数字下划线）----
@pytest.mark.parametrize(
    "username",
    [
        "ab",          # 太短
        "a" * 51,       # 太长
        "bad name",    # 含空格
        "a@b",          # 含特殊字符
        "中文用户",      # 非 ASCII
    ],
)
def test_user_create_invalid_username(username):
    with pytest.raises(ValidationError):
        UserCreate(username=username, email="a@b.com", password="Passw0rd!")

# ---- email 校验 ----
@pytest.mark.parametrize("email", ["not-an-email", "@b.com", "a@", "a b@c.com"])
def test_user_create_invalid_email(email):
    with pytest.raises(ValidationError):
        UserCreate(username="alice", email=email, password="Passw0rd!")

# ---- password 校验（03 契约：8~128）----
@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_user_create_invalid_password(password):
    with pytest.raises(ValidationError):
        UserCreate(username="alice", email="a@b.com", password=password)

# ---- 敏感信息不泄露（T3 的 schema 层锁定）----
def test_user_out_excludes_password_hash():
    """即使调用方传入 password_hash，UserOut 也必须忽略且序列化结果不含该字段。"""
    out = UserOut(
        id=1,
        username="alice",
        email="alice@example.com",
        created_at=datetime(2026, 12, 20, tzinfo=timezone.utc),
        password_hash="SHOULD_NOT_LEAK",  # pydantic 默认 extra=ignore 会丢弃
    )
    data = out.model_dump()
    assert "password_hash" not in data
    assert "SHOULD_NOT_LEAK" not in str(data)