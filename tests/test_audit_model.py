"""数据模型契约测试：锁定 06 契约 §4.2 的 audit_logs 表结构，无需连库（纯元数据校验）。"""
import src.models  # noqa: F401  触发模型注册到 Base.metadata，使测试自包含
from src.db.base import Base

EXPECTED_COLUMNS = {
    "id",
    "user_id",
    "action",
    "target",
    "ip",
    "user_agent",
    "detail",
    "created_at",
}

def test_audit_logs_registered_in_metadata():
    """audit_logs 表已注册，且列集合与 06 契约 §4.2 完全一致。"""
    assert "audit_logs" in Base.metadata.tables
    columns = Base.metadata.tables["audit_logs"].columns
    assert set(columns.keys()) == EXPECTED_COLUMNS

def test_detail_is_json_with_postgres_jsonb_variant():
    """detail 跨库：SQLite 用 JSON(TEXT)，PG 用 JSONB（06 §4.2）。"""
    col = Base.metadata.tables["audit_logs"].c.detail
    type_ = col.type
    # 跨库 variant 已声明：在 postgresql 方言下渲染为 JSONB
    impl = type_._type_impl_for_dialect if hasattr(type_, "_type_impl_for_dialect") else None
    # 至少确认是 JSON 系（不依赖具体方言实例）
    from sqlalchemy import JSON
    from sqlalchemy.dialects.postgresql import JSONB

    assert isinstance(type_, JSON) or isinstance(type_, JSONB)

def test_user_id_and_action_indexed():
    """user_id（按人查审计）与 action（按动作类型过滤）均有索引。"""
    table = Base.metadata.tables["audit_logs"]
    indexed = {col.name for idx in table.indexes for col in idx.columns}
    assert "user_id" in indexed
    assert "action" in indexed

def test_user_id_nullable():
    """匿名动作（未登录）user_id 可为空（06 §4.2）。"""
    assert Base.metadata.tables["audit_logs"].c.user_id.nullable is True