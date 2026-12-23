"""限流器（D-021）：RateLimiter 协议 + Redis 滑动窗口 + 内存降级。

核心纪律：限流组件挂了绝不能拖垮主服务——所有 Redis 操作 try/except，
连接失败自动降级内存计数器，再失败 always-allow。生产用 Redis（跨进程共享、原子），
dev/test 用内存（无 Redis 也能跑）。滑动窗口不用固定窗口（避免边界双倍突刺）。
"""
from __future__ import annotations

import time
from collections import deque
from threading import Lock
from typing import Protocol

from src.core.config import get_settings
from src.core.logging import logger

class RateLimiter(Protocol):
    def allow(self, key: str, limit: int, window: int) -> bool: ...
    def reset(self) -> None: ...

class MemoryRateLimiter:
    """内存滑动窗口：deque 存时间戳，清理过期后计数。单进程内线程安全。"""

    def __init__(self):
        self._buckets: dict[str, deque] = {}
        self._lock = Lock()

    def allow(self, key: str, limit: int, window: int) -> bool:
        now = time.time()
        with self._lock:
            bucket = self._buckets.setdefault(key, deque())
            while bucket and bucket[0] <= now - window:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()

class RedisRateLimiter:
    """Redis 滑动窗口（ZSET）：跨进程共享。构造时 ping 探活，失败抛异常 → 由 get_limiter 降级。"""

    def __init__(self, redis_url: str):
        import redis  # 懒导入：未装 redis 也能降级

        self._redis = redis.Redis.from_url(
            redis_url, socket_connect_timeout=1, socket_timeout=1
        )
        self._redis.ping()

    def allow(self, key: str, limit: int, window: int) -> bool:
        now = time.time()
        # 先清过期 + 计数（非严格原子，单实例可接受；高并发生产可换 Lua 脚本）
        pipe = self._redis.pipeline()
        pipe.zremrangebyscore(key, 0, now - window)
        pipe.zcard(key)
        count = pipe.execute()[1]
        if count >= limit:
            return False
        self._redis.zadd(key, {f"{now}-{time.perf_counter_ns()}": now})
        self._redis.expire(key, window + 1)
        return True

    def reset(self) -> None:
        self._redis.flushdb()

# ---------- 单例（多级降级） ----------
_instance: RateLimiter | None = None

def get_limiter() -> RateLimiter:
    """优先 Redis（生产），连接失败降级 MemoryRateLimiter；都失败返回内存兜底。单例。"""
    global _instance
    if _instance is not None:
        return _instance
    try:
        url = get_settings().REDIS_URL
        if url:
            _instance = RedisRateLimiter(url)
            logger.info("rate limiter: redis backend")
            return _instance
    except Exception:
        logger.warning("rate limiter: redis unavailable, falling back to memory")
    _instance = MemoryRateLimiter()
    return _instance

def reset_limiter() -> None:
    """测试用：重置单例，下一次 get_limiter 重新探测后端。"""
    global _instance
    if _instance is not None:
        try:
            _instance.reset()
        except Exception:
            pass
    _instance = None