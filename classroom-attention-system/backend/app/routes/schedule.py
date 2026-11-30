"""课程表 CRUD（教师个人课表）+ 单次课程的学生专注度聚合。

数据模型：周重复 —— 星期(1-7) + 节次区间(1-12) + 生效起止日期。
每条课表绑定一个班级（Classrooms），点击课程即可下钻到该班该次课的各学生专注度数据。
"""
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, g, jsonify, request

from app.database import execute_insert, execute_one, execute_query, execute_update
from app.services.attention_scoring import attention_level_from_score, attention_thresholds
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
