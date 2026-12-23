"""存储契约测试：LocalStorage 路径隔离与路径穿越防护，覆盖 06 契约 T49/T50。"""
import pytest

from src.core.storage import LocalStorage

def test_storage_save_load_roundtrip_and_path_isolation(tmp_path):
    """T49：save 后 load 内容一致；不同 user 的文件物理隔离在各自目录。"""
    s = LocalStorage(str(tmp_path))
    rel_a = s.save(1, "11111111-1111-1111-1111-111111111111", b"img-a", ".png")
    rel_b = s.save(2, "22222222-2222-2222-2222-222222222222", b"img-b", ".png")
    assert rel_a == "1/11111111-1111-1111-1111-111111111111.png"
    assert s.load(rel_a) == b"img-a"
    assert s.load(rel_b) == b"img-b"
    assert (tmp_path / "1").is_dir()
    assert (tmp_path / "2").is_dir()

def test_storage_rejects_invalid_task_id_path_traversal(tmp_path):
    """T50：非法 task_id（含路径穿越字符）在 save 时被拒绝。"""
    s = LocalStorage(str(tmp_path))
    for bad in ["../evil", "..\\evil", "1/2", "not-a-uuid", "", "x" * 40]:
        with pytest.raises(ValueError):
            s.save(1, bad, b"x", ".png")

def test_storage_load_rejects_traversal(tmp_path):
    """load 时传入带 ../ 的相对路径也被拦截（不依赖 task_id 校验）。"""
    s = LocalStorage(str(tmp_path))
    with pytest.raises((ValueError, FileNotFoundError)):
        s.load("../etc/passwd")
