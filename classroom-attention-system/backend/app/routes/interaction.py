"""课堂互动问答（独立于专注度，单独累计互动分）。

- 教师按课表创建互动：标题 + 题目（选择题 / 填空题），每题可设分值 points 与权重 weight
- 作答记分：答对得 points × weight，答错 0 分，但计入答题次数
- 互动分只用于课堂表现评价，不写入 AttentionData，不影响专注度
"""
import json
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple

from flask import Blueprint, g, jsonify, request

from app.database import execute_insert, execute_one, execute_query, execute_update, transaction
from app.utils.auth import teacher_required

interaction_bp = Blueprint('interaction', __name__)

_MAX_QUESTIONS = 50
_OPTION_KEYS = 'ABCDEFGH'


def _iso(value: Any) -> Optional[str]:
    if isinstance(value, datetime):
        return value.isoformat(timespec='seconds')
    if isinstance(value, date):
        return value.isoformat()
    return None


def _parse_options(raw: Any) -> List[str]:
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        except ValueError:
            return []
    return []


def _question_options(raw: Any) -> List[Dict[str, str]]:
    """把 DB 里的 JSON 选项转成 [{key, text}] 便于前端直接渲染。"""
    items = _parse_options(raw)
    return [
        {'key': _OPTION_KEYS[index], 'text': text}
        for index, text in enumerate(items)
        if index < len(_OPTION_KEYS)
    ]


def _validate_questions(raw: Any) -> Tuple[Optional[List[Dict[str, Any]]], Optional[str]]:
    if not isinstance(raw, list) or not raw:
        return None, '至少需要一道题目'
    if len(raw) > _MAX_QUESTIONS:
        return None, f'题目数量不能超过 {_MAX_QUESTIONS}'

    questions: List[Dict[str, Any]] = []
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            return None, f'第 {index} 题格式不正确'
        qtype = str(item.get('type') or '').strip()
        if qtype not in ('choice', 'blank', 'poll'):
            return None, f'第 {index} 题题型必须是选择题、填空题或投票'
        stem = str(item.get('stem') or '').strip()
        if not stem:
            return None, f'第 {index} 题题干不能为空'
        if len(stem) > 500:
            return None, f'第 {index} 题题干过长'

        options: List[str] = []
        correct = str(item.get('correctAnswer') or '').strip()
        if qtype in ('choice', 'poll'):
            options = _parse_options(item.get('options'))
            if len(options) < 2:
                return None, f'第 {index} 题至少需要 2 个选项'
            keys = [_OPTION_KEYS[i] for i in range(len(options))]
            if qtype == 'choice':
                if correct.upper() not in keys:
                    return None, f'第 {index} 题请选择正确答案（{"、".join(keys)}）'
                correct = correct.upper()
            else:
                # 投票没有标准答案，仅统计票数
                correct = ''
        else:
            if not correct:
                return None, f'第 {index} 题（填空题）请填写参考答案'

        try:
            points = float(item.get('points', 2))
            weight = float(item.get('weight', 1))
        except (TypeError, ValueError):
            return None, f'第 {index} 题分值与权重必须是数字'
        if not 0 < points <= 20:
            return None, f'第 {index} 题分值应在 0–20 之间'
        if not 0.1 <= weight <= 5:
            return None, f'第 {index} 题权重应在 0.1–5 之间'

        questions.append({
            'order_no': index,
            'question_type': qtype,
            'stem': stem,
            'options': json.dumps(options, ensure_ascii=False) if options else None,
            'correct_answer': correct,
            'points': round(points, 2),
            'weight': round(weight, 2),
        })
    return questions, None


def _fetch_interaction(interaction_id: int, teacher_id: int) -> Optional[Dict[str, Any]]:
    return execute_one(
        """SELECT i.*, c.name AS classroom_name,
                  s.course_name, s.weekday, s.section_start, s.section_end
           FROM ClassInteractions i
           JOIN Classrooms c ON c.id = i.classroom_id
           LEFT JOIN ClassSchedules s ON s.id = i.schedule_id
           WHERE i.id = ? AND i.teacher_id = ?""",
        (interaction_id, teacher_id),
    )


def _serialize_interaction(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        'id': str(row['id']),
        'title': row['title'],
        'date': _iso(row['interaction_date']),
        'scheduleId': str(row['schedule_id']) if row.get('schedule_id') else None,
        'courseName': row.get('course_name') or '',
        'weekday': int(row['weekday']) if row.get('weekday') is not None else None,
        'sectionStart': int(row['section_start']) if row.get('section_start') is not None else None,
        'sectionEnd': int(row['section_end']) if row.get('section_end') is not None else None,
        'classroomId': str(row['classroom_id']),
        'classroomName': row.get('classroom_name') or '',
        'createdAt': _iso(row.get('created_at')),
    }


@interaction_bp.route('', methods=['GET'])
@teacher_required
def list_interactions():
    teacher_id = g.current_user['user_id']
    params: List[Any] = [teacher_id]
    where = 'WHERE i.teacher_id = ?'

    schedule_id = request.args.get('scheduleId')
    if schedule_id:
        try:
            params.append(int(schedule_id))
        except (TypeError, ValueError):
            return jsonify({'error': 'scheduleId 无效', 'code': 400}), 400
        where += ' AND i.schedule_id = ?'

    rows = execute_query(
        f"""SELECT i.*, c.name AS classroom_name, s.course_name, s.weekday,
                  s.section_start, s.section_end,
                  (SELECT COUNT(*) FROM InteractionQuestions q WHERE q.interaction_id = i.id) AS question_count,
                  (SELECT COUNT(*) FROM InteractionResponses r WHERE r.interaction_id = i.id) AS response_count,
                  (SELECT COUNT(DISTINCT r.student_id) FROM InteractionResponses r
                     WHERE r.interaction_id = i.id) AS participant_count,
                  (SELECT ISNULL(SUM(r.score), 0) FROM InteractionResponses r
                     WHERE r.interaction_id = i.id) AS total_score
           FROM ClassInteractions i
           JOIN Classrooms c ON c.id = i.classroom_id
           LEFT JOIN ClassSchedules s ON s.id = i.schedule_id
           {where}
           ORDER BY i.interaction_date DESC, i.id DESC""",
        tuple(params),
    )
    result = []
    for row in rows:
        item = _serialize_interaction(row)
        item.update({
            'questionCount': int(row['question_count'] or 0),
            'responseCount': int(row['response_count'] or 0),
            'participantCount': int(row['participant_count'] or 0),
            'totalScore': round(float(row['total_score'] or 0), 2),
        })
        result.append(item)
    return jsonify(result)


@interaction_bp.route('', methods=['POST'])
@teacher_required
def create_interaction():
    teacher_id = g.current_user['user_id']
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '无效的请求数据', 'code': 400}), 400

    schedule_id = data.get('scheduleId')
    if not schedule_id:
        return jsonify({'error': '请选择这节课对应的课表课程', 'code': 400}), 400
    try:
        schedule_id = int(schedule_id)
    except (TypeError, ValueError):
        return jsonify({'error': 'scheduleId 无效', 'code': 400}), 400

    schedule = execute_one(
        """SELECT id, classroom_id, course_name FROM ClassSchedules
           WHERE id = ? AND teacher_id = ?""",
        (schedule_id, teacher_id),
    )
    if not schedule:
        return jsonify({'error': '课表课程不存在或无权访问', 'code': 404}), 404

    title = str(data.get('title') or schedule['course_name'] or '课堂互动').strip()
    if not title:
        return jsonify({'error': '互动标题不能为空', 'code': 400}), 400

    date_text = data.get('date')
    if date_text:
        try:
            interaction_date = datetime.strptime(str(date_text)[:10], '%Y-%m-%d').date()
        except ValueError:
            return jsonify({'error': 'date 格式应为 YYYY-MM-DD', 'code': 400}), 400
    else:
        interaction_date = date.today()

    questions, error = _validate_questions(data.get('questions'))
    if error:
        return jsonify({'error': error, 'code': 400}), 400

    with transaction() as cur:
        cur.execute(
            """INSERT INTO ClassInteractions
               (teacher_id, schedule_id, classroom_id, title, interaction_date)
               OUTPUT INSERTED.id
               VALUES (?, ?, ?, ?, ?)""",
            (teacher_id, schedule_id, int(schedule['classroom_id']), title[:100], interaction_date),
        )
        interaction_id = int(cur.fetchone()[0])
        for question in questions:
            cur.execute(
                """INSERT INTO InteractionQuestions
                   (interaction_id, order_no, question_type, stem, options,
                    correct_answer, points, weight)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    interaction_id,
                    question['order_no'],
                    question['question_type'],
                    question['stem'],
                    question['options'],
                    question['correct_answer'],
                    question['points'],
                    question['weight'],
                ),
            )

    row = _fetch_interaction(interaction_id, teacher_id)
    return jsonify({'message': '互动已创建', 'interaction': _serialize_interaction(row)}), 201


@interaction_bp.route('/<int:interaction_id>', methods=['DELETE'])
@teacher_required
def delete_interaction(interaction_id: int):
    teacher_id = g.current_user['user_id']
    existing = _fetch_interaction(interaction_id, teacher_id)
    if not existing:
        return jsonify({'error': '互动不存在或无权删除', 'code': 404}), 404
    execute_update('DELETE FROM InteractionResponses WHERE interaction_id = ?', (interaction_id,))
    execute_update('DELETE FROM InteractionQuestions WHERE interaction_id = ?', (interaction_id,))
    execute_update('DELETE FROM ClassInteractions WHERE id = ? AND teacher_id = ?', (interaction_id, teacher_id))
    return jsonify({'message': '互动已删除'})


@interaction_bp.route('/<int:interaction_id>', methods=['GET'])
@teacher_required
def interaction_detail(interaction_id: int):
    teacher_id = g.current_user['user_id']
    row = _fetch_interaction(interaction_id, teacher_id)
    if not row:
        return jsonify({'error': '互动不存在或无权访问', 'code': 404}), 404

    interaction = _serialize_interaction(row)
    classroom_id = int(row['classroom_id'])

    question_rows = execute_query(
        """SELECT q.*, COUNT(r.id) AS attempts,
                  SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct_count
           FROM InteractionQuestions q
           LEFT JOIN InteractionResponses r ON r.question_id = q.id
           WHERE q.interaction_id = ?
           GROUP BY q.id, q.interaction_id, q.order_no, q.question_type, q.stem,
                    q.options, q.correct_answer, q.points, q.weight, q.created_at
           ORDER BY q.order_no""",
        (interaction_id,),
    )
    questions = [{
        'id': str(q['id']),
        'order': int(q['order_no']),
        'type': q['question_type'],
        'stem': q['stem'],
        'options': _question_options(q.get('options')),
        'correctAnswer': q['correct_answer'],
        'points': float(q['points']),
        'weight': float(q['weight']),
        'attempts': int(q['attempts'] or 0),
        'correctCount': int(q['correct_count'] or 0),
        'votes': [],
    } for q in question_rows]

    poll_questions = [q for q in questions if q['type'] == 'poll' and q['options']]
    if poll_questions:
        vote_rows = execute_query(
            """SELECT question_id, answer, COUNT(*) AS c
               FROM InteractionResponses
               WHERE interaction_id = ?
               GROUP BY question_id, answer""",
            (interaction_id,),
        ) or []
        counts = {}
        for row in vote_rows:
            counts[(str(row['question_id']), row['answer'] or '')] = int(row['c'])
        for question in poll_questions:
            question['votes'] = [
                {
                    'key': option['key'],
                    'text': option['text'],
                    'count': counts.get((question['id'], option['key']), 0),
                }
                for option in question['options']
            ]

    student_rows = execute_query(
        """SELECT st.id, st.student_number, st.real_name,
                  ISNULL(SUM(CASE WHEN q.question_type <> 'poll' THEN r.score ELSE 0 END), 0) AS score,
                  SUM(CASE WHEN q.question_type <> 'poll' THEN 1 ELSE 0 END) AS answered,
                  SUM(CASE WHEN q.question_type <> 'poll' AND r.is_correct = 1 THEN 1 ELSE 0 END) AS correct
           FROM Students st
           LEFT JOIN InteractionResponses r
                  ON r.student_id = st.id AND r.interaction_id = ?
           LEFT JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE st.classroom_id = ?
           GROUP BY st.id, st.student_number, st.real_name
           ORDER BY score DESC, st.student_number""",
        (interaction_id, classroom_id),
    )
    students = [{
        'id': str(s['id']),
        'studentNumber': s['student_number'],
        'name': s['real_name'],
        'score': round(float(s['score'] or 0), 2),
        'answered': int(s['answered'] or 0),
        'correct': int(s['correct'] or 0),
    } for s in student_rows]

    response_rows = execute_query(
        """SELECT TOP 100 r.*, st.real_name, q.stem, q.order_no
           FROM InteractionResponses r
           JOIN Students st ON st.id = r.student_id
           JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE r.interaction_id = ?
           ORDER BY r.responded_at DESC, r.id DESC""",
        (interaction_id,),
    )
    responses = [{
        'id': str(r['id']),
        'questionId': str(r['question_id']),
        'questionOrder': int(r['order_no']),
        'stem': r['stem'],
        'studentId': str(r['student_id']),
        'studentName': r['real_name'],
        'answer': r['answer'] or '',
        'isCorrect': bool(r['is_correct']),
        'score': float(r['score'] or 0),
        'respondedAt': _iso(r['responded_at']),
    } for r in response_rows]

    return jsonify({
        'interaction': interaction,
        'questions': questions,
        'students': students,
        'responses': responses,
    })


@interaction_bp.route('/<int:interaction_id>/responses', methods=['POST'])
@teacher_required
def add_response(interaction_id: int):
    teacher_id = g.current_user['user_id']
    interaction = _fetch_interaction(interaction_id, teacher_id)
    if not interaction:
        return jsonify({'error': '互动不存在或无权访问', 'code': 404}), 404

    data = request.get_json(silent=True) or {}
    try:
        question_id = int(data.get('questionId'))
        student_id = int(data.get('studentId'))
    except (TypeError, ValueError):
        return jsonify({'error': 'questionId 与 studentId 必填', 'code': 400}), 400

    question = execute_one(
        'SELECT * FROM InteractionQuestions WHERE id = ? AND interaction_id = ?',
        (question_id, interaction_id),
    )
    if not question:
        return jsonify({'error': '题目不属于当前互动', 'code': 404}), 404

    student = execute_one(
        'SELECT id, real_name FROM Students WHERE id = ? AND classroom_id = ?',
        (student_id, int(interaction['classroom_id'])),
    )
    if not student:
        return jsonify({'error': '学生不属于该互动绑定的班级', 'code': 404}), 404

    is_correct = bool(data.get('isCorrect')) and question['question_type'] != 'poll'
    answer = str(data.get('answer') or '').strip()[:200]
    score = round(float(question['points']) * float(question['weight']), 2) if is_correct else 0.0

    response_id = execute_insert(
        """INSERT INTO InteractionResponses
           (interaction_id, question_id, student_id, answer, is_correct, score)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (interaction_id, question_id, student_id, answer, 1 if is_correct else 0, score),
    )

    total = execute_one(
        """SELECT ISNULL(SUM(score), 0) AS total, COUNT(*) AS answered
           FROM InteractionResponses WHERE interaction_id = ? AND student_id = ?""",
        (interaction_id, student_id),
    )

    return jsonify({
        'message': '已记录',
        'responseId': str(response_id),
        'score': score,
        'isCorrect': is_correct,
        'studentTotal': round(float(total['total'] or 0), 2),
        'studentAnswered': int(total['answered'] or 0),
    }), 201


@interaction_bp.route('/students/<int:student_id>', methods=['GET'])
@teacher_required
def student_interactions(student_id: int):
    """某个学生的课堂互动历史与累计互动分（仅限本人班级的教师查看）。"""
    teacher_id = g.current_user['user_id']
    student = execute_one(
        """SELECT st.id, st.student_number, st.real_name, st.classroom_id, c.name AS classroom_name
           FROM Students st JOIN Classrooms c ON c.id = st.classroom_id
           WHERE st.id = ? AND c.teacher_id = ?""",
        (student_id, teacher_id),
    )
    if not student:
        return jsonify({'error': '学生不存在或无权访问', 'code': 404}), 404

    rows = execute_query(
        """SELECT i.id, i.title, i.interaction_date, s.course_name, c.name AS classroom_name,
                  COUNT(r.id) AS answered,
                  SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct,
                  ISNULL(SUM(r.score), 0) AS score
           FROM InteractionResponses r
           JOIN ClassInteractions i ON i.id = r.interaction_id
           JOIN InteractionQuestions q ON q.id = r.question_id
           JOIN Classrooms c ON c.id = i.classroom_id
           LEFT JOIN ClassSchedules s ON s.id = i.schedule_id
           WHERE r.student_id = ? AND i.teacher_id = ?
             AND q.question_type <> 'poll'
           GROUP BY i.id, i.title, i.interaction_date, s.course_name, c.name
           ORDER BY i.interaction_date DESC, i.id DESC""",
        (student_id, teacher_id),
    )
    items = [{
        'interactionId': str(row['id']),
        'title': row['title'],
        'date': _iso(row['interaction_date']),
        'courseName': row.get('course_name') or '',
        'classroomName': row.get('classroom_name') or '',
        'answered': int(row['answered'] or 0),
        'correct': int(row['correct'] or 0),
        'score': round(float(row['score'] or 0), 2),
    } for row in rows]

    recent_rows = execute_query(
        """SELECT TOP 20 r.*, q.stem, q.question_type, q.points, q.weight, i.title, i.interaction_date
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           JOIN ClassInteractions i ON i.id = r.interaction_id
           WHERE r.student_id = ? AND i.teacher_id = ?
             AND q.question_type <> 'poll'
           ORDER BY r.responded_at DESC, r.id DESC""",
        (student_id, teacher_id),
    )
    recent = [{
        'responseId': str(r['id']),
        'title': r['title'],
        'date': _iso(r['interaction_date']),
        'stem': r['stem'],
        'type': r['question_type'],
        'answer': r['answer'] or '',
        'isCorrect': bool(r['is_correct']),
        'score': float(r['score'] or 0),
        'respondedAt': _iso(r['responded_at']),
    } for r in recent_rows]

    total_score = round(sum(item['score'] for item in items), 2)
    total_answered = sum(item['answered'] for item in items)
    total_correct = sum(item['correct'] for item in items)

    return jsonify({
        'student': {
            'id': str(student['id']),
            'studentNumber': student['student_number'],
            'name': student['real_name'],
            'classroomId': str(student['classroom_id']),
            'classroomName': student['classroom_name'],
        },
        'totalScore': total_score,
        'totalAnswered': total_answered,
        'totalCorrect': total_correct,
        'accuracy': round(total_correct * 100.0 / total_answered, 1) if total_answered else 0.0,
        'items': items,
        'recent': recent,
    })
