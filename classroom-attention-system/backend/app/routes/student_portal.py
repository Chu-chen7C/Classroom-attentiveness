"""学生端自助接口：只返回当前登录学生本人的数据。"""
from datetime import date
from io import BytesIO

from flask import Blueprint, g, jsonify, request, send_file

from app.services import student_portal as portal
from app.services.weekly_card import build_weekly_card_png
from app.utils.auth import token_required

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
