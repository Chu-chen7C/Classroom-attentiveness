"""系统管理员接口：教师账号、教师档案与行政班级分配。"""
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, g, jsonify, request

from app.config import Config
from app.database import execute_insert, execute_one, execute_query, execute_update
from app.services.audit import log_action
from app.utils.auth import (
    admin_required,
    csrf_check,
    decode_token,
    generate_token,
    hash_password,
)

admin_bp = Blueprint('admin', __name__)


def _cookie_options() -> Dict[str, Any]:
    return {
        'httponly': True,
        'secure': bool(getattr(Config, 'COOKIE_SECURE', False)),
        'samesite': getattr(Config, 'COOKIE_SAMESITE', 'Lax') or 'Lax',
        'domain': getattr(Config, 'COOKIE_DOMAIN', None) or None,
        'path': getattr(Config, 'COOKIE_PATH', '/') or '/',
        'max_age': int(getattr(Config, 'JWT_EXPIRATION_HOURS', 24)) * 3600,
    }


def _serialize_teacher(row: Dict[str, Any], classrooms: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        'id': str(row['id']),
        'username': row['username'],
        'name': row['real_name'],
        'employeeNumber': row['employee_number'] or row['username'],
        'position': row['position'] or '',
        'age': int(row['age']) if row['age'] is not None else None,
        'active': bool(row['is_active']),
        'mustChangePassword': bool(row['must_change_password']),
        'lastLogin': row['last_login'].isoformat(timespec='seconds') if row['last_login'] else None,
        'classrooms': classrooms,
    }


def _classrooms_by_teacher() -> Dict[int, List[Dict[str, Any]]]:
    rows = execute_query(
        'SELECT id, name, teacher_id FROM Classrooms ORDER BY created_at DESC'
    ) or []
    mapping: Dict[int, List[Dict[str, Any]]] = {}
    for row in rows:
        mapping.setdefault(int(row['teacher_id']), []).append({
            'id': str(row['id']),
            'name': row['name'],
        })
    return mapping


def _validate_teacher(
    data: Any,
    existing: Optional[Dict[str, Any]] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    if not isinstance(data, dict):
        return None, '无效的请求数据'

    employee = str(data.get('employeeNumber') or '').strip()
    name = str(data.get('name') or '').strip()
    if existing is None:
        if not employee:
            return None, '教师工号不能为空'
        if not name:
            return None, '教师姓名不能为空'
        password = str(data.get('password') or '')
        if len(password) < 8:
            return None, '初始密码至少 8 位'
    else:
        employee = employee or str(existing['username'] or '')
        name = name or str(existing['real_name'] or '')
        password = None

    if len(employee) > 50:
        return None, '教师工号不能超过 50 字'
    if len(name) > 50:
        return None, '教师姓名不能超过 50 字'

    position = str(data.get('position') or '').strip()[:50]
    age_value = data.get('age')
    age = None
    if age_value not in (None, ''):
        try:
            age = int(age_value)
        except (TypeError, ValueError):
            return None, '年龄必须是数字'
        if not 18 <= age <= 100:
            return None, '年龄需在 18-100 之间'

    return {
        'employee_number': employee,
        'name': name,
        'position': position,
        'age': age,
        'password': password,
    }, None


def _employee_taken(employee: str, exclude_id: Optional[int] = None) -> bool:
    sql = 'SELECT id FROM Users WHERE (username = ? OR employee_number = ?)'
    params: List[Any] = [employee, employee]
    if exclude_id is not None:
        sql += ' AND id <> ?'
        params.append(exclude_id)
    return bool(execute_one(sql, tuple(params)))


def _assign_classes(teacher_id: int, classroom_ids: Any) -> List[int]:
    ids: List[int] = []
    for value in classroom_ids or []:
        try:
            class_id = int(value)
        except (TypeError, ValueError):
            continue
        if class_id not in ids:
            ids.append(class_id)
    if not ids:
        return []
    placeholders = ','.join('?' for _ in ids)
    rows = execute_query(
        f'SELECT id FROM Classrooms WHERE id IN ({placeholders})',
        tuple(ids),
    ) or []
    valid = [int(row['id']) for row in rows]
    for class_id in valid:
        execute_update(
            'UPDATE Classrooms SET teacher_id = ?, updated_at = GETDATE() WHERE id = ?',
            (teacher_id, class_id),
        )
    return valid


@admin_bp.route('/teachers', methods=['GET'])
@admin_required
def list_teachers():
    rows = execute_query(
        """SELECT id, username, real_name, employee_number, position, age,
                  is_active, must_change_password, last_login
           FROM Users WHERE role = 'teacher'
           ORDER BY created_at DESC"""
    ) or []
    mapping = _classrooms_by_teacher()
    return jsonify([_serialize_teacher(row, mapping.get(int(row['id']), [])) for row in rows])


@admin_bp.route('/teachers', methods=['POST'])
@admin_required
def create_teacher():
    data = request.get_json(silent=True) or {}
    payload, error = _validate_teacher(data)
    if error:
        return jsonify({'error': error, 'code': 400}), 400
    if _employee_taken(payload['employee_number']):
        return jsonify({'error': '该教师工号已被使用', 'code': 409}), 409

    teacher_id = execute_insert(
        """INSERT INTO Users
               (username, password_hash, real_name, role,
                employee_number, position, age, must_change_password)
           VALUES (?, ?, ?, 'teacher', ?, ?, ?, 1)""",
        (
            payload['employee_number'],
            hash_password(payload['password']),
            payload['name'],
            payload['employee_number'],
            payload['position'],
            payload['age'],
        ),
    )
    assigned = _assign_classes(teacher_id, data.get('classroomIds'))
    log_action(
        'admin.teacher.create',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='teacher',
        target_id=teacher_id,
        detail=f"employee={payload['employee_number']}, classes={len(assigned)}",
    )
    row = execute_one(
        'SELECT * FROM Users WHERE id = ?', (teacher_id,)
    )
    mapping = _classrooms_by_teacher()
    return jsonify({
        'message': '教师账号已创建',
        'teacher': _serialize_teacher(row, mapping.get(int(teacher_id), [])),
    }), 201


@admin_bp.route('/teachers/<int:teacher_id>', methods=['PUT'])
@admin_required
def update_teacher(teacher_id: int):
    existing = execute_one(
        "SELECT * FROM Users WHERE id = ? AND role = 'teacher'", (teacher_id,)
    )
    if not existing:
        return jsonify({'error': '教师不存在', 'code': 404}), 404

    data = request.get_json(silent=True) or {}
    payload, error = _validate_teacher(data, existing)
    if error:
        return jsonify({'error': error, 'code': 400}), 400
    if _employee_taken(payload['employee_number'], exclude_id=teacher_id):
        return jsonify({'error': '该教师工号已被使用', 'code': 409}), 409

    execute_update(
        """UPDATE Users SET username = ?, employee_number = ?, real_name = ?,
                  position = ?, age = ?, updated_at = GETDATE()
           WHERE id = ?""",
        (
            payload['employee_number'],
            payload['employee_number'],
            payload['name'],
            payload['position'],
            payload['age'],
            teacher_id,
        ),
    )
    assigned = _assign_classes(teacher_id, data.get('classroomIds')) if 'classroomIds' in data else []
    log_action(
        'admin.teacher.update',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='teacher',
        target_id=teacher_id,
        detail=f"employee={payload['employee_number']}, classes={len(assigned)}",
    )
    row = execute_one('SELECT * FROM Users WHERE id = ?', (teacher_id,))
    mapping = _classrooms_by_teacher()
    return jsonify({
        'message': '教师信息已更新',
        'teacher': _serialize_teacher(row, mapping.get(teacher_id, [])),
    })


@admin_bp.route('/teachers/<int:teacher_id>/password', methods=['POST'])
@admin_required
def reset_teacher_password(teacher_id: int):
    existing = execute_one(
        "SELECT id FROM Users WHERE id = ? AND role = 'teacher'", (teacher_id,)
    )
    if not existing:
        return jsonify({'error': '教师不存在', 'code': 404}), 404
    data = request.get_json(silent=True) or {}
    password = str(data.get('password') or '')
    if len(password) < 8:
        return jsonify({'error': '新密码至少 8 位', 'code': 400}), 400
    execute_update(
        'UPDATE Users SET password_hash = ?, must_change_password = 1 WHERE id = ?',
        (hash_password(password), teacher_id),
    )
    log_action(
        'admin.teacher.reset_password',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='teacher',
        target_id=teacher_id,
    )
    return jsonify({'message': '教师密码已重置'})


@admin_bp.route('/teachers/<int:teacher_id>/status', methods=['POST'])
@admin_required
def set_teacher_status(teacher_id: int):
    existing = execute_one(
        "SELECT id FROM Users WHERE id = ? AND role = 'teacher'", (teacher_id,)
    )
    if not existing:
        return jsonify({'error': '教师不存在', 'code': 404}), 404
    data = request.get_json(silent=True) or {}
    active = bool(data.get('active'))
    execute_update(
        'UPDATE Users SET is_active = ? WHERE id = ?',
        (1 if active else 0, teacher_id),
    )
    log_action(
        'admin.teacher.enable' if active else 'admin.teacher.disable',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='teacher',
        target_id=teacher_id,
    )
    return jsonify({'message': '教师账号已启用' if active else '教师账号已停用', 'active': active})


@admin_bp.route('/teachers/<int:teacher_id>/classrooms', methods=['POST'])
@admin_required
def assign_teacher_classrooms(teacher_id: int):
    existing = execute_one(
        "SELECT id FROM Users WHERE id = ? AND role = 'teacher'", (teacher_id,)
    )
    if not existing:
        return jsonify({'error': '教师不存在', 'code': 404}), 404
    data = request.get_json(silent=True) or {}
    assigned = _assign_classes(teacher_id, data.get('classroomIds'))
    log_action(
        'admin.teacher.assign_classrooms',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='teacher',
        target_id=teacher_id,
        detail=f'assigned={len(assigned)}',
    )
    mapping = _classrooms_by_teacher()
    return jsonify({
        'message': f'已分配 {len(assigned)} 个行政班级',
        'classrooms': mapping.get(teacher_id, []),
    })


@admin_bp.route('/classrooms', methods=['GET'])
@admin_required
def list_classrooms():
    rows = execute_query(
        """SELECT c.id, c.name, c.course_type, c.student_count, c.status,
                  c.teacher_id, u.real_name AS teacher_name
           FROM Classrooms c
           LEFT JOIN Users u ON u.id = c.teacher_id
           ORDER BY c.created_at DESC"""
    ) or []
    return jsonify([{
        'id': str(row['id']),
        'name': row['name'],
        'courseType': row['course_type'] or '',
        'studentCount': int(row['student_count'] or 0),
        'status': row['status'] or 'ongoing',
        'teacherId': str(row['teacher_id']) if row['teacher_id'] else None,
        'teacherName': row['teacher_name'] or '',
    } for row in rows])


@admin_bp.route('/classrooms', methods=['POST'])
@admin_required
def create_classroom():
    data = request.get_json(silent=True) or {}
    name = str(data.get('name') or '').strip()
    if not name:
        return jsonify({'error': '班级名称不能为空', 'code': 400}), 400
    try:
        teacher_id = int(data.get('teacherId'))
    except (TypeError, ValueError):
        return jsonify({'error': '请选择班主任（教师）', 'code': 400}), 400
    teacher = execute_one(
        "SELECT id FROM Users WHERE id = ? AND role = 'teacher'", (teacher_id,)
    )
    if not teacher:
        return jsonify({'error': '教师不存在', 'code': 404}), 404

    classroom_id = execute_insert(
        """INSERT INTO Classrooms (name, description, teacher_id, course_type, status)
           VALUES (?, ?, ?, ?, 'ongoing')""",
        (
            name[:100],
            str(data.get('description') or '').strip()[:500],
            teacher_id,
            str(data.get('courseType') or '').strip()[:50],
        ),
    )
    log_action(
        'admin.classroom.create',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='classroom',
        target_id=classroom_id,
        detail=f'teacher={teacher_id}',
    )
    return jsonify({'message': '班级已创建', 'classroomId': str(classroom_id)}), 201


@admin_bp.route('/stats', methods=['GET'])
@admin_required
def stats():
    teachers = execute_one("SELECT COUNT(*) AS c FROM Users WHERE role = 'teacher'") or {}
    classrooms = execute_one('SELECT COUNT(*) AS c FROM Classrooms') or {}
    students = execute_one('SELECT COUNT(*) AS c FROM Students') or {}
    return jsonify({
        'teachers': int(teachers.get('c') or 0),
        'classrooms': int(classrooms.get('c') or 0),
        'students': int(students.get('c') or 0),
    })


@admin_bp.route('/teachers/<int:teacher_id>/impersonate', methods=['POST'])
@admin_required
def impersonate_teacher(teacher_id: int):
    """管理员以教师身份进入教师视图（签发教师令牌，管理员令牌另存）。"""
    teacher = execute_one(
        """SELECT id, username, real_name FROM Users
           WHERE id = ? AND role = 'teacher' AND is_active = 1""",
        (teacher_id,),
    )
    if not teacher:
        return jsonify({'error': '教师不存在或已停用', 'code': 404}), 404

    token = generate_token(int(teacher['id']), teacher['username'], 'teacher')
    response = jsonify({
        'message': '已切换到教师视图',
        'user': {
            'id': str(teacher['id']),
            'username': teacher['username'],
            'realName': teacher['real_name'],
            'role': 'teacher',
        },
    })
    response.set_cookie('access_token', token, **_cookie_options())
    log_action(
        'admin.teacher.impersonate',
        teacher_id=int(g.current_user['user_id']),
        actor_role='admin',
        target_type='teacher',
        target_id=teacher_id,
    )
    return response


@admin_bp.route('/exit-impersonation', methods=['POST'])
def exit_impersonation():
    """从教师视图返回管理员会话。"""
    token = request.cookies.get('admin_access_token')
    if not token:
        return jsonify({'error': '未找到管理员会话，请重新登录管理员账号', 'code': 401}), 401
    decoded = decode_token(token)
    if 'error' in decoded or decoded.get('role') != 'admin':
        return jsonify({'error': '管理员会话已失效，请重新登录', 'code': 401}), 401
    if not csrf_check():
        return jsonify({'error': 'CSRF token missing or invalid', 'code': 403}), 403

    admin = execute_one(
        'SELECT id, username, real_name FROM Users WHERE id = ?',
        (int(decoded['user_id']),),
    )
    if not admin:
        return jsonify({'error': '管理员账号不存在', 'code': 404}), 404

    response = jsonify({
        'message': '已返回管理员视图',
        'user': {
            'id': str(admin['id']),
            'username': admin['username'],
            'realName': admin['real_name'],
            'role': 'admin',
        },
    })
    response.set_cookie('access_token', token, **_cookie_options())
    return response
