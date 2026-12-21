"""数据模型契约测试：锁定 02 数据模型契约的 users 表结构，无需连库（纯元数据校验）。"""
import src.models  # noqa: F401  触发模型注册到 Base.metadata，使测试自包含
from src.db.base import Base

EXPECTED_COLUMNS = {
    "id",
    "username",
    "email",
    "password_hash",
    "is_active",
    "is_superuser",
    "created_at",
    "updated_at",
}

def test_users_table_registered_in_metadata():
    """users 表已注册，且列集合与 02 契约完全一致。"""
    assert "users" in Base.metadata.tables
    columns = Base.metadata.tables["users"].columns
    assert set(columns.keys()) == EXPECTED_COLUMNS

def test_username_and_email_are_unique():
    """契约：username / email 全局唯一（唯一约束即索引）。"""
    table = Base.metadata.tables["users"]
    assert table.c.username.unique is True
    assert table.c.email.unique is True

def test_password_hash_is_a_stored_column():
    """password_hash 是存储字段（事实源）；是否泄露由 schemas 层 + T3 测试锁定。"""
    assert "password_hash" in Base.metadata.tables["users"].columns