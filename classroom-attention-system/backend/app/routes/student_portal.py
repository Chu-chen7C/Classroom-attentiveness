"""学生端自助接口：只返回当前登录学生本人的数据。"""
from flask import Blueprint, g, jsonify, request

from app.services import student_portal as portal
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
