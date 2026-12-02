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


def _week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def weekly_reports(student: Dict[str, Any], weeks: int = 8) -> List[Dict[str, Any]]:
    """最近 N 周的周报摘要（按周一分周）。"""
    weeks = max(1, min(int(weeks), 26))
    today = date.today()
    current_monday = _week_start(today)
    first_monday = current_monday - timedelta(days=7 * (weeks - 1))
    start_local = datetime.combine(first_monday, time.min)
    end_local = datetime.combine(current_monday + timedelta(days=7), time.min)
    offset = _utc_offset()
    student_id = int(student['id'])

    daily_rows = execute_query(
        """SELECT CAST(DATEADD(minute, 480, recorded_at) AS DATE) AS day,
                  COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes,
                  AVG(attention_score) AS avg_score
           FROM BehaviorDetail
           WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?
           GROUP BY CAST(DATEADD(minute, 480, recorded_at) AS DATE)""",
        (student_id, start_local - offset, end_local - offset),
    ) or []
    interaction_rows = execute_query(
        """SELECT r.responded_at, r.is_correct
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE r.student_id = ? AND q.question_type <> 'poll'
             AND r.responded_at >= ? AND r.responded_at < ?""",
        (student_id, start_local, end_local),
    ) or []

    buckets: Dict[date, Dict[str, float]] = {}
    for row in daily_rows:
        day = row['day']
        if isinstance(day, datetime):
            day = day.date()
        key = _week_start(day)
        bucket = buckets.setdefault(key, {'minutes': 0, 'score_sum': 0.0, 'score_weight': 0})
        minutes = int(row['minutes'] or 0)
        bucket['minutes'] += minutes
        if row['avg_score'] is not None and minutes > 0:
            bucket['score_sum'] += float(row['avg_score']) * minutes
            bucket['score_weight'] += minutes
    for row in interaction_rows:
        responded = row['responded_at']
        if not responded:
            continue
        key = _week_start(responded.date())
        bucket = buckets.setdefault(key, {'minutes': 0, 'score_sum': 0.0, 'score_weight': 0})
        bucket['interactions'] = bucket.get('interactions', 0) + 1
        if row['is_correct']:
            bucket['correct'] = bucket.get('correct', 0) + 1

    result: List[Dict[str, Any]] = []
    for index in range(weeks):
        week_start = first_monday + timedelta(days=7 * index)
        bucket = buckets.get(week_start, {})
        minutes = int(bucket.get('minutes') or 0)
        weight = int(bucket.get('score_weight') or 0)
        avg_score = round(bucket['score_sum'] / weight, 2) if weight else None
        interactions = int(bucket.get('interactions') or 0)
        correct = int(bucket.get('correct') or 0)
        result.append({
            'weekStart': week_start.isoformat(),
            'weekEnd': (week_start + timedelta(days=6)).isoformat(),
            'label': '本周' if week_start == current_monday else f"{week_start.strftime('%m-%d')} 起",
            'focusMinutes': minutes,
            'avgScore': avg_score,
            'interactions': interactions,
            'accuracy': round(correct * 100.0 / interactions, 1) if interactions else 0.0,
            'hasData': minutes > 0 or interactions > 0,
        })
    result.reverse()
    return result


def weekly_report_detail(student: Dict[str, Any], week_start_text: str) -> Optional[Dict[str, Any]]:
    """某一周的周报详情（7 天明细 + 环比）。"""
    try:
        parsed = datetime.strptime(str(week_start_text)[:10], '%Y-%m-%d').date()
    except ValueError:
        return None
    week_start = _week_start(parsed)
    week_end = week_start + timedelta(days=7)
    start_local = datetime.combine(week_start, time.min)
    end_local = datetime.combine(week_end, time.min)
    offset = _utc_offset()
    student_id = int(student['id'])

    rows = execute_query(
        """SELECT CAST(DATEADD(minute, 480, recorded_at) AS DATE) AS day,
                  COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes,
                  AVG(attention_score) AS avg_score
           FROM BehaviorDetail
           WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?
           GROUP BY CAST(DATEADD(minute, 480, recorded_at) AS DATE)""",
        (student_id, start_local - offset, end_local - offset),
    ) or []
    day_map: Dict[date, Dict[str, Any]] = {}
    for row in rows:
        day = row['day']
        if isinstance(day, datetime):
            day = day.date()
        day_map[day] = {
            'minutes': int(row['minutes'] or 0),
            'avgScore': round(float(row['avg_score']), 2) if row['avg_score'] is not None else None,
        }

    weekday_labels = ['一', '二', '三', '四', '五', '六', '日']
    daily = []
    for index in range(7):
        day = week_start + timedelta(days=index)
        entry = day_map.get(day, {})
        daily.append({
            'date': day.isoformat(),
            'label': day.strftime('%m-%d'),
            'weekday': weekday_labels[day.weekday()],
            'minutes': int(entry.get('minutes') or 0),
            'avgScore': entry.get('avgScore'),
        })

    interaction_row = execute_one(
        """SELECT COUNT(*) AS answered,
                  SUM(CASE WHEN r.is_correct = 1 THEN 1 ELSE 0 END) AS correct
           FROM InteractionResponses r
           JOIN InteractionQuestions q ON q.id = r.question_id
           WHERE r.student_id = ? AND q.question_type <> 'poll'
             AND r.responded_at >= ? AND r.responded_at < ?""",
        (student_id, start_local, end_local),
    ) or {}
    answered = int(interaction_row.get('answered') or 0)
    correct = int(interaction_row.get('correct') or 0)

    total_minutes = sum(item['minutes'] for item in daily)
    weighted = [item for item in daily if item['avgScore'] is not None and item['minutes'] > 0]
    avg_score = (
        round(sum(item['avgScore'] * item['minutes'] for item in weighted) /
              sum(item['minutes'] for item in weighted), 2)
        if weighted else None
    )

    previous_row = execute_one(
        """SELECT COUNT(DISTINCT DATEADD(minute, DATEDIFF(minute, 0, recorded_at), 0)) AS minutes
           FROM BehaviorDetail
           WHERE student_id = ? AND recorded_at >= ? AND recorded_at < ?""",
        (student_id, start_local - timedelta(days=7) - offset, start_local - offset),
    ) or {}
    previous_minutes = int(previous_row.get('minutes') or 0)
    delta = total_minutes - previous_minutes

    if total_minutes <= 0:
        suggestion = '这一周没有识别到你的课堂数据。'
    elif delta > 0:
        suggestion = f'这一周比上一周多专注了 {delta} 分钟，保持这个节奏。'
    elif delta < 0:
        suggestion = f'这一周专注时长比上一周少了 {abs(delta)} 分钟，可以课前活动一下。'
    else:
        suggestion = '这一周与上一周专注时长基本持平。'

    return {
        'weekStart': week_start.isoformat(),
        'weekEnd': (week_end - timedelta(days=1)).isoformat(),
        'label': '本周' if week_start == _week_start(date.today()) else f"{week_start.strftime('%m-%d')} 起",
        'stats': {
            'focusMinutes': total_minutes,
            'avgScore': avg_score,
            'interactions': answered,
            'accuracy': round(correct * 100.0 / answered, 1) if answered else 0.0,
        },
        'daily': daily,
        'previous': {'focusMinutes': previous_minutes},
        'deltaMinutes': delta,
        'suggestion': suggestion,
    }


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
