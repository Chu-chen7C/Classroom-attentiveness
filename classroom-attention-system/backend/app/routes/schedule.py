"""课程表 CRUD（教师个人课表）。

数据模型：周重复 —— 星期(1-7) + 节次区间(1-12) + 生效起止日期。
每条课表绑定一个班级（Classrooms），点击课程即可下钻到该班该次课的专注度数据。
"""
from datetime import date, datetime
from typing import Any, Dict, Optional, Tuple

from flask import Blueprint, g, jsonify, request

from app.database import execute_insert, execute_one, execute_query, execute_update
from app.utils.auth import teacher_required

schedule_bp = Blueprint('schedule', __name__)

_MAX_COURSE_LEN = 100
_MAX_TEXT_LEN = 100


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
