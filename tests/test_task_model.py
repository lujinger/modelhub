"""数据模型契约测试：锁定 06 契约 §4.1 的 inference_tasks 表结构，无需连库（纯元数据校验）。"""
import src.models  # noqa: F401  触发模型注册到 Base.metadata，使测试自包含
from src.db.base import Base

EXPECTED_COLUMNS = {
    "id",
    "user_id",
    "model_name",
    "status",
    "input_path",
    "result_path",
    "error_msg",
    "elapsed_ms",
    "created_at",
    "started_at",
    "finished_at",
}

def test_inference_tasks_registered_in_metadata():
    """inference_tasks 表已注册，且列集合与 06 契约 §4.1 完全一致。"""
    assert "inference_tasks" in Base.metadata.tables
    columns = Base.metadata.tables["inference_tasks"].columns
    assert set(columns.keys()) == EXPECTED_COLUMNS

def test_task_id_is_uuid_string_primary_key():
    """task_id 用 String(36) UUID 作主键并对外暴露，防枚举（06 评审点 7）。"""
    table = Base.metadata.tables["inference_tasks"]
    assert table.c.id.primary_key is True
    # 长度 36 = UUID 带连字符；不是自增整数
    assert table.c.id.type.length == 36

def test_user_id_is_foreign_key_to_users():
    """user_id 外键到 users.id，保证任务归属可追溯。"""
    fks = Base.metadata.tables["inference_tasks"].c.user_id.foreign_keys
    assert any(fk.column.table.name == "users" and fk.column.name == "id" for fk in fks)

def test_status_and_user_id_indexed():
    """status（启动扫描悬挂任务）与 user_id 单列均有索引。"""
    table = Base.metadata.tables["inference_tasks"]
    indexed = {col.name for idx in table.indexes for col in idx.columns}
    assert "status" in indexed
    assert "user_id" in indexed

def test_composite_index_user_created():
    """(user_id, created_at) 复合索引存在，支撑配额统计与任务列表（06 §4.1）。"""
    indexes = Base.metadata.tables["inference_tasks"].indexes
    col_sets = {tuple(sorted(c.name for c in idx.columns)) for idx in indexes}
    assert ("created_at", "user_id") in col_sets