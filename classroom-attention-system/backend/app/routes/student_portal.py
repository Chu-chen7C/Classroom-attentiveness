"""学生端自助接口：只返回当前登录学生本人的数据。"""
from datetime import date
from io import BytesIO

from flask import Blueprint, g, jsonify, request, send_file

from app.database import execute_one, execute_update
from app.services import student_portal as portal
from app.services import report_share
from app.services.audit import log_action
from app.services.weekly_card import build_weekly_card_png
from app.utils.auth import hash_password, token_required, verify_password

student_portal_bp = Blueprint('student_portal', __name__)


def _require_student():
    user = getattr(g, 'current_user', None) or {}
    if user.get('role') != 'student':
        return None, (jsonify({'error': '仅学生账号可访问', 'code': 403}), 403)
    student = portal.resolve_student(int(user.get('user_id') or 0))
    if not student:
        return None, (jsonify({'error': '未找到学生档案，请联系教师绑定', 'code': 404}), 404)
    return student, None


@student_portal_bp.route('/overview', methods=['GET'])
@token_required
def overview():
    student, error = _require_student()
    if error:
        return error
    return jsonify(portal.overview(student))


@student_portal_bp.route('/sessions', methods=['GET'])
@token_required
def sessions():
    student, error = _require_student()
    if error:
        return error
    days = request.args.get('days', 365, type=int)
    limit = request.args.get('limit', 20, type=int)
    return jsonify(portal.list_sessions(student, days=days or 365, limit=limit or 20))


@student_portal_bp.route('/sessions/<session_id>', methods=['GET'])
@token_required
def session_detail(session_id: str):
    student, error = _require_student()
    if error:
        return error
    detail = portal.session_detail(student, session_id)
    if not detail:
        return jsonify({'error': '课堂记录不存在或不属于你', 'code': 404}), 404
    return jsonify(detail)


@student_portal_bp.route('/growth', methods=['GET'])
@token_required
def growth():
    student, error = _require_student()
    if error:
        return error
    weeks = request.args.get('weeks', 12, type=int)
    return jsonify(portal.weekly_growth(student, weeks=weeks or 12))


@student_portal_bp.route('/consent', methods=['GET'])
@token_required
def get_consent():
    student, error = _require_student()
    if error:
        return error
    return jsonify({
        'granted': student.get('consent_at') is not None,
        'grantedAt': student['consent_at'].isoformat(timespec='seconds') if student.get('consent_at') else None,
        'version': student.get('consent_version'),
        'notice': '课堂摄像头仅用于生成专注度统计，不保存原始图像；数据仅本人与任课教师可见。',
    })


@student_portal_bp.route('/consent', methods=['POST'])
@token_required
def grant_consent():
    student, error = _require_student()
    if error:
        return error
    data = request.get_json(silent=True) or {}
    if not data.get('agreed'):
        return jsonify({'error': '需要确认同意后才能记录', 'code': 400}), 400

    execute_update(
        "UPDATE Students SET consent_at = GETDATE(), consent_version = 'v1' WHERE id = ?",
        (int(student['id']),),
    )
    classroom = execute_one('SELECT teacher_id FROM Classrooms WHERE id = ?', (int(student['classroom_id']),))
    log_action(
        'consent.grant',
        teacher_id=int(classroom['teacher_id']) if classroom and classroom.get('teacher_id') else None,
        actor_role='student',
        target_type='student',
        target_id=student['id'],
        detail='version=v1',
    )
    return jsonify({'message': '已记录你的同意', 'version': 'v1'})


@student_portal_bp.route('/password', methods=['POST'])
@token_required
def change_password():
    data = request.get_json(silent=True) or {}
    old_password = data.get('oldPassword') or ''
    new_password = data.get('newPassword') or ''
    if len(new_password) < 8:
        return jsonify({'error': '新密码长度至少 8 位', 'code': 400}), 400
    if len(new_password) > 64:
        return jsonify({'error': '密码过长', 'code': 400}), 400

    user = execute_one(
        'SELECT id, username, password_hash FROM Users WHERE id = ?',
        (int(g.current_user['user_id']),),
    )
    if not user or not verify_password(old_password, user['password_hash']):
        return jsonify({'error': '旧密码不正确', 'code': 401}), 401

    execute_update(
        'UPDATE Users SET password_hash = ?, must_change_password = 0 WHERE id = ?',
        (hash_password(new_password), int(user['id'])),
    )
    log_action('password.change', actor_role='student', target_type='user', target_id=user['username'])
    return jsonify({'message': '密码已更新'})


@student_portal_bp.route('/interactions', methods=['GET'])
@token_required
def interactions():
    student, error = _require_student()
    if error:
        return error
    limit = request.args.get('limit', 30, type=int)
    return jsonify(portal.interaction_summary(student, limit=limit or 30))


@student_portal_bp.route('/weekly-card', methods=['GET'])
@token_required
def weekly_card():
    """生成「我的课堂周报」PNG，可保存/分享。"""
    student, error = _require_student()
    if error:
        return error

    daily = portal.daily_focus(student, 7)
    growth = portal.weekly_growth(student, weeks=2)
    interactions = portal.interaction_summary(student, limit=50)

    total_minutes = sum(int(item['minutes'] or 0) for item in daily)
    delta = int(growth.get('deltaMinutes') or 0)
    if total_minutes <= 0:
        suggestion = '这周还没有识别到你的课堂数据，先看看座位是否被遮挡、人脸是否已录入。'
    elif delta > 0:
        suggestion = f'这周比上周多专注了 {delta} 分钟，保持现在的节奏。'
    elif delta < 0:
        suggestion = f'这周专注时长比上周少了 {abs(delta)} 分钟，可以在课前稍微活动一下。'
    else:
        suggestion = '本周状态比较稳定，继续保持；看趋势比看单次分数更有意义。'

    payload = {
        'student': {
            'name': student['real_name'],
            'number': student['student_number'],
            'classroomName': student['classroom_name'],
        },
        'range': f"{daily[0]['label']} 至 {daily[-1]['label']}" if daily else '',
        'stats': {
            'focusMinutes': total_minutes,
            'interactions': interactions.get('answered') or 0,
            'accuracy': interactions.get('accuracy') or 0,
            'streakDays': growth.get('streakDays') or 0,
        },
        'daily': daily,
        'suggestion': suggestion,
    }
    content = build_weekly_card_png(payload)
    return send_file(
        BytesIO(content),
        mimetype='image/png',
        as_attachment=True,
        download_name=f'课堂周报_{date.today().isoformat()}.png',
    )


@student_portal_bp.route('/weekly-reports', methods=['GET'])
@token_required
def weekly_reports():
    student, error = _require_student()
    if error:
        return error
    weeks = request.args.get('weeks', 8, type=int)
    return jsonify(portal.weekly_reports(student, weeks or 8))


@student_portal_bp.route('/weekly-reports/<week_start>', methods=['GET'])
@token_required
def weekly_report_detail(week_start: str):
    student, error = _require_student()
    if error:
        return error
    detail = portal.weekly_report_detail(student, week_start)
    if not detail:
        return jsonify({'error': '周报不存在或日期格式错误', 'code': 404}), 404
    return jsonify(detail)


@student_portal_bp.route('/weekly-card/share', methods=['POST'])
@token_required
def create_weekly_share():
    """生成 7 天有效的周报分享链接（公开页仅展示脱敏数据）。"""
    student, error = _require_student()
    if error:
        return error
    share = report_share.create_share(student)
    log_action(
        'report.share.create',
        actor_role='student',
        target_type='student',
        target_id=student['id'],
        detail=f"token={share['token'][:8]}",
    )
    return jsonify(share), 201


@student_portal_bp.route('/weekly-card/share/<token>', methods=['GET'])
@token_required
def get_weekly_share(token: str):
    student, error = _require_student()
    if error:
        return error
    status = report_share.share_status(student, token)
    if not status:
        return jsonify({'error': '分享不存在', 'code': 404}), 404
    return jsonify(status)


@student_portal_bp.route('/weekly-card/share/<token>', methods=['DELETE'])
@token_required
def revoke_weekly_share(token: str):
    student, error = _require_student()
    if error:
        return error
    if not report_share.revoke_share(student, token):
        return jsonify({'error': '分享不存在或已失效', 'code': 404}), 404
    log_action(
        'report.share.revoke',
        actor_role='student',
        target_type='student',
        target_id=student['id'],
        detail=f'token={token[:8]}',
    )
    return jsonify({'message': '已停止分享'})
