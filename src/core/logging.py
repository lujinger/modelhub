"""结构化日志：loguru，生产环境输出 JSON，开发环境人类可读。"""
import sys

from loguru import logger

def setup_logging(level: str = "INFO", json_logs: bool = False) -> None:
    logger.remove()  # 清除默认 handler

    if json_logs:
        # 生产：JSON 结构化日志，便于采集到 ELK / Loki
        logger.add(sys.stdout, level=level, serialize=True, enqueue=True)
    else:
        # 开发：彩色可读日志
        logger.add(
            sys.stdout,
            level=level,
            enqueue=True,
            format=(
                "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
                "<level>{level: <8}</level> | "
                "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> - "
                "<level>{message}</level>"
            ),
        )

    # 本地文件日志：轮转 + 保留，便于排查
    logger.add(
        "logs/app.log",
        level=level,
        rotation="10 MB",
        retention="7 days",
        encoding="utf-8",
        enqueue=True,
    )

__all__ = ["logger", "setup_logging"]
