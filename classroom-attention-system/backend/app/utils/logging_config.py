"""统一日志配置：格式、级别、请求上下文。"""
from __future__ import annotations

import logging
import logging.handlers
import os
import sys
import uuid
from typing import Optional

_REQUEST_ID: Optional[str] = None


class RequestIdFilter(logging.Filter):
    """在日志记录中注入 request_id。"""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = _REQUEST_ID or '-'
        return True


def set_request_id(request_id: Optional[str] = None) -> str:
    global _REQUEST_ID
    _REQUEST_ID = request_id or str(uuid.uuid4())[:8]
    return _REQUEST_ID


def clear_request_id() -> None:
    global _REQUEST_ID
    _REQUEST_ID = None


def setup_logging(app_name: str = 'classroom-attention') -> None:
    """初始化根 logger，避免重复 handler。"""
    level_name = os.getenv('LOG_LEVEL', 'INFO').upper()
    level = getattr(logging, level_name, logging.INFO)

    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level)
        return

    fmt = os.getenv(
        'LOG_FORMAT',
        '%(asctime)s [%(levelname)s] %(name)s [req=%(request_id)s] %(message)s',
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter(fmt))
    handler.addFilter(RequestIdFilter())

    root.setLevel(level)
    root.addHandler(handler)

    # 文件日志按天轮转，保留 14 天（可用 LOG_FILE=false 关闭）
    log_file = os.getenv('LOG_FILE', 'logs/app.log')
    if log_file and log_file.lower() not in ('0', 'false', 'off'):
        try:
            log_dir = os.path.dirname(os.path.abspath(log_file))
            if log_dir:
                os.makedirs(log_dir, exist_ok=True)
            file_handler = logging.handlers.TimedRotatingFileHandler(
                log_file, when='midnight', backupCount=14, encoding='utf-8'
            )
            file_handler.setFormatter(logging.Formatter(fmt))
            file_handler.addFilter(RequestIdFilter())
            root.addHandler(file_handler)
        except OSError as exc:
            root.warning('文件日志初始化失败，仅使用控制台输出: %s', exc)

    logging.getLogger('werkzeug').setLevel(logging.WARNING)
    logging.getLogger('engineio').setLevel(logging.WARNING)
    logging.getLogger('socketio').setLevel(logging.WARNING)

    logging.getLogger(app_name).debug('Logging initialized level=%s', level_name)
