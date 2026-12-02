"""课程表 CRUD（教师个人课表）+ 单次课程的学生专注度聚合。

数据模型：周重复 —— 星期(1-7) + 节次区间(1-12) + 生效起止日期。
每条课表绑定一个班级（Classrooms），点击课程即可下钻到该班该次课的各学生专注度数据。
"""
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple
import statistics

from flask import Blueprint, g, jsonify, request

from app.database import execute_insert, execute_one, execute_query, execute_update
from app.services.attention_scoring import attention_level_from_score, attention_thresholds
from app.services.audit import log_action
from app.utils.auth import teacher_required

schedule_bp = Blueprint('schedule', __name__)

_MAX_COURSE_LEN = 100
_MAX_TEXT_LEN = 100

# 第 1–12 节的本地时间（与前端 SECTION_TIMES 保持一致）
SECTION_TIMES: Dict[int, Tuple[time, time]] = {
    1: (time(8, 0), time(8, 45)),
    2: (time(8, 55), time(9, 40)),
    3: (time(10, 0), time(10, 45)),
    4: (time(10, 55), time(11, 40)),
    5: (time(14, 0), time(14, 45)),
    6: (time(14, 55), time(15, 40)),
    7: (time(16, 0), time(16, 45)),
    8: (time(16, 55), time(17, 40)),
    9: (time(19, 0), time(19, 45)),
    10: (time(19, 55), time(20, 40)),
    11: (time(20, 50), time(21, 35)),
    12: (time(21, 45), time(22, 30)),
}

_STATE_LABELS = {
    'looking_forward': '正视前方',
    'looking_left': '向左看',
    'looking_right': '向右看',
    'head_up': '抬头',
    'head_down': '低头',
    'eyes_closed': '闭眼',
    'eyes_closed_both': '双眼闭合',
    'eyes_closed_single': '单眼闭合',
    'frowning': '皱眉',
    'mouth_open': '张嘴',
    'low_light': '光线不足',
}

# 视为「非专注」的状态（用于连续走神事件）
_LOW_STATES = {'head_down', 'eyes_closed', 'eyes_closed_both', 'eyes_closed_single'}

# 回退数据源 AttentionData 的姿态字段 → 展示名
_POSTURE_LABELS = {
    'forward_sitting': '正视前方',
    'turn_side': '侧身',
    'obvious_side': '明显转头',
    'lie_on_desk': '趴桌',
}

_LEVEL_LABELS = {'high': '高专注', 'medium': '中等', 'low': '偏低', 'none': '无数据'}


def _parse_date(value: Any, field: str) -> Optional[date]:
    if value in (None, ''):
        return None
    text = str(value).strip()[:10]
    try:
        return datetime.strptime(text, '%Y-%m-%d').date()
    except ValueError:
        raise ValueError(f'{field}格式应为 YYYY-MM-DD')


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        value = value.date()
    return value.isoformat() if isinstance(value, date) else None


def _serialize(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        'id': str(row['id']),
        'courseName': row['course_name'],
        'lecturer': row.get('lecturer') or '',
        'location': row.get('location') or '',
        'classroomId': str(row['classroom_id']),
        'classroomName': row.get('classroom_name') or '',
        'weekday': int(row['weekday']),
        'sectionStart': int(row['section_start']),
        'sectionEnd': int(row['section_end']),
        'startDate': _iso(row['start_date']),
        'endDate': _iso(row['end_date']),
        'color': row.get('color') or '',
    }


def _fetch_one(schedule_id: int, teacher_id: int) -> Optional[Dict[str, Any]]:
    return execute_one(
        """SELECT s.*, c.name AS classroom_name
           FROM ClassSchedules s
           JOIN Classrooms c ON c.id = s.classroom_id
           WHERE s.id = ? AND s.teacher_id = ?""",
        (schedule_id, teacher_id),
    )


def _validate(data: Any, teacher_id: int) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(data, dict):
        return None, '无效的请求数据'

    course_name = (data.get('courseName') or '').strip()
    if not course_name:
        return None, '课程名称不能为空'
    if len(course_name) > _MAX_COURSE_LEN:
        return None, f'课程名称不能超过 {_MAX_COURSE_LEN} 字'

    try:
        classroom_id = int(data.get('classroomId'))
    except (TypeError, ValueError):
        return None, '请选择班级'

    classroom = execute_one(
        'SELECT id FROM Classrooms WHERE id = ? AND teacher_id = ?',
        (classroom_id, teacher_id),
    )
    if not classroom:
        return None, '班级不存在或无权访问'

    try:
        weekday = int(data.get('weekday'))
        section_start = int(data.get('sectionStart'))
        section_end = int(data.get('sectionEnd'))
    except (TypeError, ValueError):
        return None, '星期或节次无效'

    if not 1 <= weekday <= 7:
        return None, '星期必须在 1-7 之间'
    if not 1 <= section_start <= section_end <= 12:
        return None, '节次范围必须在 1-12 之间且结束节不早于开始节'

    try:
        start_date = _parse_date(data.get('startDate'), '开始日期')
        end_date = _parse_date(data.get('endDate'), '结束日期')
    except ValueError as exc:
        return None, str(exc)
    if start_date is None:
        return None, '请选择课程生效开始日期'
    if end_date is not None and end_date < start_date:
        return None, '结束日期不能早于开始日期'

    return {
        'course_name': course_name,
        'lecturer': (data.get('lecturer') or '').strip()[:_MAX_TEXT_LEN],
        'location': (data.get('location') or '').strip()[:_MAX_TEXT_LEN],
        'classroom_id': classroom_id,
        'weekday': weekday,
        'section_start': section_start,
        'section_end': section_end,
        'start_date': start_date,
        'end_date': end_date,
        'color': (data.get('color') or '').strip()[:20],
    }, None


def _find_conflict(
    teacher_id: int,
    payload: Dict[str, Any],
    exclude_id: Optional[int] = None,
) -> Optional[Dict[str, Any]]:
    """同一教师、同星期、节次与日期范围重叠的课程视为冲突。"""
    sql = """SELECT TOP 1 id, course_name, weekday, section_start, section_end
             FROM ClassSchedules
             WHERE teacher_id = ?
               AND weekday = ?
               AND section_start <= ?
               AND section_end >= ?
               AND start_date <= COALESCE(?, '9999-12-31')
               AND COALESCE(end_date, '9999-12-31') >= ?"""
    params: List[Any] = [
        teacher_id,
        payload['weekday'],
        payload['section_end'],
        payload['section_start'],
        payload['end_date'],
        payload['start_date'],
    ]
    if exclude_id is not None:
        sql += ' AND id <> ?'
        params.append(exclude_id)
    return execute_one(sql, tuple(params))


@schedule_bp.route('', methods=['GET'])
@teacher_required
def list_schedules():
    teacher_id = g.current_user['user_id']
    sql = """SELECT s.*, c.name AS classroom_name
             FROM ClassSchedules s
             JOIN Classrooms c ON c.id = s.classroom_id
             WHERE s.teacher_id = ?"""
    params = [teacher_id]

    classroom_id = request.args.get('classroomId')
    if classroom_id:
        try:
            sql += ' AND s.classroom_id = ?'
            params.append(int(classroom_id))
        except (TypeError, ValueError):
            return jsonify({'error': 'classroomId 无效', 'code': 400}), 400

    sql += ' ORDER BY s.weekday, s.section_start, s.course_name'
    rows = execute_query(sql, tuple(params))
    return jsonify([_serialize(row) for row in rows])


@schedule_bp.route('', methods=['POST'])
@teacher_required
def create_schedule():
    teacher_id = g.current_user['user_id']
    payload, error = _validate(request.get_json(silent=True), teacher_id)
    if error:
        return jsonify({'error': error, 'code': 400}), 400

    conflict = _find_conflict(teacher_id, payload)
    if conflict:
        weekday_labels = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
        return jsonify({
            'error': (
                f"时间冲突：与「{conflict['course_name']}」"
                f"（{weekday_labels[int(conflict['weekday'])]} 第 "
                f"{conflict['section_start']}-{conflict['section_end']} 节）重叠"
            ),
            'code': 409,
        }), 409

    schedule_id = execute_insert(
        """INSERT INTO ClassSchedules
           (teacher_id, classroom_id, course_name, lecturer, location,
            weekday, section_start, section_end, start_date, end_date, color)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            teacher_id,
            payload['classroom_id'],
            payload['course_name'],
            payload['lecturer'],
            payload['location'],
            payload['weekday'],
            payload['section_start'],
            payload['section_end'],
            payload['start_date'],
            payload['end_date'],
            payload['color'],
        ),
    )

    row = _fetch_one(schedule_id, teacher_id)
    return jsonify({'message': '课程已添加', 'schedule': _serialize(row)}), 201


@schedule_bp.route('/<int:schedule_id>', methods=['PUT'])
@teacher_required
def update_schedule(schedule_id: int):
    teacher_id = g.current_user['user_id']
    existing = _fetch_one(schedule_id, teacher_id)
    if not existing:
        return jsonify({'error': '课程不存在或无权修改', 'code': 404}), 404

    payload, error = _validate(request.get_json(silent=True), teacher_id)
    if error:
        return jsonify({'error': error, 'code': 400}), 400

    conflict = _find_conflict(teacher_id, payload, exclude_id=schedule_id)
    if conflict:
        weekday_labels = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
        return jsonify({
            'error': (
                f"时间冲突：与「{conflict['course_name']}」"
                f"（{weekday_labels[int(conflict['weekday'])]} 第 "
                f"{conflict['section_start']}-{conflict['section_end']} 节）重叠"
            ),
            'code': 409,
        }), 409

    execute_update(
        """UPDATE ClassSchedules
           SET classroom_id = ?, course_name = ?, lecturer = ?, location = ?,
               weekday = ?, section_start = ?, section_end = ?,
               start_date = ?, end_date = ?, color = ?, updated_at = GETDATE()
           WHERE id = ? AND teacher_id = ?""",
        (
            payload['classroom_id'],
            payload['course_name'],
            payload['lecturer'],
            payload['location'],
            payload['weekday'],
            payload['section_start'],
            payload['section_end'],
            payload['start_date'],
            payload['end_date'],
            payload['color'],
            schedule_id,
            teacher_id,
        ),
    )

    row = _fetch_one(schedule_id, teacher_id)
    return jsonify({'message': '课程已更新', 'schedule': _serialize(row)})


@schedule_bp.route('/<int:schedule_id>', methods=['DELETE'])
@teacher_required
def delete_schedule(schedule_id: int):
    teacher_id = g.current_user['user_id']
    affected = execute_update(
        'DELETE FROM ClassSchedules WHERE id = ? AND teacher_id = ?',
        (schedule_id, teacher_id),
    )
    if not affected:
        return jsonify({'error': '课程不存在或无权删除', 'code': 404}), 404
    return jsonify({'message': '课程已删除'})


# ---------------------------------------------------------------------------
# 单次课程 · 每个学生的专注度聚合
# ---------------------------------------------------------------------------

def _utc_offset() -> timedelta:
    """服务器本地时间与 UTC 的偏移（用于比对 UTC 存储的 BehaviorDetail）。"""
    return datetime.now() - datetime.utcnow()


def _window(schedule: Dict[str, Any], day: date) -> Dict[str, Any]:
    start_time = SECTION_TIMES[int(schedule['section_start'])][0]
    end_time = SECTION_TIMES[int(schedule['section_end'])][1]
    local_start = datetime.combine(day, start_time)
    local_end = datetime.combine(day, end_time)
    offset = _utc_offset()
    return {
        'date': day.isoformat(),
        'startTime': start_time.strftime('%H:%M'),
        'endTime': end_time.strftime('%H:%M'),
        'startAt': local_start,
        'endAt': local_end,
        'utcStart': local_start - offset,
        'utcEnd': local_end - offset,
    }


def _student_rows(
    classroom_id: int,
    source: str,
    start: datetime,
    end: datetime,
) -> List[Dict[str, Any]]:
    """按学生聚合窗口内的数据；无记录的学生也会返回（samples=0）。"""
    if source == 'behavior':
        table, time_col = 'BehaviorDetail', 'recorded_at'
    else:
        table, time_col = 'AttentionData', 'timestamp'

    thresholds = attention_thresholds()
    high_min = thresholds['high_min']
    medium_min = thresholds['medium_min']

    sql = f"""
        SELECT s.id AS student_id, s.student_number, s.real_name,
               COUNT(x.id) AS samples,
               AVG(CAST(x.attention_score AS DECIMAL(9,4))) AS avg_score,
               SUM(CASE WHEN x.attention_score >= ? THEN 1 ELSE 0 END) AS high_count,
               SUM(CASE WHEN x.attention_score >= ? AND x.attention_score < ? THEN 1 ELSE 0 END)
                   AS medium_count,
               SUM(CASE WHEN x.attention_score < ? THEN 1 ELSE 0 END) AS low_count,
               MAX(x.{time_col}) AS last_at
        FROM Students s
        LEFT JOIN {table} x
               ON x.student_id = s.id
              AND x.classroom_id = ?
              AND x.{time_col} >= ?
              AND x.{time_col} <= ?
        WHERE s.classroom_id = ?
        GROUP BY s.id, s.student_number, s.real_name
    """
    return execute_query(
        sql,
        (high_min, medium_min, high_min, medium_min, classroom_id, start, end, classroom_id),
    )


def _dominant_states(
    classroom_id: int,
    start: datetime,
    end: datetime,
) -> Dict[int, str]:
    rows = execute_query(
        """SELECT student_id, state_type, COUNT(*) AS c
           FROM BehaviorDetail
           WHERE classroom_id = ?
             AND recorded_at >= ? AND recorded_at <= ?
             AND student_id IS NOT NULL
             AND state_type IS NOT NULL
           GROUP BY student_id, state_type""",
        (classroom_id, start, end),
    )
    best: Dict[int, Tuple[str, int]] = {}
    for row in rows:
        student_id = int(row['student_id'])
        count = int(row['c'])
        if student_id not in best or count > best[student_id][1]:
            best[student_id] = (row['state_type'], count)
    return {sid: _STATE_LABELS.get(value[0], value[0]) for sid, value in best.items()}


@schedule_bp.route('/<int:schedule_id>/data', methods=['GET'])
@teacher_required
def schedule_course_data(schedule_id: int):
    """返回某门课在指定日期、指定节次窗口内的逐学生专注度数据。"""
    teacher_id = g.current_user['user_id']
    schedule = _fetch_one(schedule_id, teacher_id)
    if not schedule:
        return jsonify({'error': '课程不存在或无权访问', 'code': 404}), 404

    date_text = request.args.get('date')
    if date_text:
        try:
            day = datetime.strptime(str(date_text)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date 格式应为 YYYY-MM-DD', 'code': 400}), 400
    else:
        today = date.today()
        day = today + timedelta(days=int(schedule['weekday']) - today.isoweekday())

    window = _window(schedule, day)
    classroom_id = int(schedule['classroom_id'])

    rows = _student_rows(classroom_id, 'behavior', window['utcStart'], window['utcEnd'])
    source = 'behavior'
    total_samples = sum(int(row['samples'] or 0) for row in rows)

    if total_samples == 0:
        # 兼容旧数据：BehaviorDetail 无记录时回退到本地时间存储的 AttentionData
        rows = _student_rows(classroom_id, 'attention', window['startAt'], window['endAt'])
        source = 'attention'
        total_samples = sum(int(row['samples'] or 0) for row in rows)

    dominant = (
        _dominant_states(classroom_id, window['utcStart'], window['utcEnd'])
        if source == 'behavior'
        else {}
    )
    offset = _utc_offset()

    students: List[Dict[str, Any]] = []
    for row in rows:
        samples = int(row['samples'] or 0)
        avg_score = float(row['avg_score']) if row['avg_score'] is not None else None
        high_count = int(row['high_count'] or 0)
        medium_count = int(row['medium_count'] or 0)
        low_count = int(row['low_count'] or 0)

        last_at = row['last_at']
        if last_at is not None:
            if source == 'behavior':
                last_at = last_at + offset
            last_iso = last_at.isoformat(timespec='seconds')
        else:
            last_iso = None

        students.append({
            'id': str(row['student_id']),
            'studentNumber': row['student_number'],
            'name': row['real_name'],
            'samples': samples,
            'avgScore': round(avg_score, 2) if avg_score is not None else None,
            'level': attention_level_from_score(avg_score) if avg_score is not None else 'none',
            'highCount': high_count,
            'mediumCount': medium_count,
            'lowCount': low_count,
            'highRate': round(high_count * 100.0 / samples, 1) if samples else 0.0,
            'lastRecordedAt': last_iso,
            'dominantState': dominant.get(int(row['student_id']), ''),
        })

    recorded = [s for s in students if s['samples'] > 0]
    recorded.sort(key=lambda s: (-(s['avgScore'] or 0.0), s['name']))
    empty = sorted((s for s in students if s['samples'] == 0), key=lambda s: s['name'])

    high_total = sum(s['highCount'] for s in students)
    medium_total = sum(s['mediumCount'] for s in students)
    low_total = sum(s['lowCount'] for s in students)
    weighted_avg = (
        sum((s['avgScore'] or 0.0) * s['samples'] for s in recorded) / total_samples
        if total_samples
        else None
    )

    bound_sessions = execute_query(
        """SELECT session_id, start_time, end_time, avg_attention_score, status
           FROM ClassSessions
           WHERE schedule_id = ? AND course_date = ?
           ORDER BY start_time DESC""",
        (schedule_id, window['date']),
    ) or []

    return jsonify({
        'schedule': _serialize(schedule),
        'window': {
            'date': window['date'],
            'startTime': window['startTime'],
            'endTime': window['endTime'],
            'startAt': window['startAt'].isoformat(timespec='seconds'),
            'endAt': window['endAt'].isoformat(timespec='seconds'),
        },
        'source': source,
        'boundSessions': [{
            'sessionId': row['session_id'],
            'startTime': row['start_time'].isoformat(timespec='seconds') if row['start_time'] else None,
            'endTime': row['end_time'].isoformat(timespec='seconds') if row['end_time'] else None,
            'avgScore': round(float(row['avg_attention_score']), 2) if row['avg_attention_score'] is not None else None,
            'status': row['status'],
        } for row in bound_sessions],
        'summary': {
            'students': len(students),
            'recordedStudents': len(recorded),
            'samples': total_samples,
            'avgScore': round(weighted_avg, 2) if weighted_avg is not None else None,
            'highCount': high_total,
            'mediumCount': medium_total,
            'lowCount': low_total,
            'highRate': round(high_total * 100.0 / total_samples, 1) if total_samples else 0.0,
            'mediumRate': round(medium_total * 100.0 / total_samples, 1) if total_samples else 0.0,
            'lowRate': round(low_total * 100.0 / total_samples, 1) if total_samples else 0.0,
        },
        'students': recorded + empty,
    })


# ---------------------------------------------------------------------------
# 单个学生 · 单次课程专注画像
# ---------------------------------------------------------------------------

def _source_tables(source: str) -> Tuple[str, str]:
    if source == 'behavior':
        return 'BehaviorDetail', 'recorded_at'
    return 'AttentionData', 'timestamp'


def _fetch_student_frames(
    classroom_id: int,
    student_id: int,
    source: str,
    start: datetime,
    end: datetime,
) -> List[Dict[str, Any]]:
    table, time_col = _source_tables(source)
    state_col = 'state_type' if source == 'behavior' else 'posture_type'
    return execute_query(
        f"""SELECT {time_col} AS ts, attention_score, attention_level,
                   {state_col} AS state, confidence
            FROM {table}
            WHERE classroom_id = ? AND student_id = ?
              AND {time_col} >= ? AND {time_col} <= ?
            ORDER BY {time_col}""",
        (classroom_id, student_id, start, end),
    )


def _class_window_stats(classroom_id: int, source: str, start: datetime, end: datetime) -> Dict[str, Any]:
    table, time_col = _source_tables(source)
    high_min = attention_thresholds()['high_min']
    row = execute_one(
        f"""SELECT COUNT(*) AS samples,
                   AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score,
                   SUM(CASE WHEN attention_score >= ? THEN 1 ELSE 0 END) AS high_count
            FROM {table}
            WHERE classroom_id = ? AND {time_col} >= ? AND {time_col} <= ?
              AND attention_score IS NOT NULL""",
        (high_min, classroom_id, start, end),
    )
    return row or {'samples': 0, 'avg_score': None, 'high_count': 0}


def _student_averages(
    classroom_id: int,
    source: str,
    start: datetime,
    end: datetime,
) -> List[Dict[str, Any]]:
    table, time_col = _source_tables(source)
    return execute_query(
        f"""SELECT student_id, AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score
            FROM {table}
            WHERE classroom_id = ? AND {time_col} >= ? AND {time_col} <= ?
              AND student_id IS NOT NULL
            GROUP BY student_id""",
        (classroom_id, start, end),
    )


def _student_window_avg(
    classroom_id: int,
    student_id: int,
    source: str,
    start: datetime,
    end: datetime,
) -> Dict[str, Any]:
    table, time_col = _source_tables(source)
    row = execute_one(
        f"""SELECT COUNT(*) AS samples, AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score
            FROM {table}
            WHERE classroom_id = ? AND student_id = ?
              AND {time_col} >= ? AND {time_col} <= ?""",
        (classroom_id, student_id, start, end),
    )
    return row or {'samples': 0, 'avg_score': None}


def _segments(series: List[Dict[str, Any]], predicate, min_len: int = 1) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    start_index = None
    for index, item in enumerate(series):
        matched = predicate(item)
        if matched and start_index is None:
            start_index = index
        elif not matched and start_index is not None:
            if index - start_index >= min_len:
                spans.append((start_index, index - 1))
            start_index = None
    if start_index is not None and len(series) - start_index >= min_len:
        spans.append((start_index, len(series) - 1))
    return spans


@schedule_bp.route('/<int:schedule_id>/students/<int:student_id>', methods=['GET'])
@teacher_required
def schedule_student_detail(schedule_id: int, student_id: int):
    """单个学生在某次课程时间窗内的专注画像（结论 / 曲线 / 行为 / 稳定性 / 对比 / 建议）。"""
    teacher_id = g.current_user['user_id']
    schedule = _fetch_one(schedule_id, teacher_id)
    if not schedule:
        return jsonify({'error': '课程不存在或无权访问', 'code': 404}), 404

    classroom_id = int(schedule['classroom_id'])
    student = execute_one(
        """SELECT id, student_number, real_name FROM Students
           WHERE id = ? AND classroom_id = ?""",
        (student_id, classroom_id),
    )
    if not student:
        return jsonify({'error': '该学生不属于此课程绑定的班级', 'code': 404}), 404

    date_text = request.args.get('date')
    if date_text:
        try:
            day = datetime.strptime(str(date_text)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date 格式应为 YYYY-MM-DD', 'code': 400}), 400
    else:
        today = date.today()
        day = today + timedelta(days=int(schedule['weekday']) - today.isoweekday())

    window = _window(schedule, day)
    offset = _utc_offset()
    thresholds = attention_thresholds()
    high_min = float(thresholds['high_min'])
    medium_min = float(thresholds['medium_min'])

    probe = execute_one(
        """SELECT COUNT(*) AS c FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?""",
        (classroom_id, window['utcStart'], window['utcEnd']),
    )
    source = 'behavior' if int((probe or {}).get('c') or 0) > 0 else 'attention'
    if source == 'behavior':
        src_start, src_end = window['utcStart'], window['utcEnd']
    else:
        src_start, src_end = window['startAt'], window['endAt']

    frames = _fetch_student_frames(classroom_id, student_id, source, src_start, src_end)

    def level_of(score: Optional[float]) -> str:
        if score is None:
            return 'none'
        if score >= high_min:
            return 'high'
        if score >= medium_min:
            return 'medium'
        return 'low'

    start_local = window['startAt']
    total_minutes = int((window['endAt'] - start_local).total_seconds() // 60) + 1
    buckets = [{'sum': 0.0, 'count': 0, 'states': {}} for _ in range(total_minutes)]

    for frame in frames:
        ts = frame['ts']
        ts_local = ts + offset if source == 'behavior' else ts
        index = int((ts_local - start_local).total_seconds() // 60)
        if index < 0 or index >= total_minutes:
            continue
        bucket = buckets[index]
        if frame['attention_score'] is not None:
            bucket['sum'] += float(frame['attention_score'])
            bucket['count'] += 1
        raw_state = frame.get('state')
        if raw_state:
            bucket['states'][raw_state] = bucket['states'].get(raw_state, 0) + 1

    series: List[Dict[str, Any]] = []
    scores: List[float] = []
    for index, bucket in enumerate(buckets):
        label = (start_local + timedelta(minutes=index)).strftime('%H:%M')
        score = round(bucket['sum'] / bucket['count'], 2) if bucket['count'] else None
        if score is not None:
            scores.append(score)
        raw_state = ''
        if bucket['states']:
            raw_state = max(bucket['states'].items(), key=lambda kv: kv[1])[0]
        if source == 'behavior':
            state_label = _STATE_LABELS.get(raw_state, raw_state)
        else:
            state_label = _POSTURE_LABELS.get(raw_state, raw_state)
        series.append({
            'minute': index,
            'label': label,
            'score': score,
            'level': level_of(score),
            'samples': bucket['count'],
            'stateKey': raw_state,
            'state': state_label,
        })

    covered_minutes = sum(1 for bucket in buckets if bucket['count'] > 0)
    coverage_rate = round(covered_minutes / total_minutes, 3) if total_minutes else 0.0

    high_minutes = sum(1 for item in series if item['level'] == 'high')
    medium_minutes = sum(1 for item in series if item['level'] == 'medium')
    low_minutes = sum(1 for item in series if item['level'] == 'low')

    low_spans = _segments(series, lambda item: item['score'] is not None and item['score'] < medium_min, 3)
    low_segments = []
    for start_index, end_index in low_spans:
        span_items = series[start_index:end_index + 1]
        span_scores = [item['score'] for item in span_items if item['score'] is not None]
        low_segments.append({
            'start': series[start_index]['label'],
            'end': series[end_index]['label'],
            'minutes': end_index - start_index + 1,
            'avgScore': round(sum(span_scores) / len(span_scores), 2) if span_scores else None,
        })
    low_segments.sort(key=lambda item: item['minutes'], reverse=True)

    focus_spans = _segments(series, lambda item: item['score'] is not None and item['score'] >= medium_min)
    longest_focus = max((end - start + 1 for start, end in focus_spans), default=0)

    # 连续低头 / 闭眼事件（仅 behavior 源有 state_type）
    events: List[Dict[str, Any]] = []
    if source == 'behavior':
        low_rows = [
            ((frame['ts'] + offset), frame['state'])
            for frame in frames
            if frame.get('state') in _LOW_STATES
        ]
        run_start = None
        last_ts = None
        runs: List[Tuple[datetime, datetime]] = []
        for ts_local, _state in low_rows:
            if last_ts is None or (ts_local - last_ts).total_seconds() > 20:
                if run_start is not None and last_ts is not None:
                    if (last_ts - run_start).total_seconds() >= 60:
                        runs.append((run_start, last_ts))
                run_start = ts_local
            last_ts = ts_local
        if run_start is not None and last_ts is not None and (last_ts - run_start).total_seconds() >= 60:
            runs.append((run_start, last_ts))
        runs.sort(key=lambda item: (item[1] - item[0]), reverse=True)
        for run_begin, run_end in runs[:3]:
            events.append({
                'type': 'head_down',
                'label': '持续低头/闭眼',
                'start': run_begin.strftime('%H:%M'),
                'end': run_end.strftime('%H:%M'),
                'minutes': round((run_end - run_begin).total_seconds() / 60, 1),
            })

    composition_counts: Dict[str, int] = {}
    for item in series:
        if not item['samples']:
            continue
        key = item['state'] or '未识别'
        composition_counts[key] = composition_counts.get(key, 0) + 1
    composition_total = sum(composition_counts.values())
    composition = [
        {'state': name, 'minutes': count, 'ratio': round(count / composition_total, 3)}
        for name, count in sorted(composition_counts.items(), key=lambda kv: kv[1], reverse=True)
    ] if composition_total else []

    avg_score = round(sum(scores) / len(scores), 2) if scores else None
    volatility = round(statistics.pstdev(scores), 2) if len(scores) >= 2 else 0.0
    confidences = [float(frame['confidence']) for frame in frames if frame.get('confidence') is not None]
    avg_confidence = round(sum(confidences) / len(confidences), 3) if confidences else None
    last_at = None
    if frames:
        last_raw = frames[-1]['ts']
        last_at = (last_raw + offset if source == 'behavior' else last_raw).isoformat(timespec='seconds')

    class_stats = _class_window_stats(classroom_id, source, src_start, src_end)
    class_avg = (
        round(float(class_stats['avg_score']), 2)
        if class_stats and class_stats.get('avg_score') is not None
        else None
    )
    class_samples = int((class_stats or {}).get('samples') or 0)
    class_high_rate = (
        round(int(class_stats.get('high_count') or 0) * 100.0 / class_samples, 1)
        if class_samples
        else 0.0
    )

    percentile = None
    if avg_score is not None:
        averages = _student_averages(classroom_id, source, src_start, src_end)
        if averages:
            not_worse = sum(1 for row in averages if float(row['avg_score']) <= avg_score)
            percentile = round(not_worse * 100.0 / len(averages), 0)

    # 近 5 周同一门课的趋势
    trend = []
    for weeks_ago in range(4, -1, -1):
        target_day = day - timedelta(days=7 * weeks_ago)
        target_window = _window(schedule, target_day)
        if source == 'behavior':
            target_start, target_end = target_window['utcStart'], target_window['utcEnd']
        else:
            target_start, target_end = target_window['startAt'], target_window['endAt']
        row = _student_window_avg(classroom_id, student_id, source, target_start, target_end)
        trend.append({
            'date': target_day.isoformat(),
            'label': target_day.strftime('%m-%d'),
            'avgScore': round(float(row['avg_score']), 2) if row.get('avg_score') is not None else None,
            'samples': int(row.get('samples') or 0),
        })

    # 结论与建议（规则生成，避免依赖外部模型时延）
    delta = round(avg_score - class_avg, 2) if (avg_score is not None and class_avg is not None) else None
    headline_parts = []
    if avg_score is not None:
        headline_parts.append(f"平均 {avg_score:.1f} 分（{_LEVEL_LABELS[level_of(avg_score)]}）")
        if delta is not None:
            headline_parts.append(f"{'高于' if delta >= 0 else '低于'}班级 {abs(delta):.1f} 分")
    else:
        headline_parts.append('本节未采集到该生数据')
    headline = '，'.join(headline_parts)

    detail_parts = []
    if low_segments:
        worst = low_segments[0]
        detail_parts.append(
            f"低专注主要集中在 {worst['start']}–{worst['end']}（{worst['minutes']} 分钟，均值 {worst['avgScore']}）"
        )
    if longest_focus:
        detail_parts.append(f"最长连续专注 {longest_focus} 分钟")
    if volatility >= 1.5:
        detail_parts.append(f"专注度波动较大（标准差 {volatility}）")
    elif scores:
        detail_parts.append('整体节奏较平稳')
    detail = '；'.join(detail_parts) if detail_parts else '暂无可分析的时间段数据'

    if coverage_rate < 0.6 and avg_score is not None:
        suggestion = '该生识别覆盖率偏低，结论仅供参考；建议先确认座位视野与人脸录入情况。'
    elif low_segments:
        worst = low_segments[0]
        suggestion = f"建议在 {worst['start']} 前后安排一次提问、板书或短暂讨论，打断持续低专注。"
    elif avg_score is not None:
        suggestion = '本节状态稳定，可维持当前节奏；如需提升，可在中后段增加互动。'
    else:
        suggestion = '本节课未采集到该生数据，无法给出建议。'

    return jsonify({
        'schedule': _serialize(schedule),
        'window': {
            'date': window['date'],
            'startTime': window['startTime'],
            'endTime': window['endTime'],
            'startAt': window['startAt'].isoformat(timespec='seconds'),
            'endAt': window['endAt'].isoformat(timespec='seconds'),
        },
        'student': {
            'id': str(student['id']),
            'studentNumber': student['student_number'],
            'name': student['real_name'],
        },
        'source': source,
        'summary': {
            'avgScore': avg_score,
            'level': level_of(avg_score),
            'samples': len(frames),
            'coverageRate': coverage_rate,
            'coveredMinutes': covered_minutes,
            'totalMinutes': total_minutes,
            'highMinutes': high_minutes,
            'mediumMinutes': medium_minutes,
            'lowMinutes': low_minutes,
            'distractCount': len(low_segments),
            'distractMinutes': sum(item['minutes'] for item in low_segments),
            'longestFocusMinutes': longest_focus,
            'volatility': volatility,
            'avgConfidence': avg_confidence,
            'lastRecordedAt': last_at,
        },
        'comparison': {
            'classAvg': class_avg,
            'classHighRate': class_high_rate,
            'delta': delta,
            'percentile': percentile,
        },
        'series': series,
        'composition': composition,
        'lowSegments': low_segments[:3],
        'events': events,
        'trend': trend,
        'insight': {
            'headline': headline,
            'detail': detail,
            'suggestion': suggestion,
        },
    })


# ---------------------------------------------------------------------------
# 课后报告（Excel 导出）
# ---------------------------------------------------------------------------

def _student_rows_for_report(
    classroom_id: int,
    source: str,
    start: datetime,
    end: datetime,
    high_min: float,
    medium_min: float,
) -> List[Dict[str, Any]]:
    """逐学生聚合，额外统计高/中/低各自覆盖的分钟数。"""
    table, time_col = _source_tables(source)
    minute_bucket = f"DATEADD(minute, DATEDIFF(minute, 0, x.{time_col}), 0)"
    sql = f"""
        SELECT s.id AS student_id, s.student_number, s.real_name,
               COUNT(x.id) AS samples,
               AVG(CAST(x.attention_score AS DECIMAL(9,4))) AS avg_score,
               COUNT(DISTINCT CASE WHEN x.attention_score >= ? THEN {minute_bucket} END) AS high_minutes,
               COUNT(DISTINCT CASE WHEN x.attention_score >= ? AND x.attention_score < ?
                    THEN {minute_bucket} END) AS medium_minutes,
               COUNT(DISTINCT CASE WHEN x.attention_score < ? THEN {minute_bucket} END) AS low_minutes,
               MAX(x.{time_col}) AS last_at
        FROM Students s
        LEFT JOIN {table} x
               ON x.student_id = s.id
              AND x.classroom_id = ?
              AND x.{time_col} >= ?
              AND x.{time_col} <= ?
        WHERE s.classroom_id = ?
        GROUP BY s.id, s.student_number, s.real_name
    """
    return execute_query(
        sql,
        (high_min, medium_min, high_min, medium_min, classroom_id, start, end, classroom_id),
    )


def _class_minute_series(
    classroom_id: int,
    source: str,
    start_local: datetime,
    end_local: datetime,
) -> List[Dict[str, Any]]:
    table, time_col = _source_tables(source)
    offset = _utc_offset()
    if source == 'behavior':
        start_db, end_db = start_local - offset, end_local - offset
    else:
        start_db, end_db = start_local, end_local

    rows = execute_query(
        f"""SELECT {time_col} AS ts, attention_score
            FROM {table}
            WHERE classroom_id = ? AND {time_col} >= ? AND {time_col} <= ?
              AND attention_score IS NOT NULL""",
        (classroom_id, start_db, end_db),
    )
    total_minutes = int((end_local - start_local).total_seconds() // 60) + 1
    buckets = [{'sum': 0.0, 'count': 0} for _ in range(total_minutes)]
    for row in rows:
        ts = row['ts']
        local_ts = ts + offset if source == 'behavior' else ts
        index = int((local_ts - start_local).total_seconds() // 60)
        if 0 <= index < total_minutes:
            buckets[index]['sum'] += float(row['attention_score'])
            buckets[index]['count'] += 1

    series = []
    for index, bucket in enumerate(buckets):
        label = (start_local + timedelta(minutes=index)).strftime('%H:%M')
        score = round(bucket['sum'] / bucket['count'], 2) if bucket['count'] else None
        series.append({'label': label, 'score': score})
    return series


@schedule_bp.route('/<int:schedule_id>/report', methods=['GET'])
@teacher_required
def schedule_course_report(schedule_id: int):
    """导出某门课某次课的课后报告（xlsx）。"""
    from io import BytesIO

    from flask import send_file

    from app.services.course_report import build_course_report_xlsx

    teacher_id = g.current_user['user_id']
    schedule = _fetch_one(schedule_id, teacher_id)
    if not schedule:
        return jsonify({'error': '课程不存在或无权访问', 'code': 404}), 404

    date_text = request.args.get('date')
    if date_text:
        try:
            day = datetime.strptime(str(date_text)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date 格式应为 YYYY-MM-DD', 'code': 400}), 400
    else:
        today = date.today()
        day = today + timedelta(days=int(schedule['weekday']) - today.isoweekday())

    window = _window(schedule, day)
    classroom_id = int(schedule['classroom_id'])
    offset = _utc_offset()
    thresholds = attention_thresholds()
    high_min = float(thresholds['high_min'])
    medium_min = float(thresholds['medium_min'])

    probe = execute_one(
        """SELECT COUNT(*) AS c FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?""",
        (classroom_id, window['utcStart'], window['utcEnd']),
    )
    source = 'behavior' if int((probe or {}).get('c') or 0) > 0 else 'attention'
    if source == 'behavior':
        src_start, src_end = window['utcStart'], window['utcEnd']
    else:
        src_start, src_end = window['startAt'], window['endAt']

    rows = _student_rows_for_report(
        classroom_id, source, src_start, src_end, high_min, medium_min,
    )
    dominant = (
        _dominant_states(classroom_id, window['utcStart'], window['utcEnd'])
        if source == 'behavior'
        else {}
    )

    students: List[Dict[str, Any]] = []
    for row in rows:
        samples = int(row['samples'] or 0)
        avg_score = float(row['avg_score']) if row['avg_score'] is not None else None
        high_minutes = int(row['high_minutes'] or 0)
        medium_minutes = int(row['medium_minutes'] or 0)
        low_minutes = int(row['low_minutes'] or 0)
        level_minutes = high_minutes + medium_minutes + low_minutes
        last_at = row['last_at']
        if last_at is not None and source == 'behavior':
            last_at = last_at + offset
        students.append({
            'studentNumber': row['student_number'],
            'name': row['real_name'],
            'samples': samples,
            'avgScore': round(avg_score, 2) if avg_score is not None else None,
            'level': attention_level_from_score(avg_score) if avg_score is not None else 'none',
            'highMinutes': high_minutes,
            'mediumMinutes': medium_minutes,
            'lowMinutes': low_minutes,
            'highRate': round(high_minutes * 100.0 / level_minutes, 1) if level_minutes else 0.0,
            'dominantState': dominant.get(int(row['student_id']), ''),
            'lastAt': last_at.strftime('%m-%d %H:%M') if last_at is not None else None,
        })

    students.sort(key=lambda item: (-(item['avgScore'] or 0.0), item['name']))
    recorded = [item for item in students if item['samples'] > 0]
    empty = [item for item in students if item['samples'] == 0]
    ordered_students = recorded + empty

    series = _class_minute_series(classroom_id, source, window['startAt'], window['endAt'])
    covered_minutes = sum(1 for item in series if item['score'] is not None)
    low_spans = _segments(
        series,
        lambda item: item['score'] is not None and item['score'] < medium_min,
        3,
    )
    low_segments = []
    for start_index, end_index in low_spans:
        span_scores = [item['score'] for item in series[start_index:end_index + 1] if item['score'] is not None]
        low_segments.append({
            'start': series[start_index]['label'],
            'end': series[end_index]['label'],
            'minutes': end_index - start_index + 1,
            'avgScore': round(sum(span_scores) / len(span_scores), 2) if span_scores else None,
        })
    low_segments.sort(key=lambda item: item['minutes'], reverse=True)

    total_samples = sum(item['samples'] for item in students)
    weighted_avg = (
        sum((item['avgScore'] or 0.0) * item['samples'] for item in recorded) / total_samples
        if total_samples else None
    )
    covered_scores = [item['score'] for item in series if item['score'] is not None]
    high_minutes_class = sum(1 for value in covered_scores if value >= high_min)
    summary = {
        'students': len(students),
        'recordedStudents': len(recorded),
        'samples': total_samples,
        'avgScore': round(weighted_avg, 2) if weighted_avg is not None else None,
        'highRate': round(high_minutes_class * 100.0 / len(covered_scores), 1) if covered_scores else 0.0,
        'coveredMinutes': covered_minutes,
        'totalMinutes': len(series),
    }

    interactions = execute_query(
        """SELECT i.*, (SELECT COUNT(*) FROM InteractionQuestions q WHERE q.interaction_id = i.id) AS question_count,
                  (SELECT COUNT(*) FROM InteractionResponses r WHERE r.interaction_id = i.id) AS response_count,
                  (SELECT COUNT(DISTINCT r.student_id) FROM InteractionResponses r
                     WHERE r.interaction_id = i.id) AS participant_count,
                  (SELECT ISNULL(SUM(r.score), 0) FROM InteractionResponses r
                     WHERE r.interaction_id = i.id) AS total_score
           FROM ClassInteractions i
           WHERE i.teacher_id = ? AND i.schedule_id = ? AND i.interaction_date = ?
           ORDER BY i.id""",
        (teacher_id, schedule_id, day),
    ) or []
    interaction_list = [{
        'title': item['title'],
        'questionCount': int(item['question_count'] or 0),
        'responseCount': int(item['response_count'] or 0),
        'participantCount': int(item['participant_count'] or 0),
        'totalScore': round(float(item['total_score'] or 0), 2),
    } for item in interactions]

    interaction_students: List[Dict[str, Any]] = []
    question_stats: List[Dict[str, Any]] = []
    if interactions:
        ids = [int(item['id']) for item in interactions]
        placeholders = ','.join('?' for _ in ids)
        interaction_students = execute_query(
            f"""SELECT st.real_name,
                       ISNULL(SUM(r.score), 0) AS score,
                       COUNT(r.id) AS answered,
                       SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct
                FROM InteractionResponses r
                JOIN Students st ON st.id = r.student_id
                JOIN InteractionQuestions q ON q.id = r.question_id
                WHERE r.interaction_id IN ({placeholders})
                  AND q.question_type <> 'poll'
                GROUP BY st.id, st.real_name
                ORDER BY score DESC""",
            tuple(ids),
        ) or []
        interaction_students = [{
            'name': item['real_name'],
            'score': round(float(item['score'] or 0), 2),
            'answered': int(item['answered'] or 0),
            'correct': int(item['correct'] or 0),
        } for item in interaction_students]

        question_rows = execute_query(
            f"""SELECT q.id, q.order_no, q.question_type, q.stem,
                       COUNT(r.id) AS attempts,
                       SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct_count
                FROM InteractionQuestions q
                LEFT JOIN InteractionResponses r ON r.question_id = q.id
                WHERE q.interaction_id IN ({placeholders})
                GROUP BY q.id, q.order_no, q.question_type, q.stem
                ORDER BY q.order_no""",
            tuple(ids),
        ) or []
        vote_rows = execute_query(
            f"""SELECT question_id, answer, COUNT(*) AS c
                FROM InteractionResponses
                WHERE interaction_id IN ({placeholders})
                GROUP BY question_id, answer""",
            tuple(ids),
        ) or []
        vote_counts = {}
        for item in vote_rows:
            vote_counts[(int(item['question_id']), item['answer'] or '')] = int(item['c'])

        for item in question_rows:
            stats = {
                'order': int(item['order_no']),
                'type': item['question_type'],
                'stem': item['stem'],
                'attempts': int(item['attempts'] or 0),
                'correctCount': int(item['correct_count'] or 0),
            }
            if item['question_type'] == 'poll':
                stats['votes'] = [
                    {'key': key, 'count': vote_counts.get((int(item['id']), key), 0)}
                    for key in ('A', 'B', 'C', 'D')
                ]
            question_stats.append(stats)

    weekday_labels = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']
    payload = {
        'course': {
            'courseName': schedule['course_name'],
            'classroomName': schedule.get('classroom_name') or '',
            'lecturer': schedule.get('lecturer') or '',
            'location': schedule.get('location') or '',
            'weekdayLabel': weekday_labels[int(schedule['weekday'])],
            'sectionLabel': f"第 {schedule['section_start']}"
                            + (f"-{schedule['section_end']} 节" if int(schedule['section_end']) > int(schedule['section_start']) else ' 节'),
        },
        'window': {
            'date': window['date'],
            'startTime': window['startTime'],
            'endTime': window['endTime'],
        },
        'summary': summary,
        'students': ordered_students,
        'lowSegments': low_segments[:3],
        'interactions': interaction_list,
        'interactionStudents': interaction_students,
        'questionStats': question_stats,
        'generatedAt': datetime.now().strftime('%Y-%m-%d %H:%M'),
    }

    content, filename = build_course_report_xlsx(payload)
    log_action(
        'report.export',
        teacher_id=teacher_id,
        actor_role='teacher',
        target_type='schedule',
        target_id=schedule_id,
        detail=f"date={window['date']}",
    )
    return send_file(
        BytesIO(content),
        as_attachment=True,
        download_name=filename,
        mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


# ---------------------------------------------------------------------------
# 数据可靠性 / 公平性
# ---------------------------------------------------------------------------

@schedule_bp.route('/<int:schedule_id>/quality', methods=['GET'])
@teacher_required
def schedule_course_quality(schedule_id: int):
    """某次课的数据质量：识别覆盖率、学生覆盖分布、画面区域差异、置信度。"""
    teacher_id = g.current_user['user_id']
    schedule = _fetch_one(schedule_id, teacher_id)
    if not schedule:
        return jsonify({'error': '课程不存在或无权访问', 'code': 404}), 404

    date_text = request.args.get('date')
    if date_text:
        try:
            day = datetime.strptime(str(date_text)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date 格式应为 YYYY-MM-DD', 'code': 400}), 400
    else:
        today = date.today()
        day = today + timedelta(days=int(schedule['weekday']) - today.isoweekday())

    window = _window(schedule, day)
    classroom_id = int(schedule['classroom_id'])
    offset = _utc_offset()
    total_minutes = int((window['endAt'] - window['startAt']).total_seconds() // 60) + 1

    frame_row = execute_one(
        """SELECT COUNT(*) AS frames,
                  SUM(CASE WHEN student_id IS NOT NULL THEN 1 ELSE 0 END) AS identified,
                  AVG(CAST(confidence AS FLOAT)) AS avg_confidence,
                  COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS covered_minutes
           FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?""",
        (classroom_id, window['utcStart'], window['utcEnd']),
    ) or {}

    frames = int(frame_row.get('frames') or 0)
    identified = int(frame_row.get('identified') or 0)
    avg_confidence = (
        round(float(frame_row['avg_confidence']), 3)
        if frame_row.get('avg_confidence') is not None else None
    )
    covered_minutes = int(frame_row.get('covered_minutes') or 0)
    coverage_rate = round(identified / frames, 3) if frames else 0.0

    student_rows = execute_query(
        """SELECT s.id, s.student_number, s.real_name,
                  COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, b.recorded_at), 0)) AS minutes,
                  COUNT(b.id) AS samples
           FROM Students s
           LEFT JOIN BehaviorDetail b
                  ON b.student_id = s.id
                 AND b.classroom_id = ?
                 AND b.recorded_at >= ? AND b.recorded_at <= ?
           WHERE s.classroom_id = ?
           GROUP BY s.id, s.student_number, s.real_name
           ORDER BY minutes ASC""",
        (classroom_id, window['utcStart'], window['utcEnd'], classroom_id),
    ) or []

    students = []
    low_coverage = []
    for row in student_rows:
        minutes = int(row['minutes'] or 0)
        rate = round(min(minutes, total_minutes) / total_minutes, 3) if total_minutes else 0.0
        item = {
            'id': str(row['id']),
            'studentNumber': row['student_number'],
            'name': row['real_name'],
            'minutes': minutes,
            'samples': int(row['samples'] or 0),
            'coverageRate': rate,
        }
        students.append(item)
        if rate < 0.5:
            low_coverage.append(item)

    region_rows = execute_query(
        """WITH frames AS (
               SELECT attention_score, face_y, student_id,
                      NTILE(3) OVER (ORDER BY face_y) AS band
               FROM BehaviorDetail
               WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?
                 AND student_id IS NOT NULL AND face_y IS NOT NULL
           )
           SELECT band, COUNT(*) AS frames,
                  AVG(CAST(attention_score AS FLOAT)) AS avg_score,
                  COUNT(DISTINCT student_id) AS students
           FROM frames GROUP BY band ORDER BY band""",
        (classroom_id, window['utcStart'], window['utcEnd']),
    ) or []
    band_labels = {1: '画面上部', 2: '画面中部', 3: '画面下部'}
    regions = [{
        'band': int(row['band']),
        'label': band_labels.get(int(row['band']), f"区域 {row['band']}"),
        'frames': int(row['frames'] or 0),
        'avgScore': round(float(row['avg_score']), 2) if row['avg_score'] is not None else None,
        'students': int(row['students'] or 0),
    } for row in region_rows]

    notes = []
    if frames == 0:
        notes.append('该时间段没有采集数据，无法评估数据质量。')
    else:
        if coverage_rate < 0.6:
            notes.append(f'整体识别覆盖率仅 {round(coverage_rate * 100)}%，结论仅供参考。')
        if len(low_coverage) > 0:
            notes.append(f'{len(low_coverage)} 名学生覆盖不足 50%，建议检查座位、遮挡与人脸录入。')
        if avg_confidence is not None and avg_confidence < 0.8:
            notes.append(f'平均识别置信度 {round(avg_confidence * 100)}%，画面质量可能偏低。')
        scored = [item for item in regions if item['avgScore'] is not None]
        if len(scored) >= 2:
            top = max(scored, key=lambda item: item['avgScore'])
            low = min(scored, key=lambda item: item['avgScore'])
            gap = round((top['avgScore'] or 0) - (low['avgScore'] or 0), 2)
            if gap >= 0.8:
                notes.append(
                    f'{low["label"]}平均 {low["avgScore"]} 分，比{top["label"]}低 {gap} 分，'
                    '可能存在视角或座位差异，建议调整摄像头俯仰角。'
                )

    return jsonify({
        'window': {
            'date': window['date'],
            'startTime': window['startTime'],
            'endTime': window['endTime'],
            'totalMinutes': total_minutes,
        },
        'summary': {
            'frames': frames,
            'identifiedFrames': identified,
            'coverageRate': coverage_rate,
            'avgConfidence': avg_confidence,
            'coveredMinutes': covered_minutes,
            'totalMinutes': total_minutes,
            'studentCount': len(students),
        },
        'students': students,
        'lowCoverageStudents': low_coverage[:8],
        'regions': regions,
        'notes': notes,
    })


# ---------------------------------------------------------------------------
# 专注 × 互动 关联
# ---------------------------------------------------------------------------

def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    count = len(xs)
    if count < 3:
        return None
    mean_x = sum(xs) / count
    mean_y = sum(ys) / count
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    denominator = (
        sum((x - mean_x) ** 2 for x in xs) * sum((y - mean_y) ** 2 for y in ys)
    ) ** 0.5
    if not denominator:
        return None
    return round(numerator / denominator, 2)


@schedule_bp.route('/<int:schedule_id>/engagement', methods=['GET'])
@teacher_required
def schedule_engagement(schedule_id: int):
    """课堂互动参与度与专注度的关联（样本较小时仅作参考）。"""
    teacher_id = g.current_user['user_id']
    schedule = _fetch_one(schedule_id, teacher_id)
    if not schedule:
        return jsonify({'error': '课程不存在或无权访问', 'code': 404}), 404

    date_text = request.args.get('date')
    if date_text:
        try:
            day = datetime.strptime(str(date_text)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date 格式应为 YYYY-MM-DD', 'code': 400}), 400
    else:
        today = date.today()
        day = today + timedelta(days=int(schedule['weekday']) - today.isoweekday())

    window = _window(schedule, day)
    classroom_id = int(schedule['classroom_id'])

    probe = execute_one(
        """SELECT COUNT(*) AS c FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?""",
        (classroom_id, window['utcStart'], window['utcEnd']),
    )
    source = 'behavior' if int((probe or {}).get('c') or 0) > 0 else 'attention'
    if source == 'behavior':
        src_start, src_end = window['utcStart'], window['utcEnd']
    else:
        src_start, src_end = window['startAt'], window['endAt']

    attention_rows = _student_rows(classroom_id, source, src_start, src_end)
    attention_map = {}
    for row in attention_rows:
        samples = int(row['samples'] or 0)
        if samples <= 0:
            continue
        attention_map[int(row['student_id'])] = {
            'avgScore': round(float(row['avg_score']), 2) if row['avg_score'] is not None else None,
            'samples': samples,
        }

    interaction_rows = execute_query(
        """SELECT st.id AS student_id, st.real_name,
                  COUNT(r.id) AS answered,
                  ISNULL(SUM(r.score), 0) AS score,
                  SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           JOIN ClassInteractions i ON i.id = r.interaction_id
           JOIN Students st ON st.id = r.student_id
           WHERE i.teacher_id = ? AND i.schedule_id = ? AND i.interaction_date = ?
             AND q.question_type <> 'poll'
           GROUP BY st.id, st.real_name""",
        (teacher_id, schedule_id, day),
    ) or []
    interaction_map = {
        int(row['student_id']): {
            'answered': int(row['answered'] or 0),
            'score': round(float(row['score'] or 0), 2),
            'correct': int(row['correct'] or 0),
        }
        for row in interaction_rows
    }

    names = {int(row['student_id']): row['real_name'] for row in attention_rows}
    series = []
    for student_id, metrics in attention_map.items():
        interaction = interaction_map.get(student_id) or {'answered': 0, 'score': 0.0, 'correct': 0}
        series.append({
            'studentId': str(student_id),
            'name': names.get(student_id, ''),
            'avgScore': metrics['avgScore'],
            'answered': interaction['answered'],
            'interactionScore': interaction['score'],
            'correct': interaction['correct'],
        })
    series.sort(key=lambda item: item['avgScore'] or 0, reverse=True)

    with_attention = [item for item in series if item['avgScore'] is not None]
    participants = [item for item in with_attention if item['answered'] > 0]
    non_participants = [item for item in with_attention if item['answered'] == 0]

    def _avg(items):
        return round(sum(item['avgScore'] for item in items) / len(items), 2) if items else None

    correlation_score = _pearson(
        [float(item['interactionScore']) for item in with_attention],
        [float(item['avgScore']) for item in with_attention],
    )
    correlation_answered = _pearson(
        [float(item['answered']) for item in with_attention],
        [float(item['avgScore']) for item in with_attention],
    )

    if not with_attention:
        insight = '该时间段没有可用的专注度数据，无法分析互动关联。'
    elif len(with_attention) < 3:
        insight = '样本过少，暂不做相关性结论；可多积累几节课后再看。'
    elif correlation_score is not None and correlation_score >= 0.3:
        insight = f'互动参与和专注度呈正相关（r={correlation_score}），参与越多的学生专注度越高。'
    elif correlation_score is not None and correlation_score <= -0.3:
        insight = f'互动参与和专注度呈负相关（r={correlation_score}），需结合学情进一步判断。'
    else:
        insight = '互动参与和专注度暂未呈现明显相关性，建议积累更多课堂数据。'

    return jsonify({
        'window': {
            'date': window['date'],
            'startTime': window['startTime'],
            'endTime': window['endTime'],
        },
        'source': source,
        'series': series,
        'summary': {
            'students': len(with_attention),
            'participants': len(participants),
            'nonParticipants': len(non_participants),
            'avgScoreWithInteraction': _avg(participants),
            'avgScoreWithoutInteraction': _avg(non_participants),
            'correlationScore': correlation_score,
            'correlationAnswered': correlation_answered,
        },
        'insight': insight,
    })
