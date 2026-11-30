from flask import Blueprint, request, jsonify, g
from datetime import datetime
from app.database import execute_query, execute_one, execute_insert, execute_update
from app.utils.auth import token_required, teacher_required
from app.services.suggestion_service import generate_suggestions, evaluate_suggestion_effect
from app.services.suggestion_effect import evaluate_pending_suggestions
from app.services.ai_suggestion_service import (
    ai_suggestions_enabled,
    generate_ai_suggestions,
    should_refresh_ai_suggestions,
    mark_ai_generated,
)
from app.config import Config
from app.utils.access import (
    can_access_classroom,
    can_access_suggestion,
    current_user_from_request,
)

suggestion_bp = Blueprint('suggestion', __name__)


@suggestion_bp.before_request
def _guard_suggestion_scope():
    """越权保护：教师只能访问自己班级的建议（IDOR 防护）。"""
    if request.method == 'OPTIONS':
        return None
    user = current_user_from_request()
    if not user:
        return None
    view_args = request.view_args or {}
    payload = {}
    if request.method in ('POST', 'PUT', 'PATCH'):
        payload = request.get_json(silent=True) or {}

    suggestion_id = view_args.get('suggestion_id')
    if suggestion_id is not None and not can_access_suggestion(suggestion_id, user):
        return jsonify({'error': '无权访问该建议', 'code': 403}), 403

    classroom_id = request.args.get('classroomId')
    if classroom_id is None:
        classroom_id = payload.get('classroomId')
    if classroom_id is not None and not can_access_classroom(classroom_id, user):
        return jsonify({'error': '无权访问该班级数据', 'code': 403}), 403
    return None

_PRIORITY_UI_MAP = {
    'P0': 'high',
    'P1': 'high',
    'P2': 'medium',
    'P3': 'low',
}


def _priority_to_ui(priority: str) -> str:
    return _PRIORITY_UI_MAP.get((priority or '').upper(), 'medium')


def _serialize_suggestion_row(s: dict) -> dict:
    return {
        'id': str(s['id']),
        'sessionId': s['session_id'],
        'classroomId': str(s['classroom_id']),
        'type': s['suggestion_type'],
        'title': s['title'],
        'description': s['description'],
        'durationMinutes': s['duration_minutes'],
        'materials': s['materials'],
        'priority': _priority_to_ui(s['priority']),
        'priorityCode': s['priority'],
        'status': s['status'],
        'triggerCondition': s['trigger_condition'],
        'beforeAttentionRate': float(s['before_attention_rate']) if s['before_attention_rate'] else None,
        'afterAttentionRate': float(s['after_attention_rate']) if s['after_attention_rate'] else None,
        'effectDelta': (
            round(float(s['after_attention_rate']) - float(s['before_attention_rate']), 2)
            if s['after_attention_rate'] is not None and s['before_attention_rate'] is not None
            else None
        ),
        'effect': s['effect'],
        'createdAt': _fmt(s['created_at']),
        'executedAt': _fmt(s['executed_at']),
        'source': 'ai' if (s.get('trigger_condition') or '').startswith('[AI]') else 'rules',
    }


def _dismiss_pending_for_classroom(classroom_id: int) -> None:
    # 被新一轮建议替换掉的旧建议标记为 expired（而非 dismissed），
    # 便于区分「系统轮换」与「教师主动忽略」
    execute_update(
        """UPDATE InteractionSuggestions
           SET status = 'expired'
           WHERE classroom_id = ? AND status = 'pending'""",
        (classroom_id,),
    )


def _save_suggestions(classroom_id, session_id, stats, suggestions, *, ai_tag: bool = False):
    saved_ids = []
    for sug in suggestions:
        # 降噪：30 分钟内不重复推送同名建议（含刚刚轮换掉的 pending/expired）
        duplicate = execute_one(
            """SELECT TOP 1 id FROM InteractionSuggestions
               WHERE classroom_id = ? AND title = ?
                 AND status IN ('pending', 'expired', 'dismissed')
                 AND created_at >= DATEADD(minute, -30, GETDATE())""",
            (int(classroom_id), sug['title']),
        )
        if duplicate:
            continue

        trigger = sug.get('triggerCondition') or ''
        if ai_tag and not trigger.startswith('[AI]'):
            trigger = f'[AI] {trigger}'
        sug_id = execute_insert(
            """INSERT INTO InteractionSuggestions
               (session_id, classroom_id, suggestion_type, title, description,
                duration_minutes, materials, trigger_condition, priority, status,
                before_attention_rate)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (
                session_id,
                int(classroom_id) if classroom_id else None,
                sug['type'],
                sug['title'],
                sug['description'],
                sug['durationMinutes'],
                sug.get('materials', ''),
                trigger,
                sug['priority'],
                stats.get('avgScore', 0),
            ),
        )
        saved_ids.append(str(sug_id))
        sug['id'] = str(sug_id)
        sug['priority'] = _priority_to_ui(sug['priority'])
    return saved_ids


@suggestion_bp.route('', methods=['GET'])
@token_required
def list_suggestions():
    try:
        classroom_id = request.args.get('classroomId')
        session_id = request.args.get('sessionId')
        status_filter = request.args.get('status')

        # 惰性回收：已执行且到期（10 分钟）的建议，读取时自动评估效果
        try:
            evaluate_pending_suggestions(int(classroom_id) if classroom_id else None)
        except Exception:
            pass

        conditions = []
        params = []

        if classroom_id:
            conditions.append("sug.classroom_id = ?")
            params.append(int(classroom_id))
        if session_id:
            conditions.append("sug.session_id = ?")
            params.append(session_id)
        if status_filter:
            conditions.append("sug.status = ?")
            params.append(status_filter)

        # 仅返回 AI 生成的建议（trigger_condition 以 [AI] 标记）
        conditions.append("sug.trigger_condition LIKE '[[]AI]%'")

        where_clause = " AND ".join(conditions) if conditions else "1=1"

        suggestions = execute_query(
            f"""SELECT sug.* FROM InteractionSuggestions sug
                WHERE {where_clause}
                ORDER BY sug.created_at DESC""",
            tuple(params),
        )

        return jsonify([_serialize_suggestion_row(s) for s in suggestions or []])
    except Exception as e:
        return jsonify({'error': f'获取建议列表失败: {str(e)}', 'code': 500}), 500


@suggestion_bp.route('/generate', methods=['POST'])
@teacher_required
def generate():
    data = request.get_json() or {}
    classroom_id = data.get('classroomId')
    session_id = data.get('sessionId')
    force = bool(data.get('force', False))
    use_ai = data.get('useAi', True)

    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400

    classroom_id_int = int(classroom_id)

    if use_ai:
        if not force and not should_refresh_ai_suggestions(classroom_id_int, force=False):
            existing = execute_query(
                """SELECT sug.* FROM InteractionSuggestions sug
                   WHERE sug.classroom_id = ? AND sug.status = 'pending'
                     AND sug.trigger_condition LIKE '[[]AI]%'
                   ORDER BY sug.created_at DESC""",
                (classroom_id_int,),
            )
            if existing:
                return jsonify({
                    'suggestions': [_serialize_suggestion_row(s) for s in existing],
                    'count': len(existing),
                    'source': 'ai',
                    'skipped': True,
                    'refreshIntervalMinutes': int(getattr(Config, 'AI_SUGGESTION_INTERVAL_MINUTES', 5)),
                    'message': '距上次 AI 生成未满刷新间隔，返回当前待处理建议',
                })

        ai_result = generate_ai_suggestions(classroom_id_int, force=force)
        if ai_result.get('skipped'):
            existing = execute_query(
                """SELECT sug.* FROM InteractionSuggestions sug
                   WHERE sug.classroom_id = ? AND sug.status = 'pending'
                     AND sug.trigger_condition LIKE '[[]AI]%'
                   ORDER BY sug.created_at DESC""",
                (classroom_id_int,),
            )
            return jsonify({
                'suggestions': [_serialize_suggestion_row(s) for s in existing or []],
                'count': len(existing or []),
                'source': 'ai',
                'skipped': True,
                'refreshIntervalMinutes': int(getattr(Config, 'AI_SUGGESTION_INTERVAL_MINUTES', 5)),
            })

        suggestions = ai_result.get('suggestions') or []
        stats = ai_result.get('contextSummary') or {}
        source = ai_result.get('source', 'ai')

        if suggestions:
            _dismiss_pending_for_classroom(classroom_id_int)
            mark_ai_generated(classroom_id_int)
            saved_ids = _save_suggestions(
                classroom_id_int,
                session_id,
                stats,
                suggestions,
                ai_tag=(source == 'ai'),
            )
        elif force:
            _dismiss_pending_for_classroom(classroom_id_int)
            saved_ids = []
        else:
            saved_ids = []

        return jsonify({
            'suggestions': suggestions,
            'savedIds': saved_ids,
            'count': len(suggestions),
            'source': source,
            'model': ai_result.get('model'),
            'generatedAt': ai_result.get('generatedAt'),
            'contextSummary': stats,
            'message': ai_result.get('message'),
            'refreshIntervalMinutes': int(getattr(Config, 'AI_SUGGESTION_INTERVAL_MINUTES', 5)),
        })

    stats = data.get('stats')
    if not stats:
        from app.routes.attention import _get_classroom_summary
        stats = _get_classroom_summary(classroom_id_int)
    else:
        stats = dict(stats)

    suggestions = generate_suggestions(stats)
    if suggestions:
        _dismiss_pending_for_classroom(classroom_id_int)
        saved_ids = _save_suggestions(classroom_id_int, session_id, stats, suggestions, ai_tag=False)
    else:
        saved_ids = []

    return jsonify({
        'suggestions': suggestions,
        'savedIds': saved_ids,
        'count': len(suggestions),
        'source': 'rules',
        'refreshIntervalMinutes': int(getattr(Config, 'AI_SUGGESTION_INTERVAL_MINUTES', 5)),
    })


@suggestion_bp.route('/<int:suggestion_id>/execute', methods=['POST'])
@teacher_required
def execute_suggestion(suggestion_id):
    suggestion = execute_one(
        "SELECT * FROM InteractionSuggestions WHERE id = ?",
        (suggestion_id,),
    )
    if not suggestion:
        return jsonify({'error': '建议不存在', 'code': 404}), 404
    if suggestion['status'] != 'pending':
        return jsonify({'error': '该建议已执行或已关闭', 'code': 409}), 409

    execute_update(
        """UPDATE InteractionSuggestions
           SET status = 'executed', executed_by = ?, executed_at = GETDATE()
           WHERE id = ?""",
        (g.current_user['user_id'], suggestion_id),
    )

    return jsonify({'message': '建议已标记为执行'})


@suggestion_bp.route('/<int:suggestion_id>/evaluate', methods=['POST'])
@teacher_required
def evaluate_suggestion(suggestion_id):
    data = request.get_json()
    after_rate = data.get('afterAttentionRate')

    if after_rate is None:
        return jsonify({'error': '缺少 afterAttentionRate 参数', 'code': 400}), 400

    suggestion = execute_one(
        "SELECT * FROM InteractionSuggestions WHERE id = ?",
        (suggestion_id,),
    )
    if not suggestion:
        return jsonify({'error': '建议不存在', 'code': 404}), 404

    before_rate = float(suggestion['before_attention_rate']) if suggestion['before_attention_rate'] else 0
    evaluation = evaluate_suggestion_effect(before_rate, float(after_rate))

    execute_update(
        """UPDATE InteractionSuggestions
           SET status = CASE WHEN ? = 'effective' THEN 'executed' ELSE status END,
               after_attention_rate = ?, effect = ?
           WHERE id = ?""",
        (evaluation['effect'], float(after_rate), evaluation['effect'], suggestion_id),
    )

    return jsonify(evaluation)


@suggestion_bp.route('/<int:suggestion_id>/dismiss', methods=['POST'])
@teacher_required
def dismiss_suggestion(suggestion_id):
    execute_update(
        "UPDATE InteractionSuggestions SET status = 'dismissed' WHERE id = ? AND status = 'pending'",
        (suggestion_id,),
    )
    return jsonify({'message': '建议已关闭'})


def _fmt(dt):
    if dt is None:
        return None
    try:
        return dt.strftime('%Y-%m-%d %H:%M:%S') if hasattr(dt, 'strftime') else str(dt)
    except Exception:
        return str(dt)
