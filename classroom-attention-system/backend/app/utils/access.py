"""访问控制：按班级 / 学生 / 会话 / 建议的归属校验，防止越权（IDOR）。

教师只能访问自己班级的数据；学生只能访问自己所在班级的数据。
"""
from typing import Any, Dict, Optional

from app.database import execute_one
from app.utils.auth import decode_token, get_access_token_from_request


def current_user_from_request() -> Optional[Dict[str, Any]]:
    """不依赖 @token_required 的轻量解包，供 blueprint.before_request 使用。"""
    token = get_access_token_from_request()
    if not token:
        return None
    decoded = decode_token(token)
    if not decoded or 'error' in decoded:
        return None
    return decoded


def can_access_classroom(classroom_id: Any, user: Optional[Dict[str, Any]] = None) -> bool:
    user = user or current_user_from_request()
    if not user:
        return False
    try:
        classroom_id_int = int(classroom_id)
    except (TypeError, ValueError):
        return False

    row = execute_one('SELECT teacher_id FROM Classrooms WHERE id = ?', (classroom_id_int,))
    if not row:
        return False
    if user.get('role') == 'teacher':
        return int(row['teacher_id']) == int(user.get('user_id') or 0)

    return execute_one(
        'SELECT 1 AS ok FROM Students WHERE classroom_id = ? AND user_id = ?',
        (classroom_id_int, user.get('user_id')),
    ) is not None


def can_access_student(student_id: Any, user: Optional[Dict[str, Any]] = None) -> bool:
    user = user or current_user_from_request()
    try:
        student_id_int = int(student_id)
    except (TypeError, ValueError):
        return False
    row = execute_one('SELECT classroom_id FROM Students WHERE id = ?', (student_id_int,))
    return bool(row) and can_access_classroom(row['classroom_id'], user)


def can_access_session(session_id: Any, user: Optional[Dict[str, Any]] = None) -> bool:
    user = user or current_user_from_request()
    row = execute_one(
        'SELECT classroom_id FROM ClassSessions WHERE session_id = ?',
        (str(session_id),),
    )
    return bool(row) and can_access_classroom(row['classroom_id'], user)


def can_access_suggestion(suggestion_id: Any, user: Optional[Dict[str, Any]] = None) -> bool:
    user = user or current_user_from_request()
    try:
        suggestion_id_int = int(suggestion_id)
    except (TypeError, ValueError):
        return False
    row = execute_one(
        'SELECT classroom_id FROM InteractionSuggestions WHERE id = ?',
        (suggestion_id_int,),
    )
    return bool(row) and can_access_classroom(row['classroom_id'], user)
