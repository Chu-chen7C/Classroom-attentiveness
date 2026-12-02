from flask import Blueprint, request, jsonify, g
from datetime import datetime, timedelta
import logging
import threading
import time as _time
import uuid
from concurrent.futures import ThreadPoolExecutor
from app.database import execute_query, execute_one, execute_insert, execute_update
from app.utils.auth import token_required, teacher_required
from app.utils.datetime import format_datetime, parse_datetime
from app.utils.query_builder import TimelineQueryBuilder, SessionQueryBuilder
from app.utils.monitoring_history_sql import (
    session_scope_ad,
    session_scope_bd,
    session_scope_params,
)
from app.utils.session_lifecycle import (
    finalize_orphan_sessions,
    compute_scoped_session_stats,
    effective_session_fields,
)
from app.services.attention_service import calculate_attention_score, get_class_attention_summary
from app.services.suggestion_service import generate_suggestions
from app.services.focus_stats import query_focus_stat_daily, rollup_focus_stat_daily
from app.config import Config
from app.utils.access import (
    can_access_classroom,
    can_access_session,
    can_access_student,
    current_user_from_request,
)

logger = logging.getLogger(__name__)
attention_bp = Blueprint('attention', __name__)

_active_sessions: dict = {}

# 日汇总自愈：每个班级每天最多回填一次，避免空表时反复 MERGE
_focus_backfill_done: dict = {}

# 历史复盘结果短期缓存：同一班级/窗口 60 秒内直接命中，避免重复全量计算
_REVIEW_CACHE: dict = {}
_REVIEW_CACHE_TTL = 60.0
_REVIEW_CACHE_LIMIT = 32
_review_cache_lock = threading.Lock()


def _review_cache_get(key):
    now = _time.time()
    with _review_cache_lock:
        entry = _REVIEW_CACHE.get(key)
        if not entry:
            return None
        if now - entry[0] > _REVIEW_CACHE_TTL:
            _REVIEW_CACHE.pop(key, None)
            return None
        return entry[1]


def _review_cache_set(key, value):
    now = _time.time()
    with _review_cache_lock:
        if len(_REVIEW_CACHE) >= _REVIEW_CACHE_LIMIT:
            oldest = sorted(_REVIEW_CACHE.items(), key=lambda kv: kv[1][0])[:8]
            for stale_key, _ in oldest:
                _REVIEW_CACHE.pop(stale_key, None)
        _REVIEW_CACHE[key] = (now, value)


@attention_bp.before_request
def _guard_attention_scope():
    """越权保护：教师只能访问自己班级的数据（IDOR 防护）。"""
    if request.method == 'OPTIONS':
        return None
    user = current_user_from_request()
    if not user:
        return None  # 未登录交给 @token_required 返回 401

    view_args = request.view_args or {}
    payload = {}
    if request.method in ('POST', 'PUT', 'PATCH'):
        payload = request.get_json(silent=True) or {}

    classroom_id = view_args.get('classroom_id')
    if classroom_id is None:
        classroom_id = request.args.get('classroomId')
    if classroom_id is None:
        classroom_id = payload.get('classroomId')
    if classroom_id is not None and not can_access_classroom(classroom_id, user):
        return jsonify({'error': '无权访问该班级数据', 'code': 403}), 403

    student_id = view_args.get('student_id')
    if student_id is None:
        student_id = payload.get('studentId')
    if student_id is not None and not can_access_student(student_id, user):
        return jsonify({'error': '无权访问该学生数据', 'code': 403}), 403

    session_id = view_args.get('session_id')
    if session_id is not None and not can_access_session(session_id, user):
        return jsonify({'error': '无权访问该课堂会话', 'code': 403}), 403

    return None


def _json_float(value, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return default


def _serialize_review_student(row: dict) -> dict:
    d = dict(row)
    return {
        'student_number': d.get('student_number'),
        'real_name': d.get('real_name'),
        'avg_score': _json_float(d.get('avg_score')),
        'record_count': int(d.get('record_count') or 0),
        'high_count': int(d.get('high_count') or 0),
        'medium_count': int(d.get('medium_count') or 0),
        'low_count': int(d.get('low_count') or 0),
    }


def _serialize_review_timeline(row: dict) -> dict:
    from app.services.attention_scoring import attention_level_from_score

    d = dict(row)
    score = _json_float(d.get('attention_score'))
    level = d.get('attention_level')
    if level not in ('high', 'medium', 'low') and score is not None:
        level = attention_level_from_score(float(score))
    return {
        'state_type': d.get('state_type') or 'looking_forward',
        'attention_score': score,
        'attention_level': level,
        'start_time': format_datetime(d.get('start_time')),
        'end_time': format_datetime(d.get('end_time')),
        'duration_seconds': int(d.get('duration_seconds') or 0),
        'state_details': d.get('state_details'),
        'real_name': d.get('real_name'),
    }


@attention_bp.route('/scoring-config', methods=['GET'])
def scoring_config():
    """Public read-only thresholds so frontend matches backend scoring."""
    return jsonify({
        'highMin': float(Config.HIGH_ATTENTION_MIN),
        'mediumMin': float(Config.MEDIUM_ATTENTION_MIN),
    })


@attention_bp.route('/session/start', methods=['POST'])
@teacher_required
def start_session():
    data = request.get_json(silent=True) or {}
    classroom_id = data.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400

    schedule_id = data.get('scheduleId') or data.get('schedule_id')
    course_date = None
    if schedule_id is not None:
        schedule = execute_one(
            'SELECT id, classroom_id, course_name FROM ClassSchedules WHERE id = ? AND teacher_id = ?',
            (int(schedule_id), g.current_user['user_id']),
        )
        if not schedule:
            return jsonify({'error': '课程不存在或无权访问', 'code': 404}), 404
        if int(schedule['classroom_id']) != int(classroom_id):
            return jsonify({'error': '课程与班级不匹配', 'code': 400}), 400
        schedule_id = int(schedule['id'])
        raw_date = data.get('courseDate') or data.get('date')
        if raw_date:
            try:
                course_date = datetime.strptime(str(raw_date)[:10], '%Y-%m-%d').date()
            except ValueError:
                return jsonify({'error': 'courseDate 格式应为 YYYY-MM-DD', 'code': 400}), 400
        else:
            course_date = datetime.now().date()

    session_id = f"session_{uuid.uuid4().hex[:12]}_{datetime.now().strftime('%Y%m%d%H%M%S')}"

    execute_insert(
        """INSERT INTO ClassSessions
               (session_id, classroom_id, teacher_id, start_time, status, schedule_id, course_date)
           VALUES (?, ?, ?, ?, 'active', ?, ?)""",
        (
            session_id, int(classroom_id), g.current_user['user_id'], datetime.now(),
            schedule_id, course_date,
        )
    )

    _active_sessions[session_id] = {
        'classroomId': int(classroom_id),
        'teacherId': g.current_user['user_id'],
        'startTime': datetime.now().isoformat(),
        'recordsCount': 0
    }

    return jsonify({
        'sessionId': session_id,
        'message': '监控会话已启动'
    })


@attention_bp.route('/session/<session_id>/stop', methods=['POST'])
@teacher_required
def stop_session(session_id):
    session = _active_sessions.get(session_id)
    if not session:
        return jsonify({'error': '会话不存在或已结束', 'code': 404}), 404

    stats = _calculate_session_stats(session_id)

    execute_update(
        """UPDATE ClassSessions
           SET end_time = GETDATE(), status = 'ended',
               total_records = ?, avg_attention_score = ?,
               high_attention_rate = ?, medium_attention_rate = ?, low_attention_rate = ?
           WHERE session_id = ?""",
        (
            stats['totalRecords'], stats['avgScore'],
            stats['highRate'], stats['mediumRate'], stats['lowRate'],
            session_id
        )
    )

    del _active_sessions[session_id]

    return jsonify({
        'message': '会话已停止',
        'summary': stats
    })


@attention_bp.route('/record', methods=['POST'])
@token_required
def record_attention():
    """已停用：课堂数据统一由监控持久化写入 BehaviorDetail。"""
    return jsonify({
        'error': '该接口已停用：课堂数据统一由监控写入 BehaviorDetail',
        'code': 410,
        'deprecated': True,
    }), 410
    data = request.get_json()
    session_id = data.get('sessionId')
    student_id = data.get('studentId')
    expression_type = data.get('expression')
    posture_type = data.get('posture')

    if not all([session_id, student_id, expression_type, posture_type]):
        return jsonify({'error': '缺少必要参数', 'code': 400}), 400

    score, level = calculate_attention_score(expression_type, posture_type)

    record_id = execute_insert(
        """INSERT INTO AttentionData
           (session_id, classroom_id, student_id, expression_type, expression_score,
            posture_type, posture_score, attention_score, attention_level, confidence, timestamp)
           SELECT ?, c.id, s.id, ?, ?, ?, ?, ?, ?, ?, GETDATE()
           FROM Classrooms c, Students s
           WHERE s.id = ? AND s.classroom_id = c.id""",
        (
            session_id, expression_type, _get_expression_score(expression_type),
            posture_type, _get_posture_score(posture_type),
            round(score, 2), level, data.get('confidence', 0.85),
            int(student_id)
        )
    )

    if session_id in _active_sessions:
        _active_sessions[session_id]['recordsCount'] += 1

    logger.warning('调用已弃用接口 /api/attention/record（旧 45/55 口径，请改用监控持久化 BehaviorDetail）')
    response = jsonify({
        'recordId': record_id,
        'score': round(score, 2),
        'level': level,
        'deprecated': True,
    })
    response.headers['Deprecation'] = 'true'
    response.headers['Warning'] = (
        '299 - "Deprecated: use /api/face/monitoring/analyze?persist=true (BehaviorDetail is authoritative)"'
    )
    return response


def _expression_display(expr: str) -> str:
    """库内 expression_type → 头部姿态展示值（不再表示眼部状态）。"""
    key = (expr or '').lower()
    return 'head_down' if key in ('head_down', 'eyes_closed', 'eyes_partial') else 'forward'


def _fetch_realtime_roster_snapshot(classroom_id: int, window_minutes: int, anchor_time=None):
    """实时名单快照：统一按「最近 3 秒窗口平均分」聚合（与实时页面一致）。

    - anchor_time 为空：以该班最近 window_minutes 内的最新记录为锚点，并按
      REALTIME_STALE_SECONDS 判断是否仍在线（超过则全班未检测）。
    - anchor_time 非空：以其作为窗口结束（本地时间，回看场景），不做新鲜度判断。
    返回兼容旧字段的行：attention_score 为窗口平均分，recorded_at 为窗口内最后一条，
    另附 sample_count。
    """
    window_seconds = max(
        1, int(round(float(getattr(Config, 'ATTENTION_CLS_FUSION_WINDOW_SEC', 3.0))))
    )
    utc_offset = datetime.now() - datetime.utcnow()
    stale_seconds = int(round(float(getattr(Config, 'REALTIME_STALE_SECONDS', 6))))
    if anchor_time is not None:
        anchor_utc = anchor_time - utc_offset
        fresh_seconds = 86400 * 3650  # 回看场景不按新鲜度下线
    else:
        anchor_utc = None
        fresh_seconds = stale_seconds
    high_min = float(getattr(Config, 'HIGH_ATTENTION_MIN', 6.5))
    medium_min = float(getattr(Config, 'MEDIUM_ATTENTION_MIN', 3.5))

    return execute_query(
        """WITH anchor AS (
               SELECT CASE WHEN CAST(? AS datetime2) IS NOT NULL
                           THEN CAST(? AS datetime2)
                           ELSE (
                               SELECT MAX(bd.recorded_at)
                               FROM BehaviorDetail bd
                               WHERE bd.classroom_id = ?
                                 AND bd.student_id IS NOT NULL
                                 AND bd.recorded_at > DATEADD(minute, -?, SYSUTCDATETIME())
                           )
                      END AS anchor_at
           ),
           active AS (
               SELECT CASE WHEN a.anchor_at IS NOT NULL
                            AND DATEDIFF(second, a.anchor_at, SYSUTCDATETIME()) <= ?
                           THEN 1 ELSE 0 END AS is_active
               FROM anchor a
           ),
           win AS (
               SELECT bd.id, bd.student_id, bd.attention_score, bd.recorded_at,
                      bd.expression_type, bd.posture_type, bd.state_type, bd.confidence
               FROM BehaviorDetail bd
               CROSS JOIN anchor a
               CROSS JOIN active act
               WHERE act.is_active = 1
                 AND a.anchor_at IS NOT NULL
                 AND bd.classroom_id = ?
                 AND bd.student_id IS NOT NULL
                 AND bd.recorded_at > DATEADD(second, -?, a.anchor_at)
                 AND bd.recorded_at <= DATEADD(millisecond, 1, a.anchor_at)
           ),
           agg AS (
               SELECT student_id,
                      AVG(CAST(attention_score AS FLOAT)) AS avg_score,
                      COUNT(*) AS sample_count,
                      MAX(recorded_at) AS recorded_at
               FROM win
               GROUP BY student_id
           ),
           latest AS (
               SELECT student_id, expression_type, posture_type, state_type, confidence,
                      ROW_NUMBER() OVER (
                          PARTITION BY student_id
                          ORDER BY recorded_at DESC, id DESC
                      ) AS rn
               FROM win
           )
           SELECT s.id AS student_pk,
                  s.student_number,
                  s.real_name,
                  agg.avg_score AS attention_score,
                  CASE WHEN agg.avg_score IS NULL THEN NULL
                       WHEN agg.avg_score >= ? THEN 'high'
                       WHEN agg.avg_score >= ? THEN 'medium'
                       ELSE 'low' END AS attention_level,
                  latest.expression_type,
                  latest.posture_type,
                  COALESCE(latest.state_type, 'looking_forward') AS state_type,
                  latest.confidence,
                  agg.recorded_at,
                  COALESCE(agg.sample_count, 0) AS sample_count
           FROM Students s
           LEFT JOIN agg ON agg.student_id = s.id
           LEFT JOIN latest ON latest.student_id = s.id AND latest.rn = 1
           WHERE s.classroom_id = ? AND s.face_registered = 1
           ORDER BY s.student_number""",
        (
            anchor_utc, anchor_utc,
            classroom_id, max(1, int(window_minutes)),
            fresh_seconds,
            classroom_id, window_seconds,
            high_min, medium_min,
            classroom_id,
        ),
    )


def _fetch_realtime_window_snapshot(
    classroom_id: int,
    window_seconds: int = 3,
    lookback_minutes: int = 30,
    stale_seconds: float = 6.0,
):
    """按「最近 window_seconds 秒」聚合每位学生的平均专注分。

    返回 (rows, meta)：
      rows 每行含 student_pk / student_number / real_name / avg_score /
      sample_count / last_at / expression_type / posture_type / state_type / confidence
      meta = {active, anchorAt, windowStart, windowSeconds, staleSeconds}

    窗口以该班最新一条记录为锚点（吸收推理与入库延迟），但若锚点距当前超过
    stale_seconds，则判定全班未检测，避免展示过期分数。
    """
    anchor_row = execute_one(
        """SELECT MAX(recorded_at) AS anchor_at
           FROM BehaviorDetail
           WHERE classroom_id = ? AND student_id IS NOT NULL
             AND recorded_at > DATEADD(minute, -?, SYSUTCDATETIME())""",
        (classroom_id, max(1, int(lookback_minutes))),
    )
    anchor_at = anchor_row.get('anchor_at') if anchor_row else None

    active = False
    if anchor_at is not None:
        try:
            active = (datetime.utcnow() - anchor_at).total_seconds() <= float(stale_seconds)
        except TypeError:
            active = False

    if not active or anchor_at is None:
        rows = execute_query(
            """SELECT s.id AS student_pk, s.student_number, s.real_name,
                      NULL AS avg_score, NULL AS sample_count, NULL AS last_at,
                      NULL AS expression_type, NULL AS posture_type,
                      NULL AS state_type, NULL AS confidence
               FROM Students s
               WHERE s.classroom_id = ? AND s.face_registered = 1
               ORDER BY s.student_number""",
            (classroom_id,),
        ) or []
        return rows, {
            'active': False,
            'anchorAt': anchor_at,
            'windowStart': None,
            'windowSeconds': int(window_seconds),
            'staleSeconds': float(stale_seconds),
        }

    window_start = anchor_at - timedelta(seconds=max(1, int(window_seconds)))
    rows = execute_query(
        """WITH anchor AS (
               SELECT MAX(recorded_at) AS anchor_at
               FROM BehaviorDetail
               WHERE classroom_id = ? AND student_id IS NOT NULL
                 AND recorded_at > DATEADD(minute, -?, SYSUTCDATETIME())
           ),
           win AS (
               SELECT bd.id, bd.student_id, bd.attention_score, bd.recorded_at,
                      bd.expression_type, bd.posture_type, bd.state_type, bd.confidence
               FROM BehaviorDetail bd
               CROSS JOIN anchor a
               WHERE a.anchor_at IS NOT NULL
                 AND bd.classroom_id = ?
                 AND bd.student_id IS NOT NULL
                 AND bd.recorded_at > DATEADD(second, -?, a.anchor_at)
                 AND bd.recorded_at <= a.anchor_at
           ),
           agg AS (
               SELECT student_id,
                      AVG(CAST(attention_score AS FLOAT)) AS avg_score,
                      COUNT(*) AS sample_count,
                      MAX(recorded_at) AS last_at
               FROM win
               GROUP BY student_id
           ),
           latest AS (
               SELECT student_id, expression_type, posture_type, state_type, confidence,
                      ROW_NUMBER() OVER (
                          PARTITION BY student_id
                          ORDER BY recorded_at DESC, id DESC
                      ) AS rn
               FROM win
           )
           SELECT s.id AS student_pk, s.student_number, s.real_name,
                  agg.avg_score, agg.sample_count, agg.last_at,
                  latest.expression_type, latest.posture_type,
                  latest.state_type, latest.confidence
           FROM Students s
           LEFT JOIN agg ON agg.student_id = s.id
           LEFT JOIN latest ON latest.student_id = s.id AND latest.rn = 1
           WHERE s.classroom_id = ? AND s.face_registered = 1
           ORDER BY s.student_number""",
        (
            classroom_id, max(1, int(lookback_minutes)),
            classroom_id, max(1, min(int(window_seconds), 10)),
            classroom_id,
        ),
    ) or []
    return rows, {
        'active': True,
        'anchorAt': anchor_at,
        'windowStart': window_start,
        'windowSeconds': int(window_seconds),
        'staleSeconds': float(stale_seconds),
    }


def _fetch_classroom_attention_trend(classroom_id: int, minutes: int):
    """按本地分钟聚合 BehaviorDetail，用于近 N 分钟课堂平均专注度曲线。"""
    return execute_query(
        """SELECT
               DATEADD(
                   minute,
                   DATEDIFF(
                       minute, 0,
                       DATEADD(minute, DATEDIFF(minute, SYSUTCDATETIME(), GETDATE()), bd.recorded_at)
                   ),
                   0
               ) AS bucket_local,
               AVG(bd.attention_score) AS avg_score,
               COUNT(*) AS sample_count
           FROM BehaviorDetail bd
           WHERE bd.classroom_id = ?
             AND bd.student_id IS NOT NULL
             AND bd.recorded_at >= DATEADD(minute, -?, SYSUTCDATETIME())
           GROUP BY DATEADD(
               minute,
               DATEDIFF(
                   minute, 0,
                   DATEADD(minute, DATEDIFF(minute, SYSUTCDATETIME(), GETDATE()), bd.recorded_at)
               ),
               0
           )
           ORDER BY bucket_local""",
        (classroom_id, minutes),
    )


def _normalize_minute_bucket(dt_val):
    if dt_val is None:
        return None
    if isinstance(dt_val, str):
        dt_val = parse_datetime(dt_val)
    if not isinstance(dt_val, datetime):
        return None
    return dt_val.replace(second=0, microsecond=0)


def _build_realtime_trend_series(rows, minutes: int = 60) -> list:
    """
    生成固定 1 小时横轴（共 minutes+1 个整分点，从「当前-60分」到「当前分」）。
    无数据的分钟 value 为 None，便于前端断线显示。
    """
    minutes = max(5, min(int(minutes), 120))
    lookup: dict[str, dict] = {}
    for r in rows or []:
        bucket = _normalize_minute_bucket(r.get('bucket_local'))
        if bucket is None:
            continue
        lookup[bucket.strftime('%Y-%m-%d %H:%M')] = {
            'avgScore': round(float(r['avg_score']), 2) if r.get('avg_score') is not None else None,
            'sampleCount': int(r.get('sample_count') or 0),
        }

    now = datetime.now().replace(second=0, microsecond=0)
    start = now - timedelta(minutes=minutes)
    points = []
    for i in range(minutes + 1):
        bucket = start + timedelta(minutes=i)
        entry = lookup.get(bucket.strftime('%Y-%m-%d %H:%M'))
        points.append({
            'time': bucket.strftime('%H:%M'),
            'timestamp': format_datetime(bucket, '%Y-%m-%d %H:%M:%S'),
            'value': entry['avgScore'] if entry else None,
            'sampleCount': entry['sampleCount'] if entry else 0,
        })
    return points


def _build_realtime_summary(records: list, enrolled_count: int) -> dict:
    online = [r for r in records if r.get('online')]
    if not online:
        return {
            'enrolledCount': enrolled_count,
            'onlineCount': 0,
            'totalStudents': enrolled_count,
            'avgScore': 0,
            'highRate': 0,
            'mediumRate': 0,
            'lowRate': 0,
        }
    high_min = float(getattr(Config, 'HIGH_ATTENTION_MIN', 6.5))
    medium_min = float(getattr(Config, 'MEDIUM_ATTENTION_MIN', 3.5))
    high_n = sum(1 for r in online if float(r['score']) >= high_min)
    med_n = sum(1 for r in online if medium_min <= float(r['score']) < high_min)
    low_n = sum(1 for r in online if float(r['score']) < medium_min)
    total_online = len(online)
    avg = sum(float(r['score']) for r in online) / total_online
    return {
        'enrolledCount': enrolled_count,
        'onlineCount': total_online,
        'totalStudents': enrolled_count,
        'avgScore': round(avg, 2),
        'highRate': round(high_n / total_online * 100, 2),
        'mediumRate': round(med_n / total_online * 100, 2),
        'lowRate': round(low_n / total_online * 100, 2),
    }


@attention_bp.route('/alerts', methods=['GET'])
@teacher_required
def get_attention_alerts():
    """实时课堂警报：近 N 分钟的班级专注/姿态/识别率提示。"""
    classroom_id = request.args.get('classroomId')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400
    try:
        classroom_id_int = int(classroom_id)
    except (TypeError, ValueError):
        return jsonify({'error': 'classroomId 无效', 'code': 400}), 400
    try:
        window_minutes = int(request.args.get('windowMinutes', 10))
    except (TypeError, ValueError):
        window_minutes = 10

    from app.services.realtime_alerts import build_realtime_alerts
    return jsonify(build_realtime_alerts(classroom_id_int, window_minutes))


@attention_bp.route('/realtime/<int:classroom_id>', methods=['GET'])
@token_required
def get_realtime_data(classroom_id):
    """实时状态：最近 3 秒窗口平均分，每次返回一个状态（前端每 3 秒刷新）。"""
    try:
        window_seconds = int(request.args.get('windowSeconds', 3))
    except (TypeError, ValueError):
        window_seconds = 3
    window_seconds = max(1, min(window_seconds, 10))

    lookback_min = int(request.args.get('minutes', getattr(Config, 'REALTIME_DATA_WINDOW_MINUTES', 30)))
    lookback_min = max(1, min(lookback_min, 60))
    stale_seconds = float(getattr(Config, 'REALTIME_STALE_SECONDS', 6))

    rows, meta = _fetch_realtime_window_snapshot(
        classroom_id,
        window_seconds=window_seconds,
        lookback_minutes=lookback_min,
        stale_seconds=stale_seconds,
    )

    from app.services.attention_scoring import finalize_attention

    result = []
    for r in rows or []:
        sample_count = int(r.get('sample_count') or 0)
        online = bool(meta.get('active')) and sample_count > 0 and r.get('avg_score') is not None
        if online:
            score, level = finalize_attention(float(r['avg_score']))
        else:
            score, level = 0.0, 'offline'
        result.append({
            'id': str(r.get('student_pk', '')),
            'studentId': r['student_number'],
            'studentName': r['real_name'],
            'expression': _expression_display(r.get('expression_type')) if online else '—',
            'posture': (r.get('posture_type') or 'sitting_upright') if online else '—',
            'stateType': (r.get('state_type') or 'looking_forward') if online else 'offline',
            'score': score,
            'level': level,
            'confidence': float(r['confidence']) if online and r.get('confidence') is not None else 0,
            'sampleCount': sample_count,
            'timestamp': format_datetime(r['last_at']) if online and r.get('last_at') else None,
            'online': online,
        })

    summary = _build_realtime_summary(result, len(result))
    window_end = meta.get('anchorAt')

    return jsonify({
        'records': result,
        'summary': summary,
        'windowSeconds': window_seconds,
        'staleSeconds': stale_seconds,
        'windowActive': bool(meta.get('active')),
        'windowStart': format_datetime(meta['windowStart']) if meta.get('windowStart') else None,
        'windowEnd': format_datetime(window_end) if window_end else None,
        'windowMinutes': lookback_min,
        'dataSource': 'BehaviorDetail-3s-average',
    })


@attention_bp.route('/realtime/<int:classroom_id>/trend', methods=['GET'])
@token_required
def get_realtime_trend(classroom_id):
    minutes = int(request.args.get('minutes', 60))
    minutes = max(5, min(minutes, 120))
    rows = _fetch_classroom_attention_trend(classroom_id, minutes)
    points = _build_realtime_trend_series(rows, minutes)
    return jsonify({
        'points': points,
        'minutes': minutes,
        'dataSource': 'BehaviorDetail',
    })


@attention_bp.route('/focus-stat/daily', methods=['GET'])
@token_required
def focus_stat_daily_list():
    classroom_id = request.args.get('classroomId', type=int)
    days = int(request.args.get('days', 14))
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400
    rows = query_focus_stat_daily(classroom_id, days)
    if not rows:
        # 自愈：日汇总表为空时，按最近 days 天（最多 14 天）回填一次
        today = datetime.now().date()
        if _focus_backfill_done.get(classroom_id) != today:
            _focus_backfill_done[classroom_id] = today
            for offset_days in range(min(max(days, 1), 14)):
                try:
                    rollup_focus_stat_daily(classroom_id, today - timedelta(days=offset_days))
                except Exception:
                    logger.warning(
                        'focus rollup backfill failed classroom=%s offset=%s',
                        classroom_id, offset_days,
                    )
            rows = query_focus_stat_daily(classroom_id, days)
    out = []
    for r in rows:
        out.append({
            'id': str(r['id']),
            'studentId': str(r['student_id']),
            'studentName': r['real_name'],
            'studentNumber': r['student_number'],
            'statDate': r['stat_date'].isoformat() if hasattr(r['stat_date'], 'isoformat') else str(r['stat_date']),
            'behaviorSamples': r['behavior_samples'],
            'avgAttentionScore': float(r['avg_attention_score']) if r['avg_attention_score'] is not None else None,
            'highCount': r['high_count'],
            'mediumCount': r['medium_count'],
            'lowCount': r['low_count'],
            'focusRate': float(r['focus_rate']) if r['focus_rate'] is not None else None,
            'anomalyCount': r['anomaly_count'],
            'updatedAt': format_datetime(r['updated_at']),
        })
    return jsonify({'records': out, 'total': len(out)})


@attention_bp.route('/focus-stat/rollup', methods=['POST'])
@teacher_required
def focus_stat_rollup_run():
    data = request.get_json() or {}
    classroom_id = data.get('classroomId')
    stat_date = data.get('date')
    if not classroom_id:
        return jsonify({'error': '缺少 classroomId', 'code': 400}), 400
    from datetime import date as date_cls
    d = stat_date or date_cls.today().isoformat()
    try:
        result = rollup_focus_stat_daily(int(classroom_id), d)
    except Exception as e:
        return jsonify({'error': str(e), 'code': 500}), 500
    return jsonify({'message': '日汇总已更新', **result})


@attention_bp.route('/history/<int:classroom_id>', methods=['GET'])
@token_required
def get_history(classroom_id):
    days = int(request.args.get('days', 7))
    group_by = request.args.get('groupBy', 'day')

    if group_by == 'day':
        sql = """
            SELECT CAST(ad.timestamp AS DATE) as date_key,
                   COUNT(*) as record_count,
                   AVG(ad.attention_score) as avg_score,
                   SUM(CASE WHEN ad.attention_level = 'high' THEN 1 ELSE 0 END) as high_count,
                   SUM(CASE WHEN ad.attention_level = 'medium' THEN 1 ELSE 0 END) as medium_count,
                   SUM(CASE WHEN ad.attention_level = 'low' THEN 1 ELSE 0 END) as low_count
            FROM AttentionData ad
            WHERE ad.classroom_id = ?
              AND ad.timestamp >= DATEADD(day, -?, GETDATE())
            GROUP BY CAST(ad.timestamp AS DATE)
            ORDER BY date_key
        """
    else:
        sql = """
            SELECT HOUR(ad.timestamp) as hour_key,
                   COUNT(*) as record_count,
                   AVG(ad.attention_score) as avg_score,
                   SUM(CASE WHEN ad.attention_level = 'high' THEN 1 ELSE 0 END) as high_count,
                   SUM(CASE WHEN ad.attention_level = 'medium' THEN 1 ELSE 0 END) as medium_count,
                   SUM(CASE WHEN ad.attention_level = 'low' THEN 1 ELSE 0 END) as low_count
            FROM AttentionData ad
            WHERE ad.classroom_id = ?
              AND ad.timestamp >= DATEADD(day, -?, GETDATE())
            GROUP BY HOUR(ad.timestamp)
            ORDER BY hour_key
        """

    rows = execute_query(sql, (classroom_id, days))

    result = []
    for row in rows:
        total = row['high_count'] + row['medium_count'] + row['low_count']
        result.append({
            'date': format_datetime(row['date_key']) if group_by == 'day' else str(row['hour_key']).zfill(2) + ':00',
            'recordCount': row['record_count'],
            'avgScore': round(float(row['avg_score']), 2) if row['avg_score'] else 0,
            'highCount': row['high_count'],
            'mediumCount': row['medium_count'],
            'lowCount': row['low_count'],
            'highRate': round(float(row['high_count']) / total * 100, 2) if total > 0 else 0,
            'mediumRate': round(float(row['medium_count']) / total * 100, 2) if total > 0 else 0,
            'lowRate': round(float(row['low_count']) / total * 100, 2) if total > 0 else 0
        })

    return jsonify(result)


@attention_bp.route('/<int:classroom_id>/rankings', methods=['GET'])
@token_required
def get_rankings(classroom_id):
    rows = execute_query(
        """SELECT s.student_number, s.real_name,
                  AVG(ad.attention_score) as avg_score,
                  COUNT(*) as total_records,
                  SUM(CASE WHEN ad.attention_level = 'high' THEN 1 ELSE 0 END) as high_count
           FROM AttentionData ad
           JOIN Students s ON s.id = ad.student_id
           WHERE ad.classroom_id = ?
           GROUP BY s.student_number, s.real_name
           ORDER BY avg_score DESC""",
        (classroom_id,)
    )

    result = []
    for i, row in enumerate(rows):
        result.append({
            'rank': i + 1,
            'studentId': row['student_number'],
            'name': row['real_name'],
            'avgScore': round(float(row['avg_score']), 2) if row['avg_score'] else 0,
            'totalRecords': row['total_records'],
            'highCount': row['high_count']
        })

    return jsonify(result)


@attention_bp.route('/timeline', methods=['GET'])
@token_required
def get_attention_timeline():
    classroom_id = request.args.get('classroomId', type=int)
    student_id = request.args.get('studentId', type=int)
    days = int(request.args.get('days', 7))

    if not classroom_id:
        return jsonify({'error': '缺少 classroomId 参数', 'code': 400}), 400

    # 使用安全的查询构建器
    sql, params = TimelineQueryBuilder.build_timeline_query(
        classroom_id=classroom_id,
        student_id=student_id,
        days=days
    )

    rows = execute_query(sql, params)

    # 一次性取学生姓名，避免逐条查询（N+1）
    student_ids = {int(row['student_id']) for row in rows if row.get('student_id')}
    student_map = {}
    if student_ids:
        placeholders = ','.join('?' for _ in student_ids)
        for stu in execute_query(
            f"SELECT id, real_name, student_number FROM Students WHERE id IN ({placeholders})",
            tuple(student_ids),
        ):
            student_map[int(stu['id'])] = stu

    result = []
    for row in rows:
        student_info = None
        if row['student_id']:
            stu = student_map.get(int(row['student_id']))
            if stu:
                student_info = {
                    'id': str(row['student_id']),
                    'name': stu['real_name'],
                    'studentNumber': stu['student_number']
                }

        result.append({
            'id': str(row['id']),
            'stateType': row['state_type'],
            'attentionScore': float(row['attention_score']) if row['attention_score'] else 0,
            'startTime': format_datetime(row['start_time']),
            'endTime': format_datetime(row['end_time']),
            'durationSeconds': row['duration_seconds'] or 0,
            'stateDetails': row['state_details'],
            'student': student_info
        })

    summary = _get_timeline_summary(classroom_id, student_id, days)

    return jsonify({
        'records': result,
        'summary': summary,
        'totalRecords': len(result)
    })


@attention_bp.route('/save-record', methods=['POST'])
@teacher_required
def save_detection_record():
    """已停用：AttentionData 现在是只读兼容视图，请使用监控持久化。"""
    return jsonify({
        'error': '该接口已停用：请使用 /api/face/monitoring/analyze?persist=true',
        'code': 410,
        'deprecated': True,
    }), 410
    data = request.get_json()
    classroom_id = data.get('classroomId')
    session_id = data.get('sessionId')
    faces = data.get('faces', [])

    if not faces:
        return jsonify({'message': '无检测数据需要保存', 'savedCount': 0})

    saved_count = 0
    _EXPR = {
        'forward': 9, 'smile': 8.5, 'mouth_open': 6,
        'frown': 3, 'eyes_closed': 2, 'head_down': 1,
    }
    _POST = {
        'forward_sitting': 9, 'turn_side': 6,
        'obvious_side': 3, 'lie_on_desk': 1,
    }

    for face in faces:
        student_id = face.get('studentId')
        if not student_id or not face.get('isRegistered', False):
            continue

        expr = (face.get('expression') or 'forward').lower()
        posture = (face.get('posture') or 'forward_sitting').lower()
        score = round(float(face.get('attentionScore', 5.0)), 2)
        level = face.get('level') or 'medium'
        if level not in ('high', 'medium', 'low'):
            level = 'medium'

        try:
            execute_insert(
                """INSERT INTO AttentionData
                   (session_id, classroom_id, student_id,
                    expression_type, expression_score,
                    posture_type, posture_score,
                    attention_score, attention_level, confidence, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, GETDATE())""",
                (
                    session_id,
                    int(classroom_id) if classroom_id else None,
                    int(student_id),
                    expr,
                    float(_EXPR.get(expr, 5)),
                    posture,
                    float(_POST.get(posture, 5)),
                    score,
                    level,
                    float(face.get('confidence', 0.85)),
                ),
            )
            saved_count += 1
        except Exception as e:
            logger.warning('保存记录失败 student_id=%s: %s', student_id, e)
            continue

    logger.warning('调用已弃用接口 /api/attention/save-record（请改用监控持久化 BehaviorDetail）')
    response = jsonify({
        'message': f'成功保存 {saved_count} 条检测记录',
        'savedCount': saved_count,
        'totalCount': len(faces),
        'deprecated': True,
    })
    response.headers['Deprecation'] = 'true'
    response.headers['Warning'] = (
        '299 - "Deprecated: use /api/face/monitoring/analyze?persist=true (BehaviorDetail is authoritative)"'
    )
    return response


@attention_bp.route('/review/<int:classroom_id>', methods=['GET'])
@token_required
def review_history(classroom_id):
    days = int(request.args.get('days', 30))
    limit = int(request.args.get('limit', 30))
    only_with_data = request.args.get('onlyWithData', 'true').lower() not in (
        '0', 'false', 'no',
    )

    cache_key = (classroom_id, days, limit, only_with_data)
    cached = _review_cache_get(cache_key)
    if cached is not None:
        return jsonify(cached)

    finalize_orphan_sessions(classroom_id)

    # 使用安全的查询构建器（限制返回会话数，避免一次拉取过多历史）
    sessions_sql, sessions_params = SessionQueryBuilder.build_sessions_query(
        classroom_id, days, limit,
    )
    sessions = execute_query(sessions_sql, sessions_params)

    scope_ad = session_scope_ad('ad')
    scope_bd = session_scope_bd('bd')

    def build_session(s):
        from app.services.attention_scoring import sql_count_high, sql_count_low, sql_count_medium
        from app.utils.timeline_window import aggregate_timeline_windows, fusion_window_sec

        sess_params = session_scope_params(s['session_id'], s['start_time'], s['end_time'])

        students_data = execute_query(
            f"""SELECT s.student_number, s.real_name,
                      AVG(ad.attention_score) AS avg_score,
                      COUNT(ad.id) AS record_count,
                      {sql_count_high('ad.attention_score')} AS high_count,
                      {sql_count_medium('ad.attention_score')} AS medium_count,
                      {sql_count_low('ad.attention_score')} AS low_count
               FROM Students s
               LEFT JOIN AttentionData ad
                      ON ad.student_id = s.id
                     AND ad.classroom_id = ?
                     AND {scope_ad}
               WHERE s.classroom_id = ?
               GROUP BY s.student_number, s.real_name
               ORDER BY avg_score DESC""",
            (classroom_id, *sess_params, classroom_id),
        )

        timeline_raw = execute_query(
            f"""SELECT COALESCE(bd.state_type, 'looking_forward') AS state_type,
                      bd.attention_score,
                      bd.confidence,
                      bd.recorded_at AS start_time,
                      bd.student_id,
                      s.real_name
               FROM BehaviorDetail bd
               JOIN Students s ON s.id = bd.student_id
               WHERE bd.classroom_id = ?
                 AND bd.student_id IS NOT NULL
                 AND {scope_bd}
               ORDER BY bd.recorded_at ASC""",
            (classroom_id, *sess_params),
        )

        timeline_data = aggregate_timeline_windows(timeline_raw, time_key='start_time')
        window_sec = fusion_window_sec()

        live = compute_scoped_session_stats(
            classroom_id, s['session_id'], s['start_time'], s['end_time'],
        )
        if only_with_data and not live['hasData']:
            return None

        eff = effective_session_fields(s, live)
        return {
            'id': str(s['id']),
            'sessionId': s['session_id'],
            'classroomName': s['classroom_name'],
            'startTime': format_datetime(s['start_time']),
            'endTime': eff['endTime'],
            'status': eff['status'],
            'totalRecords': eff['totalRecords'],
            'avgScore': eff['avgScore'],
            'highRate': eff['highRate'],
            'mediumRate': eff['mediumRate'],
            'lowRate': eff['lowRate'],
            'students': [_serialize_review_student(sd) for sd in students_data],
            'timeline': [_serialize_review_timeline(t) for t in timeline_data],
            'windowSeconds': window_sec,
        }

    # 会话之间互不依赖，并行查询（数据库连接池上限 10，这里 4 路足够）
    with ThreadPoolExecutor(max_workers=4) as pool:
        built = list(pool.map(build_session, sessions))
    session_list = [item for item in built if item]

    overall_stats = _get_overall_classroom_stats(classroom_id, days)
    payload = {
        'sessions': session_list,
        'totalSessions': len(session_list),
        'overallStats': overall_stats,
    }
    _review_cache_set(cache_key, payload)
    return jsonify(payload)


def _calculate_session_stats(session_id):
    # 统一口径：以 BehaviorDetail（监控持久化）为准，AttentionData 仅历史兼容
    stats = execute_one(
        """SELECT COUNT(*) as total_records,
                  AVG(attention_score) as avg_score,
                  SUM(CASE WHEN attention_level = 'high' THEN 1 ELSE 0 END) * 100.0 /
                      NULLIF(COUNT(*), 0) as high_rate,
                  SUM(CASE WHEN attention_level = 'medium' THEN 1 ELSE 0 END) * 100.0 /
                      NULLIF(COUNT(*), 0) as medium_rate,
                  SUM(CASE WHEN attention_level = 'low' THEN 1 ELSE 0 END) * 100.0 /
                      NULLIF(COUNT(*), 0) as low_rate
           FROM BehaviorDetail WHERE session_id = ?""",
        (session_id,)
    ) or {}
    return {
        'totalRecords': stats['total_records'],
        'avgScore': round(float(stats['avg_score']), 2) if stats['avg_score'] else 0,
        'highRate': round(float(stats['high_rate']), 2) if stats['high_rate'] else 0,
        'mediumRate': round(float(stats['medium_rate']), 2) if stats['medium_rate'] else 0,
        'lowRate': round(float(stats['low_rate']), 2) if stats['low_rate'] else 0
    }


def _get_classroom_summary(classroom_id):
    stats = execute_one(
        """SELECT COUNT(*) as total_students_with_data,
                  AVG(attention_score) as avg_score,
                  SUM(CASE WHEN attention_level = 'high' THEN 1 ELSE 0 END) as high_count,
                  SUM(CASE WHEN attention_level = 'medium' THEN 1 ELSE 0 END) as medium_count,
                  SUM(CASE WHEN attention_level = 'low' THEN 1 ELSE 0 END) as low_count
           FROM (SELECT DISTINCT student_id, attention_score, attention_level
                 FROM AttentionData WHERE classroom_id = ?
                   AND timestamp > DATEADD(minute, -5, GETDATE())) t""",
        (classroom_id,)
    )
    if not stats or stats['total_students_with_data'] == 0:
        return {'totalStudents': 0, 'avgScore': 0, 'highRate': 0, 'mediumRate': 0, 'lowRate': 0}
    total = stats['high_count'] + stats['medium_count'] + stats['low_count']
    return {
        'totalStudents': stats['total_students_with_data'],
        'avgScore': round(float(stats['avg_score']), 2) if stats['avg_score'] else 0,
        'highRate': round(float(stats['high_count']) / total * 100, 2) if total > 0 else 0,
        'mediumRate': round(float(stats['medium_count']) / total * 100, 2) if total > 0 else 0,
        'lowRate': round(float(stats['low_count']) / total * 100, 2) if total > 0 else 0
    }


_EXPRESSION_SCORES = {
    'forward': 9, 'smile': 8.5, 'mouth_open': 6,
    'frown': 3, 'eyes_closed': 2, 'head_down': 1
}

_POSTURE_SCORES = {
    'forward_sitting': 9, 'turn_side': 6,
    'obvious_side': 3, 'lie_on_desk': 1
}


def _get_expression_score(expr):
    return _EXPRESSION_SCORES.get(expr, 5)


def _get_posture_score(posture):
    return _POSTURE_SCORES.get(posture, 5)


def _serialize_state_distribution(rows):
    """Normalize state-distribution rows into the history-review API payload.

    A NULL ``state_type`` is reported as ``looking_forward``, and a missing
    average score degrades to ``0.0`` instead of raising ``TypeError`` while
    building the response.
    """
    result = []
    for row in rows or []:
        avg_score = row.get('avg_score')
        result.append({
            'stateType': row.get('state_type') or 'looking_forward',
            'count': row.get('count', 0),
            'avgScore': round(float(avg_score), 2) if avg_score is not None else 0.0,
        })
    return result


def _get_timeline_summary(classroom_id: int, student_id=None, days=7):
    # 使用安全的查询构建器获取统计信息
    stats_sql, stats_params = TimelineQueryBuilder.build_summary_query(
        classroom_id=classroom_id,
        student_id=student_id,
        days=days
    )
    stats = execute_one(stats_sql, stats_params)

    # 使用安全的查询构建器获取状态分布
    dist_sql, dist_params = TimelineQueryBuilder.build_state_distribution_query(
        classroom_id=classroom_id,
        student_id=student_id,
        days=days
    )
    state_distribution = execute_query(dist_sql, dist_params)

    return {
        'totalRecords': stats['total_records'] if stats else 0,
        'avgScore': round(float(stats['avg_score']), 2) if stats and stats['avg_score'] else 0,
        'highRate': round(float(stats['high_rate']), 2) if stats and stats['high_rate'] else 0,
        'mediumRate': round(float(stats['medium_rate']), 2) if stats and stats['medium_rate'] else 0,
        'lowRate': round(float(stats['low_rate']), 2) if stats and stats['low_rate'] else 0,
        'stateDistribution': _serialize_state_distribution(state_distribution)
    }


def _get_overall_classroom_stats(classroom_id: int, days=30):
    sessions_count = execute_one(
        """SELECT COUNT(*) as total_sessions
           FROM ClassSessions
           WHERE classroom_id = ?
             AND start_time >= DATEADD(day, -?, GETDATE())""",
        (classroom_id, days)
    )

    timeline_summary = execute_one(
        """SELECT COUNT(*) AS total_records,
                  AVG(ad.attention_score) AS avg_score,
                  COUNT(DISTINCT ad.student_id) AS unique_students
           FROM AttentionData ad
           WHERE ad.classroom_id = ?
             AND ad.timestamp >= DATEADD(day, -?, GETDATE())""",
        (classroom_id, days)
    )

    top_students = execute_query(
        """SELECT TOP 10 s.student_number, s.real_name,
                 AVG(ad.attention_score) AS avg_score,
                 COUNT(*) AS record_count
          FROM AttentionData ad
          JOIN Students s ON s.id = ad.student_id
          WHERE ad.classroom_id = ?
            AND ad.timestamp >= DATEADD(day, -?, GETDATE())
          GROUP BY s.student_number, s.real_name
          ORDER BY avg_score DESC""",
        (classroom_id, days)
    )

    return {
        'totalSessions': sessions_count['total_sessions'] if sessions_count else 0,
        'totalRecords': timeline_summary['total_records'] if timeline_summary else 0,
        'uniqueStudents': timeline_summary['unique_students'] if timeline_summary else 0,
        'overallAvgScore': round(float(timeline_summary['avg_score']), 2) if timeline_summary and timeline_summary['avg_score'] else 0,
        'topStudents': [
            {
                'studentNumber': s['student_number'],
                'name': s['real_name'],
                'avgScore': _json_float(s.get('avg_score')),
                'recordCount': int(s.get('record_count') or 0),
            }
            for s in top_students
        ]
    }
