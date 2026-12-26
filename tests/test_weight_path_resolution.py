"""权重路径可移植性测试（08 契约 D-030）：相对路径拼基目录、绝对路径原样、防穿越。"""
import os
import tempfile

from src.core.config import get_settings
from src.services.model_registry import get_registry


# T69：相对路径基于 MODEL_WEIGHTS_DIR 解析为绝对路径，且落在基目录内
def test_relative_path_resolves_under_base_dir(monkeypatch):
    with tempfile.TemporaryDirectory() as base:
        monkeypatch.setattr(get_settings(), "MODEL_WEIGHTS_DIR", base)
        reg = get_registry()
        resolved = reg._resolve_weight_path("outputs/unet_best.pth")
        assert os.path.isabs(resolved)
        assert resolved.startswith(os.path.realpath(base))


# T70：绝对路径原样解析（向后兼容：老配置写绝对路径不受影响）
def test_absolute_path_passthrough(monkeypatch):
    with tempfile.TemporaryDirectory() as base:
        monkeypatch.setattr(get_settings(), "MODEL_WEIGHTS_DIR", base)
        reg = get_registry()
        abs_p = os.path.join(base, "x.pth")
        assert reg._resolve_weight_path(abs_p) == os.path.normpath(abs_p)


# T71：路径穿越不逃逸基目录：返回相对原样（必不存在 → 不可用），不加载任意文件
def test_traversal_does_not_escape_base(monkeypatch):
    with tempfile.TemporaryDirectory() as base:
        monkeypatch.setattr(get_settings(), "MODEL_WEIGHTS_DIR", base)
        reg = get_registry()
        resolved = reg._resolve_weight_path("../../etc/passwd")
        assert not os.path.isabs(resolved)  # 不返回基目录外的绝对路径
