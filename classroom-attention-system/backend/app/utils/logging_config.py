"""统一日志配置：格式、级别、请求上下文。"""
from __future__ import annotations

import logging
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

    logging.getLogger('werkzeug').setLevel(logging.WARNING)
    logging.getLogger('engineio').setLevel(logging.WARNING)
    logging.getLogger('socketio').setLevel(logging.WARNING)

    logging.getLogger(app_name).debug('Logging initialized level=%s', level_name)
