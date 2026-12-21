"""安全模块契约测试：覆盖 03 契约承诺与测试矩阵 T11。"""
from src.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

# T11：密码以 bcrypt 哈希存储，非明文
def test_password_is_bcrypt_hashed():
    hashed = hash_password("Passw0rd!")
    assert hashed != "Passw0rd!"
    assert hashed.startswith("$2")  # bcrypt 哈希前缀（$2a$ / $2b$）
    # 同一明文两次哈希不同（含随机 salt）
    assert hash_password("Passw0rd!") != hashed

def test_verify_password_correct_and_wrong():
    hashed = hash_password("Passw0rd!")
    assert verify_password("Passw0rd!", hashed) is True
    assert verify_password("wrong", hashed) is False
    assert verify_password("", hashed) is False

def test_access_token_roundtrip():
    token = create_access_token(subject=42)
    payload = decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == "42"

def test_decode_invalid_token_returns_none():
    assert decode_access_token("not-a-real-jwt") is None
    assert decode_access_token("") is None

def test_decode_tampered_token_returns_none():
    token = create_access_token(subject=42)
    # 篡改签名段，应校验失败
    tampered = token[:-3] + "abc"
    assert decode_access_token(tampered) is None

def test_expired_token_returns_none():
    token = create_access_token(subject=42, expires_minutes=-1)
    assert decode_access_token(token) is None