"""公开访问（无需登录）：学生周报分享页数据。"""
from flask import Blueprint, jsonify

from app.services.report_share import build_public_report

public_bp = Blueprint('public', __name__)


@public_bp.route('/weekly-report/<token>', methods=['GET'])
def weekly_report(token: str):
    payload = build_public_report(token)
    if not payload:
        return jsonify({'error': '分享链接已失效或已被取消', 'code': 404}), 404
    return jsonify(payload)
