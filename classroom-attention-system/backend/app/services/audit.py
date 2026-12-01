"""统一审计日志：账号操作、报告导出、数据同意等。"""
import logging
from typing import Any, Optional

from flask import has_request_context, request

from app.database import execute_insert

logger = logging.getLogger(__name__)


def log_action(
    action: str,
    teacher_id: Optional[int] = None,
    actor_role: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Any = None,
    detail: Optional[str] = None,
) -> None:
    """写入审计日志；失败只记录告警，不影响主流程。"""
    try:
        ip = (request.remote_addr if has_request_context() else None) or None
        execute_insert(
            """INSERT INTO AuditLogs
                   (teacher_id, actor_role, action, target_type, target_id, detail, ip)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                int(teacher_id) if teacher_id is not None else None,
                (actor_role or '')[:20] or None,
                action[:100],
                (target_type or '')[:50] or None,
                (str(target_id)[:100] if target_id is not None else None),
                (detail or '')[:1000] or None,
                ip,
            ),
        )
    except Exception as exc:  # 审计失败不应阻断业务
        logger.warning('审计日志写入失败 action=%s: %s', action, exc)
