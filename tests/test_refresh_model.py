"""数据模型契约测试：锁定 07 契约 §4 的 refresh_tokens 表结构，无需连库（纯元数据校验）。"""
import src.models  # noqa: F401  触发模型注册到 Base.metadata，使测试自包含
from src.db.base import Base

EXPECTED_COLUMNS = {
    "id",
    "token_hash",
    "user_id",
    "expires_at",
    "revoked_at",
    "created_at",
    "ip",
    "user_agent",
}

def test_refresh_tokens_registered_in_metadata():
    """refresh_tokens 表已注册，且列集合与 07 契约 §4 完全一致。"""
    assert "refresh_tokens" in Base.metadata.tables
    columns = Base.metadata.tables["refresh_tokens"].columns
    assert set(columns.keys()) == EXPECTED_COLUMNS

def test_token_hash_is_unique_and_length_64():
    """token_hash 唯一索引（查 token）+ 长度 64 = sha256 十六进制（07 契约 D-024）。"""
    col = Base.metadata.tables["refresh_tokens"].c.token_hash
    assert col.unique is True
    assert col.type.length == 64
    assert col.nullable is False

def test_user_id_is_foreign_key_to_users_and_indexed():
    """user_id 外键到 users.id + 单列索引（登出/全量吊销按用户查）。"""
    fks = Base.metadata.tables["refresh_tokens"].c.user_id.foreign_keys
    assert any(fk.column.table.name == "users" and fk.column.name == "id" for fk in fks)
    indexes = Base.metadata.tables["refresh_tokens"].indexes
    indexed_cols = {c.name for idx in indexes for c in idx.columns}
    assert "user_id" in indexed_cols

def test_expires_at_indexed():
    """expires_at 有索引（顺手清理过期行、过期判断走索引）。"""
    indexes = Base.metadata.tables["refresh_tokens"].indexes
    indexed_cols = {c.name for idx in indexes for c in idx.columns}
    assert "expires_at" in indexed_cols

def test_revoked_at_nullable():
    """revoked_at 可为空：null=active，非 null=已作废（07 契约 §4）。"""
    assert Base.metadata.tables["refresh_tokens"].c.revoked_at.nullable is True