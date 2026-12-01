"""学生周报分享：令牌生成、过期校验与公开页脱敏数据。"""
import secrets
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from app.database import execute_insert, execute_one, execute_update
from app.services import student_portal as portal

SHARE_DAYS = 7


def _mask_name(name: str) -> str:
    value = (name or '').strip()
    if not value:
        return '同学'
    return f'{value[0]}同学'


def create_share(student: Dict[str, Any]) -> Dict[str, Any]:
    """为当前学生创建一条 7 天有效的分享。"""
    token = secrets.token_urlsafe(24)
    expires_at = datetime.now() + timedelta(days=SHARE_DAYS)
    execute_insert(
        """INSERT INTO ReportShares (token, student_id, classroom_id, expires_at)
           VALUES (?, ?, ?, ?)""",
        (token, int(student['id']), int(student['classroom_id']), expires_at),
    )
    return {
        'token': token,
        'path': f'/share/report/{token}',
        'expiresAt': expires_at.isoformat(timespec='seconds'),
        'days': SHARE_DAYS,
    }


def revoke_share(student: Dict[str, Any], token: str) -> bool:
    row = execute_one(
        'SELECT id, student_id, revoked_at FROM ReportShares WHERE token = ?',
        (token,),
    )
    if not row or int(row['student_id']) != int(student['id']):
        return False
    execute_update(
        'UPDATE ReportShares SET revoked_at = GETDATE() WHERE id = ?',
        (int(row['id']),),
    )
    return True


def share_status(student: Dict[str, Any], token: str) -> Optional[Dict[str, Any]]:
    """返回分享状态（访问次数/有效期/是否已撤销），用于分享弹窗刷新。"""
    row = execute_one(
        """SELECT token, view_count, expires_at, revoked_at
           FROM ReportShares WHERE token = ? AND student_id = ?""",
        (token, int(student['id'])),
    )
    if not row:
        return None
    expired = bool(row['expires_at'] and row['expires_at'] < datetime.now())
    return {
        'token': row['token'],
        'viewCount': int(row['view_count'] or 0),
        'expiresAt': row['expires_at'].isoformat(timespec='seconds') if row['expires_at'] else None,
        'revoked': row['revoked_at'] is not None,
        'expired': expired,
        'active': row['revoked_at'] is None and not expired,
    }


def _load_share(token: str) -> Optional[Dict[str, Any]]:
    row = execute_one(
        """SELECT rs.id, rs.student_id, rs.classroom_id, rs.expires_at, rs.revoked_at, rs.view_count,
                  s.real_name, c.name AS classroom_name
           FROM ReportShares rs
           JOIN Students s ON s.id = rs.student_id
           JOIN Classrooms c ON c.id = rs.classroom_id
           WHERE rs.token = ?""",
        (token,),
    )
    if not row:
        return None
    if row['revoked_at'] is not None:
        return None
    if row['expires_at'] and row['expires_at'] < datetime.now():
        return None
    execute_update('UPDATE ReportShares SET view_count = view_count + 1 WHERE id = ?', (int(row['id']),))
    return row


def build_public_report(token: str) -> Optional[Dict[str, Any]]:
    """公开页数据：只含脱敏姓名、班级与聚合指标，不含学号与明细。"""
    share = _load_share(token)
    if not share:
        return None

    student = {
        'id': int(share['student_id']),
        'classroom_id': int(share['classroom_id']),
        'real_name': share['real_name'],
        'student_number': '',
        'classroom_name': share['classroom_name'],
    }
    daily = portal.daily_focus(student, 7)
    growth = portal.weekly_growth(student, 2)
    interactions = portal.interaction_summary(student, limit=50)

    total_minutes = sum(int(item['minutes'] or 0) for item in daily)
    delta = int(growth.get('deltaMinutes') or 0)
    if total_minutes <= 0:
        suggestion = '本周没有识别到课堂数据。'
    elif delta > 0:
        suggestion = f'本周比上周多专注了 {delta} 分钟，保持现在的节奏。'
    elif delta < 0:
        suggestion = f'本周专注时长比上周少了 {abs(delta)} 分钟，可以在课前稍微活动一下。'
    else:
        suggestion = '本周状态比较稳定，继续保持。'

    return {
        'displayName': _mask_name(share['real_name']),
        'classroomName': share['classroom_name'],
        'range': f"{daily[0]['label']} 至 {daily[-1]['label']}" if daily else '',
        'stats': {
            'focusMinutes': total_minutes,
            'interactions': interactions.get('answered') or 0,
            'accuracy': interactions.get('accuracy') or 0,
            'streakDays': growth.get('streakDays') or 0,
        },
        'daily': daily,
        'suggestion': suggestion,
        'expiresAt': share['expires_at'].isoformat(timespec='seconds') if share['expires_at'] else None,
        'viewCount': int(share['view_count'] or 0) + 1,
        'privacyNote': '本页仅展示脱敏后的课堂周报，不含学号、人脸图像或其他同学数据。',
    }
