from flask import Blueprint, request, jsonify, g, send_file
from datetime import datetime
from io import StringIO, BytesIO
import csv
from app.database import execute_query, execute_one, execute_insert, execute_update
from app.utils.auth import token_required, teacher_required

classroom_bp = Blueprint('classroom', __name__)


@classroom_bp.route('', methods=['GET'])
@token_required
def list_classrooms():
    role = g.current_user['role']
    user_id = g.current_user['user_id']

    if role == 'teacher':
        classrooms = execute_query(
            """SELECT c.id, c.name, c.description, c.student_count, c.course_type,
                      c.start_time, c.end_time, c.status, c.created_at
               FROM Classrooms c
               WHERE c.teacher_id = ?
               ORDER BY c.created_at DESC""",
            (user_id,)
        )
    else:
        classrooms = execute_query(
            """SELECT DISTINCT c.id, c.name, c.description, c.student_count, c.course_type,
                      c.start_time, c.end_time, c.status, c.created_at
               FROM Classrooms c
               JOIN Students s ON s.classroom_id = c.id
               JOIN Users u ON u.id = s.user_id AND u.id = ?
               ORDER BY c.created_at DESC""",
            (user_id,)
        )

    result = []
    for c in classrooms:
        result.append({
            'id': str(c['id']),
            'name': c['name'],
            'description': c['description'],
            'studentCount': c['student_count'],
            'courseType': c['course_type'],
            'startTime': _format_datetime(c['start_time']),
            'endTime': _format_datetime(c['end_time']),
            'status': c['status'],
            'createdAt': _format_datetime(c['created_at'])
        })

    return jsonify(result)


@classroom_bp.route('', methods=['POST'])
@teacher_required
def create_classroom():
    data = request.get_json()
    if not data.get('name'):
        return jsonify({'error': '班级名称不能为空', 'code': 400}), 400

    classroom_id = execute_insert(
        """INSERT INTO Classrooms (name, description, teacher_id, course_type, start_time, status)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            data['name'].strip(),
            data.get('description', ''),
            g.current_user['user_id'],
            data.get('courseType', ''),
            data.get('startTime') or None,
            'ongoing'
        )
    )

    return jsonify({
        'id': str(classroom_id),
        'message': '班级创建成功'
    }), 201


@classroom_bp.route('/<int:classroom_id>', methods=['PUT'])
@teacher_required
def update_classroom(classroom_id):
    data = request.get_json()

    classroom = execute_one("SELECT * FROM Classrooms WHERE id = ?", (classroom_id,))
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404
    if classroom['teacher_id'] != g.current_user['user_id']:
        return jsonify({'error': '无权限操作此班级', 'code': 403}), 403

    updates = []
    params = []
    updatable = {
        'name': 'name', 'description': 'description',
        'courseType': 'course_type', 'status': 'status',
        'startTime': 'start_time'
    }

    for key, col in updatable.items():
        if key in data:
            updates.append(f"{col} = ?")
            params.append(data[key])

    if not updates:
        return jsonify({'error': '没有要更新的字段', 'code': 400}), 400

    params.append(classroom_id)
    execute_update(f"UPDATE Classrooms SET {', '.join(updates)}, updated_at = GETDATE() WHERE id = ?", tuple(params))

    return jsonify({'message': '班级信息更新成功'})


@classroom_bp.route('/<int:classroom_id>', methods=['DELETE'])
@teacher_required
def delete_classroom(classroom_id):
    classroom = execute_one("SELECT * FROM Classrooms WHERE id = ?", (classroom_id,))
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404
    if classroom['teacher_id'] != g.current_user['user_id']:
        return jsonify({'error': '无权限删除此班级', 'code': 403}), 403

    # 先删除关联的历史数据（按依赖顺序）
    # 1. 删除行为详情数据
    execute_update(
        "DELETE FROM BehaviorDetail WHERE classroom_id = ?",
        (classroom_id,)
    )
    # 2. 删除专注度统计数据
    execute_update(
        "DELETE FROM FocusStatDaily WHERE classroom_id = ?",
        (classroom_id,)
    )
    # 3. 删除专注度数据
    execute_update(
        "DELETE FROM AttentionData WHERE classroom_id = ?",
        (classroom_id,)
    )
    # 4. 删除课堂会话数据
    execute_update(
        "DELETE FROM ClassSessions WHERE classroom_id = ?",
        (classroom_id,)
    )
    # 5. 删除学生数据
    execute_update("DELETE FROM Students WHERE classroom_id = ?", (classroom_id,))
    # 6. 最后删除班级
    execute_update("DELETE FROM Classrooms WHERE id = ?", (classroom_id,))

    return jsonify({'message': '班级及相关数据已删除'})


@classroom_bp.route('/stats/overview', methods=['GET'])
@token_required
def get_overview_stats():
    user_id = g.current_user['user_id']

    total_classes = execute_one(
        "SELECT COUNT(*) as cnt FROM Classrooms WHERE teacher_id = ?",
        (user_id,)
    )['cnt']

    total_students = execute_one(
        """SELECT COUNT(*) as cnt FROM Students s
           JOIN Classrooms c ON c.id = s.classroom_id
           WHERE c.teacher_id = ?""",
        (user_id,)
    )['cnt']

    avg_attention = execute_one(
        """SELECT ISNULL(AVG(attention_score), 0) as avg_score FROM AttentionData a
           JOIN Classrooms c ON c.id = a.classroom_id
           WHERE c.teacher_id = ? AND a.timestamp > DATEADD(day, -7, GETDATE())""",
        (user_id,)
    )['avg_score']

    recent_sessions = execute_query(
        """SELECT TOP 5 session_id, start_time, status, avg_attention_score
           FROM ClassSessions
           WHERE teacher_id = ?
           ORDER BY start_time DESC""",
        (user_id,)
    )

    high_rate = execute_one(
        """SELECT ISNULL(COUNT(DISTINCT student_id) * 100.0 /
              NULLIF((SELECT COUNT(DISTINCT student_id) FROM AttentionData a2
                     JOIN Classrooms c2 ON c2.id = a2.classroom_id
                     WHERE c2.teacher_id = ? AND a2.timestamp > DATEADD(day, -7, GETDATE())), 0), 0) as rate
           FROM AttentionData a
           JOIN Classrooms c ON c.id = a.classroom_id
           WHERE c.teacher_id = ? AND attention_level = 'high'
             AND a.timestamp > DATEADD(day, -7, GETDATE())""",
        (user_id, user_id)
    )['rate']

    return jsonify({
        'totalClasses': total_classes,
        'totalStudents': total_students,
        'avgAttentionScore': round(float(avg_attention), 2) if avg_attention else 0,
        'highAttentionRate': round(float(high_rate), 2) if high_rate else 0,
        'recentSessions': [{
            'sessionId': r['session_id'],
            'startTime': _format_datetime(r['start_time']),
            'status': r['status'],
            'avgAttentionScore': float(r['avg_attention_score']) if r['avg_attention_score'] else 0
        } for r in recent_sessions]
    })


@classroom_bp.route('/<int:classroom_id>/report/export', methods=['GET'])
@teacher_required
def export_classroom_report(classroom_id):
    classroom = execute_one("SELECT * FROM Classrooms WHERE id = ?", (classroom_id,))
    if not classroom:
        return jsonify({'error': '班级不存在', 'code': 404}), 404
    if classroom['teacher_id'] != g.current_user['user_id']:
        return jsonify({'error': '无权限导出该班级报告', 'code': 403}), 403

    start_date = request.args.get('startDate')
    end_date = request.args.get('endDate')

    date_filter_sql = ""
    date_filter_params = []
    if start_date:
        date_filter_sql += " AND ast.start_time >= ?"
        date_filter_params.append(start_date)
    if end_date:
        date_filter_sql += " AND ast.start_time < DATEADD(day, 1, ?)"
        date_filter_params.append(end_date)

    summary = execute_one(
        f"""SELECT COUNT(*) AS total_records,
                  AVG(ast.attention_score) AS avg_score,
                  SUM(CASE WHEN ast.attention_score >= 7 THEN 1 ELSE 0 END) AS high_count,
                  SUM(CASE WHEN ast.attention_score >= 4 AND ast.attention_score < 7 THEN 1 ELSE 0 END) AS medium_count,
                  SUM(CASE WHEN ast.attention_score < 4 THEN 1 ELSE 0 END) AS low_count
           FROM AttentionStateTimeline ast
           WHERE ast.classroom_id = ? {date_filter_sql}""",
        tuple([classroom_id, *date_filter_params])
    )

    students = execute_query(
        f"""SELECT s.student_number, s.real_name,
                  AVG(ast.attention_score) AS avg_score,
                  COUNT(*) AS record_count
           FROM Students s
           LEFT JOIN AttentionStateTimeline ast ON ast.student_id = s.id
                 AND ast.classroom_id = ? {date_filter_sql}
           WHERE s.classroom_id = ?
           GROUP BY s.student_number, s.real_name
           ORDER BY avg_score DESC""",
        tuple([classroom_id, *date_filter_params, classroom_id])
    )

    csv_buffer = StringIO()
    writer = csv.writer(csv_buffer)
    writer.writerow(['课堂优化报告'])
    writer.writerow(['班级名称', classroom['name']])
    writer.writerow(['导出时间', datetime.now().strftime('%Y-%m-%d %H:%M:%S')])
    writer.writerow(['时间范围', f"{start_date or '全部'} ~ {end_date or '全部'}"])
    writer.writerow([])
    writer.writerow(['核心统计'])
    total_records = summary['total_records'] or 0
    writer.writerow(['总记录数', total_records])
    writer.writerow(['平均专注度', round(float(summary['avg_score']), 2) if summary and summary['avg_score'] else 0])
    writer.writerow(['高专注人数', summary['high_count'] or 0])
    writer.writerow(['中专注人数', summary['medium_count'] or 0])
    writer.writerow(['低专注人数', summary['low_count'] or 0])
    writer.writerow([])
    writer.writerow(['学生明细'])
    writer.writerow(['学号', '姓名', '平均专注度', '记录数'])
    for stu in students:
        writer.writerow([
            stu['student_number'],
            stu['real_name'],
            round(float(stu['avg_score']), 2) if stu['avg_score'] else 0,
            stu['record_count'],
        ])

    content = csv_buffer.getvalue().encode('utf-8-sig')
    file_buffer = BytesIO(content)
    file_buffer.seek(0)
    filename = f"课堂优化报告_{classroom_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"

    return send_file(
        file_buffer,
        mimetype='text/csv',
        as_attachment=True,
        download_name=filename
    )


def _format_datetime(dt):
    if dt is None:
        return None
    try:
        return dt.strftime('%Y-%m-%d %H:%M:%S') if hasattr(dt, 'strftime') else str(dt)
    except:
        return str(dt)
