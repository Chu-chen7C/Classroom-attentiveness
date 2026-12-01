"""审计日志查询（教师查看本人相关操作）。"""
from flask import Blueprint, g, jsonify, request

from app.database import execute_query
from app.utils.auth import teacher_required

audit_bp = Blueprint('audit', __name__)


@audit_bp.route('', methods=['GET'])
@teacher_required
def list_audit_logs():
    try:
        limit = int(request.args.get('limit', 50))
    except (TypeError, ValueError):
        limit = 50
    limit = max(1, min(limit, 200))

    rows = execute_query(
        """SELECT TOP (?) id, action, actor_role, target_type, target_id, detail, ip, created_at
           FROM AuditLogs
           WHERE teacher_id = ?
           ORDER BY created_at DESC""",
        (limit, int(g.current_user['user_id'])),
    ) or []
    return jsonify([{
        'id': int(row['id']),
        'action': row['action'],
        'actorRole': row['actor_role'],
        'targetType': row['target_type'],
        'targetId': row['target_id'],
        'detail': row['detail'],
        'ip': row['ip'],
        'createdAt': row['created_at'].isoformat(timespec='seconds') if row['created_at'] else None,
    } for row in rows])
