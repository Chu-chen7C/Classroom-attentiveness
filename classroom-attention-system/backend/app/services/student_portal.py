"""学生端自助数据。

所有查询都以「当前登录学生」为边界，只返回本人数据，不包含其他同学明细。
"""
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Tuple
import bisect

from app.database import execute_one, execute_query
from app.services.attention_scoring import attention_level_from_score, attention_thresholds

# 第 1–12 节的本地时间（与前端课表一致，用于推算下一节课）
SECTION_TIMES = {
    1: (time(8, 0), time(8, 45)), 2: (time(8, 55), time(9, 40)),
    3: (time(10, 0), time(10, 45)), 4: (time(10, 55), time(11, 40)),
    5: (time(14, 0), time(14, 45)), 6: (time(14, 55), time(15, 40)),
    7: (time(16, 0), time(16, 45)), 8: (time(16, 55), time(17, 40)),
    9: (time(19, 0), time(19, 45)), 10: (time(19, 55), time(20, 40)),
    11: (time(20, 50), time(21, 35)), 12: (time(21, 45), time(22, 30)),
}

WEEKDAY_LABELS = ['', '周一', '周二', '周三', '周四', '周五', '周六', '周日']

_STATE_LABELS = {
    'looking_forward': '看黑板', 'looking_left': '侧看', 'looking_right': '侧看',
    'head_up': '抬头', 'head_down': '低头', 'eyes_closed': '闭眼',
    'eyes_closed_both': '闭眼', 'eyes_closed_single': '闭眼',
    'frowning': '皱眉', 'mouth_open': '张嘴', 'low_light': '光线不足',
}


def _utc_offset() -> timedelta:
    return datetime.now() - datetime.utcnow()


def resolve_student(user_id: int) -> Optional[Dict[str, Any]]:
    return execute_one(
        """SELECT s.id, s.student_number, s.real_name, s.classroom_id, c.name AS classroom_name,
                  s.consent_at, s.consent_version, u.must_change_password
           FROM Students s
           JOIN Classrooms c ON c.id = s.classroom_id
           LEFT JOIN Users u ON u.id = s.user_id
           WHERE s.user_id = ?""",
        (user_id,),
    )


def _fmt(dt) -> Optional[str]:
    if dt is None:
        return None
    return dt.strftime('%Y-%m-%d %H:%M') if hasattr(dt, 'strftime') else str(dt)


def _minutes_between(start: datetime, end: datetime) -> int:
    return max(1, int((end - start).total_seconds() // 60) + 1)


def _minute_series(rows: List[Dict[str, Any]], start_local: datetime, end_local: datetime):
    """返回 (每分钟序列, 状态构成, 有数据分钟数)。"""
    total = _minutes_between(start_local, end_local)
    buckets = [{'sum': 0.0, 'count': 0, 'states': {}} for _ in range(total)]
    offset = _utc_offset()
    for row in rows:
        ts_local = row['ts'] + offset
        index = int((ts_local - start_local).total_seconds() // 60)
        if index < 0 or index >= total:
            continue
        bucket = buckets[index]
        if row['attention_score'] is not None:
            bucket['sum'] += float(row['attention_score'])
            bucket['count'] += 1
        state = row.get('state_type')
        if state:
            bucket['states'][state] = bucket['states'].get(state, 0) + 1

    thresholds = attention_thresholds()
    high_min = float(thresholds['high_min'])
    medium_min = float(thresholds['medium_min'])
    series = []
    composition_counts: Dict[str, int] = {}
    covered = 0
    for index, bucket in enumerate(buckets):
        label = (start_local + timedelta(minutes=index)).strftime('%H:%M')
        score = round(bucket['sum'] / bucket['count'], 2) if bucket['count'] else None
        if bucket['count']:
            covered += 1
        raw_state = ''
        if bucket['states']:
            raw_state = max(bucket['states'].items(), key=lambda kv: kv[1])[0]
        state_label = _STATE_LABELS.get(raw_state, raw_state)
        if bucket['count'] and state_label:
            composition_counts[state_label] = composition_counts.get(state_label, 0) + 1
        series.append({
            'label': label,
            'score': score,
            'level': attention_level_from_score(score) if score is not None else 'none',
            'state': state_label,
        })

    total_labeled = sum(composition_counts.values()) or 1
    composition = [
        {'state': name, 'minutes': count, 'ratio': round(count / total_labeled, 3)}
        for name, count in sorted(composition_counts.items(), key=lambda kv: kv[1], reverse=True)
    ]
    return series, composition, covered


def _student_behavior_rows(student_id: int, start_local: datetime, end_local: datetime) -> List[Dict[str, Any]]:
    offset = _utc_offset()
    return execute_query(
        """SELECT recorded_at AS ts, attention_score, state_type
           FROM BehaviorDetail
           WHERE student_id = ? AND recorded_at >= ? AND recorded_at <= ?
           ORDER BY recorded_at""",
        (student_id, start_local - offset, end_local - offset),
    ) or []


def _class_average(classroom_id: int, start_local: datetime, end_local: datetime) -> Optional[float]:
    offset = _utc_offset()
    row = execute_one(
        """SELECT AVG(CAST(attention_score AS DECIMAL(9,4))) AS avg_score
           FROM BehaviorDetail
           WHERE classroom_id = ? AND recorded_at >= ? AND recorded_at <= ?
             AND attention_score IS NOT NULL""",
        (classroom_id, start_local - offset, end_local - offset),
    )
    return round(float(row['avg_score']), 2) if row and row.get('avg_score') is not None else None


def _session_rows(student: Dict[str, Any], sessions: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """按「会话时间窗」归属学生的帧数据，兼容历史 session_id 为空的数据。

    一次性取回范围内所有帧，再用二分定位所属会话，避免逐会话查询。
    """
    if not sessions:
        return {}
    starts_all = [s['start_time'] for s in sessions]
    ends_all = [s['end_time'] or datetime.now() for s in sessions]
    rows = _student_behavior_rows(
        int(student['id']), min(starts_all), max(ends_all),
    )

    ordered = sorted(sessions, key=lambda s: s['start_time'])
    starts = [s['start_time'] for s in ordered]
    buckets = {
        s['session_id']: {'minutes': set(), 'sum': 0.0, 'count': 0}
        for s in sessions
    }
    offset = _utc_offset()
    for row in rows:
        ts_local = row['ts'] + offset
        index = bisect.bisect_right(starts, ts_local) - 1
        if index < 0:
            continue
        session = ordered[index]
        end_local = session['end_time'] or datetime.now()
        if ts_local > end_local:
            continue
        bucket = buckets[session['session_id']]
        bucket['minutes'].add(ts_local.replace(second=0, microsecond=0))
        if row['attention_score'] is not None:
            bucket['sum'] += float(row['attention_score'])
            bucket['count'] += 1

    return {
        session_id: {
            'minutes': len(bucket['minutes']),
            'avg_score': (bucket['sum'] / bucket['count']) if bucket['count'] else None,
        }
        for session_id, bucket in buckets.items()
    }


def list_sessions(student: Dict[str, Any], days: int = 365, limit: int = 20) -> List[Dict[str, Any]]:
    days = max(1, min(int(days), 365))
    limit = max(1, min(int(limit), 100))
    sessions = execute_query(
        """SELECT TOP (200) id, session_id, start_time, end_time, status
           FROM ClassSessions
           WHERE classroom_id = ? AND start_time >= DATEADD(day, -?, GETDATE())
           ORDER BY start_time DESC""",
        (int(student['classroom_id']), days),
    ) or []
    stats = _session_rows(student, sessions)

    result = []
    for session in sessions:
        start_time = session['start_time']
        end_time = session['end_time'] or datetime.now()
        duration = _minutes_between(start_time, end_time)
        entry = stats.get(session['session_id']) or {}
        minutes = int(entry.get('minutes') or 0)
        if minutes <= 0:
            continue
        avg_score = entry.get('avg_score')
        result.append({
            'id': str(session['id']),
            'sessionId': session['session_id'],
            'startTime': _fmt(start_time),
            'endTime': _fmt(session['end_time']),
            'date': start_time.strftime('%Y-%m-%d'),
            'durationMinutes': duration,
            'focusMinutes': minutes,
            'coverageRate': round(min(minutes, duration) / duration, 3) if duration else 0.0,
            'avgScore': round(avg_score, 2) if avg_score is not None else None,
            'level': attention_level_from_score(avg_score) if avg_score is not None else 'none',
        })
    return result[:limit]


def session_detail(student: Dict[str, Any], session_id: str) -> Optional[Dict[str, Any]]:
    session = execute_one(
        """SELECT id, session_id, start_time, end_time, status
           FROM ClassSessions WHERE session_id = ? AND classroom_id = ?""",
        (session_id, int(student['classroom_id'])),
    )
    if not session:
        return None

    start_local = session['start_time']
    end_local = session['end_time'] or datetime.now()
    rows = _student_behavior_rows(int(student['id']), start_local, end_local)
    series, composition, covered = _minute_series(rows, start_local, end_local)
    total = _minutes_between(start_local, end_local)
    scores = [item['score'] for item in series if item['score'] is not None]
    avg_score = round(sum(scores) / len(scores), 2) if scores else None

    interactions = execute_query(
        """SELECT i.title, i.interaction_date, q.stem, q.question_type, r.is_correct, r.score, r.responded_at
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           JOIN ClassInteractions i ON i.id = r.interaction_id
           WHERE r.student_id = ? AND i.classroom_id = ?
             AND i.interaction_date = ?
           ORDER BY r.responded_at DESC""",
        (int(student['id']), int(student['classroom_id']), start_local.date()),
    ) or []

    return {
        'session': {
            'id': str(session['id']),
            'sessionId': session['session_id'],
            'date': start_local.strftime('%Y-%m-%d'),
            'startTime': _fmt(start_local),
            'endTime': _fmt(session['end_time']),
            'durationMinutes': total,
            'focusMinutes': covered,
            'coverageRate': round(covered / total, 3) if total else 0.0,
            'avgScore': avg_score,
            'level': attention_level_from_score(avg_score) if avg_score is not None else 'none',
        },
        'classAvg': _class_average(int(student['classroom_id']), start_local, end_local),
        'series': series,
        'composition': composition,
        'interactions': [{
            'title': row['title'],
            'stem': row['stem'],
            'type': row['question_type'],
            'isCorrect': bool(row['is_correct']),
            'score': float(row['score'] or 0),
            'answeredAt': _fmt(row['responded_at']),
        } for row in interactions],
    }


def daily_focus(student: Dict[str, Any], days: int = 7) -> List[Dict[str, Any]]:
    """最近 N 天每天的专注分钟与平均分（用于周报图片）。"""
    days = max(1, min(int(days), 31))
    offset = _utc_offset()
    today = date.today()
    weekday_labels = ['一', '二', '三', '四', '五', '六', '日']
    result = []
    for index in range(days - 1, -1, -1):
        day = today - timedelta(days=index)
        start_local = datetime.combine(day, time.min)
        end_local = start_local + timedelta(days=1)
        row = execute_one(
            """SELECT COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes,
                      AVG(attention_score) AS avg_score
               FROM BehaviorDetail
               WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?""",
            (int(student['id']), start_local - offset, end_local - offset),
        ) or {}
        result.append({
            'date': day.isoformat(),
            'label': day.strftime('%m-%d'),
            'weekday': weekday_labels[day.weekday()],
            'minutes': int(row.get('minutes') or 0),
            'avgScore': round(float(row['avg_score']), 2) if row.get('avg_score') is not None else None,
        })
    return result


def weekly_growth(student: Dict[str, Any], weeks: int = 6) -> Dict[str, Any]:
    weeks = max(1, min(int(weeks), 12))
    offset = _utc_offset()
    today = date.today()
    monday = today - timedelta(days=today.weekday())

    result = []
    for index in range(weeks - 1, -1, -1):
        week_start = monday - timedelta(days=7 * index)
        week_end = week_start + timedelta(days=7)
        start_local = datetime.combine(week_start, time.min)
        end_local = datetime.combine(week_end, time.min)
        row = execute_one(
            """SELECT COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes,
                      AVG(attention_score) AS avg_score
               FROM BehaviorDetail
               WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?""",
            (int(student['id']), start_local - offset, end_local - offset),
        ) or {}
        inter = execute_one(
            """SELECT COUNT(r.id) AS answered,
                      SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct
               FROM InteractionResponses r
               JOIN InteractionQuestions q ON q.id = r.question_id
               WHERE r.student_id = ? AND q.question_type <> 'poll'
                 AND r.responded_at >= ? AND r.responded_at < ?""",
            (int(student['id']), start_local, end_local),
        ) or {}
        answered = int(inter.get('answered') or 0)
        correct = int(inter.get('correct') or 0)
        result.append({
            'label': f"{week_start.strftime('%m-%d')} 起",
            'startDate': week_start.isoformat(),
            'focusMinutes': int(row.get('minutes') or 0),
            'avgScore': round(float(row['avg_score']), 2) if row.get('avg_score') is not None else None,
            'interactions': answered,
            'accuracy': round(correct * 100.0 / answered, 1) if answered else 0.0,
        })

    current = result[-1] if result else {}
    previous = result[-2] if len(result) > 1 else {}
    return {
        'weeks': result,
        'current': current,
        'previous': previous,
        'deltaMinutes': (current.get('focusMinutes') or 0) - (previous.get('focusMinutes') or 0),
        'streakDays': _streak_days(int(student['id'])),
    }


def _streak_days(student_id: int) -> int:
    rows = execute_query(
        """SELECT DISTINCT CAST(recorded_at AS DATE) AS d FROM BehaviorDetail
           WHERE student_id = ? ORDER BY d DESC""",
        (student_id,),
    ) or []
    if not rows:
        return 0
    offset = _utc_offset()
    day_set = {(datetime.combine(row['d'], time.min) + offset).date() for row in rows}
    streak = 0
    cursor = date.today()
    while cursor in day_set:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _next_course(student: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    schedules = execute_query(
        """SELECT * FROM ClassSchedules
           WHERE classroom_id = ? AND (end_date IS NULL OR end_date >= ?)
           ORDER BY weekday, section_start""",
        (int(student['classroom_id']), date.today()),
    ) or []
    now = datetime.now()
    best = None
    for item in schedules:
        start_time = SECTION_TIMES.get(int(item['section_start']), (time(8, 0), None))[0]
        for day_offset in range(0, 8):
            candidate_day = now.date() + timedelta(days=day_offset)
            if candidate_day.isoweekday() != int(item['weekday']):
                continue
            candidate = datetime.combine(candidate_day, start_time)
            if candidate <= now:
                continue
            if item['start_date'] and candidate.date() < item['start_date']:
                continue
            if best is None or candidate < best[0]:
                best = (candidate, item)
            break
    if not best:
        return None
    candidate, item = best
    return {
        'courseName': item['course_name'],
        'weekdayLabel': WEEKDAY_LABELS[int(item['weekday'])],
        'sectionStart': int(item['section_start']),
        'sectionEnd': int(item['section_end']),
        'startAt': candidate.strftime('%Y-%m-%d %H:%M'),
        'location': item.get('location') or '',
    }


def overview(student: Dict[str, Any]) -> Dict[str, Any]:
    offset = _utc_offset()
    today = date.today()
    start_local = datetime.combine(today, time.min)
    end_local = start_local + timedelta(days=1)
    row = execute_one(
        """SELECT COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes,
                  AVG(attention_score) AS avg_score
           FROM BehaviorDetail
           WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?""",
        (int(student['id']), start_local - offset, end_local - offset),
    ) or {}
    inter = execute_one(
        """SELECT COUNT(*) AS c FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE r.student_id = ? AND q.question_type <> 'poll'
             AND r.responded_at >= ? AND r.responded_at < ?""",
        (int(student['id']), start_local, end_local),
    ) or {}

    sessions = list_sessions(student, days=365, limit=20)
    latest = next((item for item in sessions if item['focusMinutes'] >= 5), None)
    if latest is None and sessions:
        latest = sessions[0]
    timeline = []
    if latest:
        detail = session_detail(student, latest['sessionId'])
        if detail:
            points = [item for item in detail['series'] if item['score'] is not None]
            step = max(1, len(points) // 24)
            timeline = points[::step][:24]

    suggestion = '保持现在的节奏就好。'
    if latest:
        if latest['coverageRate'] < 0.6:
            suggestion = '这节课识别到你的时间偏少，数据仅供参考；如果座位偏后可以往前坐一点。'
        elif latest.get('avgScore') is not None and latest['avgScore'] >= 6.5:
            suggestion = '最近一节课状态不错，继续保持。'
        else:
            suggestion = '最近一节课注意力有起伏，下次可以在课前稍微活动一下。'

    return {
        'student': {
            'id': str(student['id']),
            'number': student['student_number'],
            'name': student['real_name'],
            'classroomName': student['classroom_name'],
        },
        'today': {
            'date': today.isoformat(),
            'focusMinutes': int(row.get('minutes') or 0),
            'avgScore': round(float(row['avg_score']), 2) if row.get('avg_score') is not None else None,
            'interactions': int(inter.get('c') or 0),
        },
        'streakDays': _streak_days(int(student['id'])),
        'consent': {
            'granted': student.get('consent_at') is not None,
            'grantedAt': _fmt(student.get('consent_at')),
            'version': student.get('consent_version'),
        },
        'mustChangePassword': bool(student.get('must_change_password')),
        'latestSession': latest,
        'timeline': timeline,
        'suggestion': suggestion,
        'nextCourse': _next_course(student),
    }


def interaction_summary(student: Dict[str, Any], limit: int = 30) -> Dict[str, Any]:
    limit = max(1, min(int(limit), 100))
    rows = execute_query(
        """SELECT TOP (?) i.title, i.interaction_date, q.stem, q.question_type,
                  r.is_correct, r.score, r.responded_at
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           JOIN ClassInteractions i ON i.id = r.interaction_id
           WHERE r.student_id = ?
           ORDER BY r.responded_at DESC""",
        (limit, int(student['id'])),
    ) or []

    answered = [row for row in rows if row['question_type'] != 'poll']
    correct = [row for row in answered if row['is_correct']]
    total_score = execute_one(
        """SELECT ISNULL(SUM(r.score), 0) AS total FROM InteractionResponses r
           WHERE r.student_id = ?""",
        (int(student['id']),),
    ) or {}
    return {
        'totalScore': round(float(total_score.get('total') or 0), 2),
        'answered': len(answered),
        'correct': len(correct),
        'accuracy': round(len(correct) * 100.0 / len(answered), 1) if answered else 0.0,
        'items': [{
            'title': row['title'],
            'date': row['interaction_date'].isoformat() if row['interaction_date'] else None,
            'stem': row['stem'],
            'type': row['question_type'],
            'isCorrect': bool(row['is_correct']),
            'score': float(row['score'] or 0),
            'answeredAt': _fmt(row['responded_at']),
        } for row in rows],
    }
