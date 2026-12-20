"""pytest 全局夹具：提供 FastAPI TestClient。"""
import pytest
from fastapi.testclient import TestClient

from main import app

@pytest.fixture()
def client():
    """带应用生命周期的测试客户端（触发 startup/shutdown 事件）。"""
    with TestClient(app) as c:
        yield c